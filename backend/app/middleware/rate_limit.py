"""Limits per visitor, checked before a request body is read.

Counts are kept in Redis, so they hold across API processes. A visitor is an IP address (for IPv6
the /64 network, which one customer usually gets as a whole). Redis holds only a keyed hash of it,
for at most the length of the window, and it is never logged.
"""

import hashlib
import hmac
import ipaddress
import logging
import time
from collections import Counter

import redis.exceptions
from redis import Redis
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import Settings
from app.core.logging import describe_exception
from app.core.responses import error_response

logger = logging.getLogger(__name__)

MINUTE, HOUR = 60, 3600
# After a failure, answer without asking Redis for this long, so that requests do not queue up.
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


class RateLimitMiddleware:
    def __init__(
        self, app: ASGIApp, settings: Settings, upload_path: str, jobs_path: str, exempt: str
    ) -> None:
        self.app = app
        self._secret = settings.health_token.get_secret_value().encode()
        self._upload_path = upload_path
        self._jobs_path = jobs_path
        self._exempt = exempt
        self._uploads = {
            MINUTE: settings.rate_limit_uploads_per_minute,
            HOUR: settings.rate_limit_uploads_per_hour,
        }
        self._jobs = {MINUTE: settings.rate_limit_jobs_per_minute}
        self._others = {MINUTE: settings.rate_limit_requests_per_minute}
        self._max_uploading = settings.max_concurrent_uploads_per_visitor
        self._uploading: Counter[str] = Counter()
        self._redis_paused_until = 0.0

    def _hash(self, scope: Scope) -> str:
        # Behind a trusted proxy, uvicorn has already put the visitor's own address here.
        address = visitor(scope["client"][0] if scope.get("client") else "unknown")
        message = f"rate-limit:{address}".encode()
        return hmac.new(self._secret, message, hashlib.sha256).hexdigest()[:32]

    def _count(self, redis: Redis, group: str, who: str, limits: dict[int, int]) -> int:
        """Count a request. Returns the seconds to wait, or 0 if it is within the limits."""
        now = int(time.time())
        with redis.pipeline(transaction=True) as pipeline:
            for seconds in limits:
                key = f"toolnest:rate:{group}:{seconds}:{now // seconds}:{who}"
                pipeline.incr(key)
                pipeline.expire(key, seconds)
            counts = pipeline.execute()[::2]
        return max(
            seconds - now % seconds if count > limit else 0
            for (seconds, limit), count in zip(limits.items(), counts, strict=False)
        )

    async def _check(
        self, scope: Scope, group: str, who: str, limits: dict[int, int]
    ) -> int | None:
        """Like _count, or None if Redis cannot be asked."""
        if time.monotonic() < self._redis_paused_until:
            return None
        try:
            return await run_in_threadpool(
                self._count, scope["app"].state.redis, group, who, limits
            )
        except redis.exceptions.RedisError as exc:
            self._redis_paused_until = time.monotonic() + REDIS_PAUSE_SECONDS
            logger.error("Rate limits unavailable", extra={"fields": describe_exception(exc)})
            return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == self._exempt:
            await self.app(scope, receive, send)
            return
        who = self._hash(scope)
        uploading = scope["path"] == self._upload_path
        if uploading:
            group, limits = "upload", self._uploads
        elif scope["path"] == self._jobs_path:
            group, limits = "job", self._jobs
        else:
            group, limits = "other", self._others

        wait = await self._check(scope, group, who, limits)
        if wait is None and uploading:
            # Uploads cost the most, so they need a working limit. Existing work stays reachable.
            response = error_response(
                503,
                "uploads_unavailable",
                "Uploads are temporarily unavailable. Please try again",
                headers={"Retry-After": "10"},
            )
            await response(scope, receive, send)
            return
        if uploading and not wait and self._uploading[who] >= self._max_uploading:
            wait = 10
        if wait:
            response = error_response(
                429,
                "rate_limited",
                "Too many requests. Please wait before trying again",
                headers={"Retry-After": str(wait)},
            )
            await response(scope, receive, send)
            return
        if not uploading:
            await self.app(scope, receive, send)
            return
        self._uploading[who] += 1
        try:
            await self.app(scope, receive, send)
        finally:
            self._uploading[who] -= 1
            if not self._uploading[who]:
                del self._uploading[who]
