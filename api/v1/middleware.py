from __future__ import annotations

import logging
import time
import uuid
from typing import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware


logger = logging.getLogger(__name__)


class AuthMiddleware(BaseHTTPMiddleware):
    """Authentication middleware (placeholder).

    Extracts a Bearer token (if present) and places a `user_id` in `request.state`.
    Replace this with real token validation (JWT, session, etc.) when needed.
    """

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header.split(" ", 1)[1].strip()
            request.state.user_id = token or "anonymous"
        else:
            request.state.user_id = "anonymous"

        response = await call_next(request)

        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Rate limiting middleware (placeholder).

    Adds static headers to illustrate a rate limit contract. Replace with a
    real limiter (e.g., Redis-backed token bucket) if required by the challenge.
    """

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)

        # Add rate limit headers to the response
        response.headers["X-RateLimit-Limit"] = "100"
        response.headers["X-RateLimit-Remaining"] = "99"
        response.headers["X-RateLimit-Reset"] = str(int(time.time()) + 3600)

        return response


class LoggingMiddleware(BaseHTTPMiddleware):
    """Request/response logging with a per-request ID."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = str(uuid.uuid4())
        start = time.perf_counter()

        logger.info("Request %s: %s %s", request_id, request.method, request.url.path)

        response = await call_next(request)
        elapsed = time.perf_counter() - start

        logger.info(
            "Response %s: %s (%.4fs)", request_id, response.status_code, elapsed
        )

        response.headers["X-Request-ID"] = request_id

        return response


def add_middleware(app: FastAPI) -> None:
    """Register all middlewares on the FastAPI app.

    Args:
        app: FastAPI application instance.
    """
    app.add_middleware(LoggingMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(AuthMiddleware)

    return
