"""
FastAPI app with proper health endpoints, graceful shutdown, Prometheus metrics, and OpenTelemetry tracing.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys
import time
from contextlib import asynccontextmanager
from logging.config import dictConfig
from typing import Any, Dict, Tuple
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from api.v1.routes import notification_router, preference_router, template_router, dev_router
from api.v1.middleware import add_middleware

# Observability helpers
from infra.telemetry import (
    mount_prometheus,
    record_queue_size,
    record_send_result,
    setup_tracing,
)

# --- Logging ---
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
dictConfig(
    {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"default": {"format": "%(asctime)s %(levelname)s:%(name)s: %(message)s"}},
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "stream": "ext://sys.stdout",
                "formatter": "default",
            }
        },
        "root": {"level": LOG_LEVEL, "handlers": ["console"]},
    }
)
logger = logging.getLogger("app")

GRACEFUL_TIMEOUT_SECONDS = float(os.getenv("GRACEFUL_TIMEOUT_SECONDS", "15"))


def _parse_amqp_host_port(url: str) -> Tuple[str, int]:
    parsed = urlparse(url)
    host = parsed.hostname or "rabbitmq"
    port = parsed.port or 5672
    return host, port


async def _tcp_ping(host: str, port: int, timeout: float = 1.5) -> Tuple[bool, str]:
    """Simple TCP connect to host:port with timeout."""
    try:
        conn = asyncio.open_connection(host, port)
        reader, writer = await asyncio.wait_for(conn, timeout=timeout)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return True, "ok"
    except Exception as exc:
        return False, str(exc)


def build_app() -> FastAPI:
    # Use lifespan for startup/shutdown orchestration
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Health state flags
        app.state.startup_complete = False
        app.state.accepting_traffic = False
        app.state.draining = False
        app.state.inflight = 0

        # Setup tracing & metrics
        setup_tracing(app)
        mount_prometheus(app)

        # Initial readiness checks (DB/Broker)
        db_host = os.getenv("DB_HOST", "postgres")
        db_port = int(os.getenv("DB_PORT", "5432"))
        broker_url = os.getenv("EVENT_BROKER_URL", "amqp://guest:guest@rabbitmq:5672/")
        broker_host, broker_port = _parse_amqp_host_port(broker_url)

        db_ok, _ = await _tcp_ping(db_host, db_port)
        broker_ok, _ = await _tcp_ping(broker_host, broker_port)

        app.state.startup_complete = True
        app.state.accepting_traffic = bool(db_ok and broker_ok)
        if not app.state.accepting_traffic:
            logger.warning("Service started in DEGRADED mode (db_ok=%s, broker_ok=%s)", db_ok, broker_ok)

        # SIGTERM handler to flip readiness early (helps LB drain)
        loop = asyncio.get_running_loop()

        def _sigterm_handler():
            logger.info("SIGTERM received: starting graceful shutdown phase")
            app.state.draining = True
            app.state.accepting_traffic = False

        try:
            # Only add signal handler in main thread to avoid "set_wakeup_fd only works in main thread" error
            if asyncio.get_event_loop() is asyncio.get_running_loop():
                loop.add_signal_handler(signal.SIGTERM, _sigterm_handler)
        except (NotImplementedError, RuntimeError):
            # Windows or non-main thread (like in tests)
            pass

        yield  # ---- Application is running ----

        # Begin graceful shutdown: stop accepting new requests and wait for in-flight to finish
        app.state.draining = True
        app.state.accepting_traffic = False

        deadline = time.time() + GRACEFUL_TIMEOUT_SECONDS
        while app.state.inflight > 0 and time.time() < deadline:
            await asyncio.sleep(0.05)

        if app.state.inflight > 0:
            logger.warning("Force closing with %d in-flight request(s)", app.state.inflight)
        else:
            logger.info("All in-flight requests completed")

        # Close resources here (db pools, clients). Keep defensive: don't crash on shutdown.
        try:
            # Example: dispose SQLAlchemy engine if used
            # from database.connection import engine
            # await engine.dispose()
            pass
        except Exception as exc:
            logger.warning("Error when closing DB connections: %s", exc)

        # Flush logs
        logging.shutdown()

    app = FastAPI(
        title="Notification Service API",
        description="API for managing notifications, templates, and user preferences",
        version="1.0.0",
        docs_url="/api/v1/docs",
        redoc_url="/api/v1/redoc",
        openapi_url="/api/v1/openapi.json",
        lifespan=lifespan,
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Project middlewares (Auth, RateLimit, Logging)
    add_middleware(app)

    # In-flight counter & drain protection middleware
    @app.middleware("http")
    async def inflight_middleware(request: Request, call_next):
        path = request.url.path or ""
        # Always allow health and metrics endpoints
        if app.state.draining and not (path.startswith("/health") or path.startswith("/metrics")):
            return JSONResponse({"detail": "Service is shutting down"}, status_code=503)

        app.state.inflight += 1
        try:
            response = await call_next(request)
            return response
        finally:
            app.state.inflight -= 1

    # Routers
    app.include_router(notification_router, prefix="/api/v1")
    app.include_router(template_router, prefix="/api/v1")
    app.include_router(preference_router, prefix="/api/v1")
    app.include_router(dev_router, prefix="/api/v1")

    # --- Endpoints ---
    @app.get("/", tags=["Root"])
    async def root() -> Dict[str, Any]:
        return {
            "message": "Welcome to the Notification Service API",
            "docs": "/api/docs",
            "redoc": "/api/redoc",
        }

    @app.get("/health/live", tags=["Health"])
    async def liveness() -> Dict[str, Any]:
        """Process is up (K8s livenessProbe). Do not include dependencies here."""
        return {"status": "alive"}

    @app.get("/health/startup", tags=["Health"])
    async def startup() -> JSONResponse:
        """Has startup finished (K8s startupProbe)?"""
        ok = bool(getattr(app.state, "startup_complete", False))
        return JSONResponse({"status": "ok" if ok else "starting"}, status_code=200 if ok else 503)

    @app.get("/health/ready", tags=["Health"])
    async def readiness() -> JSONResponse:
        """
        Is the service ready to receive traffic (K8s readinessProbe)?
        Must fail during draining and when dependencies are unreachable.
        """
        # Short-circuit when draining
        if getattr(app.state, "draining", False) or not getattr(app.state, "accepting_traffic", False):
            return JSONResponse(
                {"status": "not_ready", "reason": "draining_or_not_accepting_traffic"}, status_code=503
            )

        db_host = os.getenv("DB_HOST", "postgres")
        db_port = int(os.getenv("DB_PORT", "5432"))
        broker_url = os.getenv("EVENT_BROKER_URL", "amqp://guest:guest@rabbitmq:5672/")
        broker_host, broker_port = _parse_amqp_host_port(broker_url)

        db_ok, db_detail = await _tcp_ping(db_host, db_port)
        broker_ok, broker_detail = await _tcp_ping(broker_host, broker_port)

        ready = db_ok and broker_ok
        body = {
            "status": "ready" if ready else "not_ready",
            "checks": {
                "database": {"ok": db_ok, "target": f"{db_host}:{db_port}", "detail": db_detail},
                "event_broker": {"ok": broker_ok, "target": f"{broker_host}:{broker_port}", "detail": broker_detail},
            },
        }
        return JSONResponse(body, status_code=200 if ready else 503)

    return app

app = build_app()
