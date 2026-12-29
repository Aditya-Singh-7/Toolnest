"""Request size and time limits, and the last-resort error handler.

These are plain ASGI middleware so they also cover request bodies as they stream in.
"""

import asyncio
import logging
import re

from fastapi import HTTPException
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.responses import error_response

logger = logging.getLogger(__name__)


class ErrorBoundaryMiddleware:
    """Turn timeouts and unexpected exceptions into safe JSON errors.

    Starlette's own handler for unexpected exceptions re-raises them for the server to log
    with a full traceback, and responds outside our middleware (no CORS or request ID headers).
    """

    def __init__(
        self,
        app: ASGIApp,
        timeout_seconds: float,
        response_timeout_seconds: float,
        path_timeouts: dict[str, float] | None = None,
    ) -> None:
        self.app = app
        self.timeout_seconds = timeout_seconds
        # Allowed for sending the body once a response has started, such as a large download.
        self.response_timeout_seconds = response_timeout_seconds
        self.path_timeouts = path_timeouts or {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        response_started = False

        async def tracked_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                deadline = asyncio.get_running_loop().time() + self.response_timeout_seconds
                timeout.reschedule(deadline)
            await send(message)

        timeout = asyncio.timeout(self.path_timeouts.get(scope["path"], self.timeout_seconds))
        try:
            async with timeout:
                await self.app(scope, receive, tracked_send)
            return
        except Exception as exc:
            if timeout.expired():
                logger.warning("Request timed out")
                response = error_response(504, "request_timeout", "The request took too long")
            else:
                logger.error("Unhandled exception", exc_info=exc)
                response = error_response(
                    500, "internal_server_error", "An unexpected error occurred"
                )
        # If a response has begun, returning makes the server drop the incomplete connection.
        if not response_started:
            await response(scope, receive, send)


class BodySizeLimitMiddleware:
    """Reject oversized bodies by Content-Length, and count bytes for chunked requests."""

    def __init__(
        self, app: ASGIApp, max_bytes: int, path_limits: dict[str, int] | None = None
    ) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.path_limits = path_limits or {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        max_bytes = self.path_limits.get(scope["path"], self.max_bytes)
        content_length = Headers(scope=scope).get("content-length", "0")
        if not re.fullmatch(r"[0-9]{1,20}", content_length):
            response = error_response(400, "bad_request", "Invalid Content-Length header")
            await response(scope, receive, send)
            return
        if int(content_length) > max_bytes:
            response = error_response(413, "content_too_large", "The request body is too large")
            await response(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > max_bytes:
                    # FastAPI re-raises HTTPException while parsing a body, so this reaches
                    # the central handler.
                    raise HTTPException(413, "The request body is too large")
            return message

        await self.app(scope, limited_receive, send)


class ConcurrencyLimitMiddleware:
    """Refuse requests to one path beyond a number in progress, before reading their bodies."""

    def __init__(self, app: ASGIApp, path: str, max_concurrent: int) -> None:
        self.app = app
        self.path = path
        self.max_concurrent = max_concurrent
        self._active = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] != self.path:
            await self.app(scope, receive, send)
            return
        if self._active >= self.max_concurrent:
            response = error_response(
                503,
                "too_many_uploads",
                "The service is busy. Please try again",
                headers={"Retry-After": "10"},
            )
            await response(scope, receive, send)
            return
        self._active += 1
        try:
            await self.app(scope, receive, send)
        finally:
            self._active -= 1
