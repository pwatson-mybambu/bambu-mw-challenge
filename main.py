"""FastAPI app entrypoint with basic service health checks."""

from __future__ import annotations

import asyncio
import os
from logging.config import dictConfig
from typing import Any, Dict, Tuple
from urllib.parse import urlparse

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.v1.routes import (
    notification_router,
    preference_router,
    template_router,
)
from api.v1.middleware import add_middleware


# For debugging/dev purposes only
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

dictConfig({
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {"format": "%(asctime)s %(levelname)s:%(name)s: %(message)s"}
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "formatter": "default",
        }
    },
    "root": {"level": LOG_LEVEL, "handlers": ["console"]},
})


# Create FastAPI application
app = FastAPI(
    title="Notification Service API",
    description="API for managing notifications, templates, and user preferences",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register project middlewares (Auth, RateLimit, Logging) via helper
add_middleware(app)


def _parse_amqp_host_port(url: str) -> Tuple[str, int]:
    """Parse AMQP URL to extract host and port.

    Args:
        url: AMQP connection URL (e.g., amqp://guest:guest@rabbitmq:5672/).

    Returns:
        A tuple with (host, port).
    """
    parsed = urlparse(url)
    host = parsed.hostname or "rabbitmq"
    port = parsed.port or 5672

    return host, port


async def _tcp_ping(host: str, port: int, timeout: float = 1.5) -> Tuple[bool, str]:
    """Attempt a TCP connection to a host:port within a timeout.

    Args:
        host: Target hostname.
        port: Target port.
        timeout: Timeout in seconds.

    Returns:
        Tuple (ok, detail) where ok indicates success and detail has error or 'ok'.
    """
    try:
        conn = asyncio.open_connection(host, port)
        reader, writer = await asyncio.wait_for(conn, timeout=timeout)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            # Some event loops / platforms may not implement wait_closed fully.
            pass

        return True, "ok"

    except Exception as exc:
        return False, str(exc)


# Include routers
app.include_router(notification_router, prefix="/api/v1")
app.include_router(template_router, prefix="/api/v1")
app.include_router(preference_router, prefix="/api/v1")


# Root endpoint
@app.get("/", tags=["Root"])
async def root() -> Dict[str, Any]:
    """Root endpoint that returns a welcome message."""

    return {
        "message": "Welcome to the Notification Service API",
        "docs": "/api/docs",
        "redoc": "/api/redoc",
    }


# Health check endpoint
@app.get("/health", tags=["Health"])
async def health_check() -> Dict[str, Any]:
    """Health check with TCP reachability to DB and event broker.

    This checks:
      - Postgres reachability using DB_HOST/DB_PORT.
      - RabbitMQ reachability using EVENT_BROKER_URL (host/port).
    """
    db_host = os.getenv("DB_HOST", "postgres")
    db_port = int(os.getenv("DB_PORT", "5432"))

    broker_url = os.getenv("EVENT_BROKER_URL", "amqp://guest:guest@rabbitmq:5672/")
    broker_host, broker_port = _parse_amqp_host_port(broker_url)

    db_ok, db_detail = await _tcp_ping(db_host, db_port)
    broker_ok, broker_detail = await _tcp_ping(broker_host, broker_port)

    overall = "healthy" if (db_ok and broker_ok) else "degraded"

    return {
        "status": overall,
        "version": "1.0.0",
        "checks": {
            "database": {
                "ok": db_ok,
                "target": f"{db_host}:{db_port}",
                "detail": db_detail,
            },
            "event_broker": {
                "ok": broker_ok,
                "target": f"{broker_host}:{broker_port}",
                "detail": broker_detail,
            },
        },
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
