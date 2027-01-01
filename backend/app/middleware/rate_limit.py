"""Limits per visitor, checked before a request body is read.

Counts are kept in Redis, or in PostgreSQL where there is no Redis, so they hold across API
processes. While that cannot be asked no upload is accepted, and each process counts the other
requests by itself. A visitor is an IP address (for IPv6 the /64
network, which one customer usually gets as a whole). Only a keyed hash of it is
stored, for at most two hours, and it is never logged.
"""

import hashlib
import hmac
import ipaddress
import logging
import time
from collections import Counter
from collections.abc import Callable

import redis.exceptions
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings
from app.core.logging import describe_exception
from app.core.responses import error_response
from app.services.limits import (
    HOUR,
    MINUTE,
    PLACE_MARGIN_SECONDS,
    UPLOADS_UNAVAILABLE,
    DatabaseStore,
    Limits,
    LimitStore,
    RedisStore,
    Refusal,
    Upload,
    rate_limited,
    seconds_until_room,
)

__all__ = ["HOUR", "MINUTE", "PLACE_MARGIN_SECONDS", "RateLimitMiddleware", "seconds_until_room"]

logger = logging.getLogger(__name__)

# After a failure, answer without asking again for this long, so that requests do not queue up.
REDIS_PAUSE_SECONDS = 5


def visitor(address: str) -> str:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network((int(ip), 64), strict=False))
    return str(ip)


def client_address(scope: Scope, hops: int) -> str:
    """The address that the last trusted proxy saw. Everything before it can be forged."""
    if hops:
        values = ",".join(Headers(scope=scope).getlist("x-forwarded-for")).split(",")
        if len(values) >= hops and (address := values[-hops].strip()):
            return address
    # Behind a proxy that uvicorn trusts, it has already put the visitor's own address here.
    return scope["client"][0] if scope.get("client") else "unknown"


def limit_store(state: object) -> LimitStore:
    """Redis if there is one, otherwise the database."""
    if (client := getattr(state, "redis", None)) is not None:
        return RedisStore(client)
    return DatabaseStore(state.database)


class RateLimitMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        settings: Settings,
        upload_path: str,
        jobs_path: str,
        exempt: str,
    ) -> None:
        self.app = app
        self._secret = settings.health_token.get_secret_value().encode()
        self._upload_path = upload_path
        self._jobs_path = jobs_path
        self._exempt = exempt
        self._hops = settings.trusted_proxy_hops
        self._limits = Limits(settings)
        self._jobs = {MINUTE: settings.rate_limit_jobs_per_minute}
        self._others = {MINUTE: settings.rate_limit_requests_per_minute}
        self._paused_until = 0.0
        # Used only while the store cannot be asked.
        self._local: Counter[tuple[str, str]] = Counter()
        self._local_window = 0

    def _hash(self, scope: Scope) -> str:
        address = visitor(client_address(scope, self._hops))
        message = f"rate-limit:{address}".encode()
        return hmac.new(self._secret, message, hashlib.sha256).hexdigest()[:32]

    def _count_locally(self, group: str, who: str, limit: int) -> int:
        """Like _count for one minute, but in this process only."""
        now = int(time.time())
        if self._local_window != now // MINUTE:
            self._local_window = now // MINUTE
            self._local.clear()
        self._local[group, who] += 1
        return MINUTE - now % MINUTE if self._local[group, who] > limit else 0

    async def _ask[T](self, scope: Scope, question: Callable[..., T], *values: object) -> T | None:
        """Run a question to the store in a thread. None if the store cannot be asked."""
        if time.monotonic() < self._paused_until:
            return None
        try:
            store = limit_store(scope["app"].state)
            return await run_in_threadpool(question, store, *values)
        except (redis.exceptions.RedisError, SQLAlchemyError) as exc:
            self._paused_until = time.monotonic() + REDIS_PAUSE_SECONDS
            logger.error("Rate limits unavailable", extra={"fields": describe_exception(exc)})
            return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == self._exempt:
            await self.app(scope, receive, send)
            return
        who = self._hash(scope)
        # For routes that reserve an upload themselves.
        scope.setdefault("state", {})["visitor"] = who
        if scope["path"] == self._upload_path:
            await self._upload(scope, receive, send, who)
            return
        if scope["path"] == self._jobs_path:
            group, limits = "job", self._jobs
        else:
            group, limits = "other", self._others
        wait = await self._ask(scope, self._limits.count, group, who, limits)
        if wait is None:
            # Existing work stays reachable, but not without any limit.
            wait = self._count_locally(group, who, limits[MINUTE])
        if wait:
            await self._refuse(rate_limited(wait), scope, receive, send)
            return
        await self.app(scope, receive, send)

    async def _upload(self, scope: Scope, receive: Receive, send: Send, who: str) -> None:
        length = Headers(scope=scope).get("content-length", "")
        # Without a usable length, as much as a body may have. BodySizeLimitMiddleware refuses more.
        largest = self._limits.largest_body
        known = length.isascii() and length.isdigit() and len(length) <= 20
        size = min(int(length), largest) if known else largest
        upload = await self._ask(scope, self._limits.begin_upload, who, size)
        if not isinstance(upload, Upload):
            # Uploads cost the most, so without working limits there are none.
            await self._refuse(upload or UPLOADS_UNAVAILABLE, scope, receive, send)
            return
        received, stored = 0, False

        async def counting_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            return message

        async def watching_send(message: Message) -> None:
            nonlocal stored
            if message["type"] == "http.response.start":
                stored = message["status"] == 201
            await send(message)

        try:
            await self.app(scope, counting_receive, watching_send)
        finally:
            # Only what is stored counts. Failed attempts are limited by their number.
            used = received if stored else 0
            await self._ask(scope, lambda store: store.end(upload, used))

    @staticmethod
    async def _refuse(refusal: Refusal, scope: Scope, receive: Receive, send: Send) -> None:
        response = error_response(
            refusal.status,
            refusal.code,
            refusal.message,
            headers={"Retry-After": str(refusal.wait)},
        )
        await response(scope, receive, send)
