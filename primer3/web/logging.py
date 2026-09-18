"""Structured logging and request ID middleware."""
from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable

from fastapi import FastAPI, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware


class RequestBodyLimitMiddleware:
    """Reject request bodies larger than a configured byte limit.

    This is a pure ASGI middleware so oversized chunked requests are stopped
    while being received, rather than buffered by ``Request.body()`` first.
    """

    def __init__(self, app, max_body_size: int):
        self.app = app
        self.max_body_size = max_body_size

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = dict(scope.get("headers", [])).get(b"content-length")
        if declared:
            try:
                if int(declared) > self.max_body_size:
                    await self._reject(send)
                    return
            except ValueError:
                pass
        total = 0
        rejected = False
        sent_rejection = False

        async def limited_receive():
            nonlocal total, rejected
            message = await receive()
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > self.max_body_size:
                    rejected = True
                    return {"type": "http.disconnect"}
            return message

        async def limited_send(message):
            nonlocal sent_rejection
            if rejected and message["type"] == "http.response.start":
                await self._reject(send)
                sent_rejection = True
            elif not rejected:
                await send(message)

        await self.app(scope, limited_receive, limited_send)
        if rejected and not sent_rejection:
            await self._reject(send)

    async def _reject(self, send):
        body = b"Request body too large"
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"text/plain"),
                                 (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


def setup_logging(level: int = logging.INFO) -> None:
    """Configure structured logging."""
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        force=True,
    )
    # Reduce noise from libraries
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("multipart").setLevel(logging.WARNING)


def resolve_log_level(value: str | int) -> int:
    """Map a configured level name to a ``logging`` level constant."""
    if isinstance(value, int):
        return value
    level = logging.getLevelName(str(value).strip().upper())
    if not isinstance(level, int):
        raise ValueError(f"Unsupported log level: {value!r}")
    return level


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Add X-Request-ID header and make it available in request.state."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Always generate the correlation ID server-side. Trusting a client
        # supplied value permits log correlation spoofing and control characters.
        request_id = str(uuid.uuid4())
        request.state.request_id = request_id

        start = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - start

        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time"] = f"{elapsed:.4f}"

        # Log slow requests
        logger = logging.getLogger("primer3.web")
        if elapsed > 1.0:
            logger.warning(
                "Slow request: %s %s took %.3fs (request_id=%s)",
                request.method,
                request.url.path,
                elapsed,
                request_id,
            )

        return response


def register_middleware(app: FastAPI, max_body_size: int | None = None) -> None:
    """Register request ID and bounded request-body middleware."""
    if max_body_size and max_body_size > 0:
        app.add_middleware(RequestBodyLimitMiddleware, max_body_size=max_body_size)
    app.add_middleware(RequestIdMiddleware)
