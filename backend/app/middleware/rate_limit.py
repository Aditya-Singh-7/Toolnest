"""Limits per visitor, checked before a request body is read.

Counts are kept in Redis, so they hold across API processes. Without Redis no upload is accepted,
and each process counts the other requests by itself. A visitor is an IP address (for IPv6 the /64
network, which one customer usually gets as a whole). Redis holds only a keyed hash of it, for at
most two hours, and it is never logged.
"""

import hashlib
import hmac
import ipaddress
import logging
import math
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from uuid import uuid4

import redis.exceptions
from redis import Redis
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import MULTIPART_OVERHEAD_BYTES, Settings
from app.core.logging import describe_exception
from app.core.responses import error_response

logger = logging.getLogger(__name__)

MINUTE, HOUR = 60, 3600
# After a failure, answer without asking Redis for this long, so that requests do not queue up.
REDIS_PAUSE_SECONDS = 5
# A place among the simultaneous uploads is given back when the upload ends. If the process dies
# first, the place frees itself this long after the upload would have timed out.
PLACE_MARGIN_SECONDS = 30
_ALL = "toolnest:uploading:all"


@dataclass(frozen=True)
class _Refusal:
    status: int
    code: str
    message: str
    wait: int


@dataclass(frozen=True)
class _Upload:
    """What an accepted upload has reserved."""

    id: str
    who: str
    bytes_key: str
    reserved: int


def _rate_limited(wait: int) -> _Refusal:
    message = "Too many requests. Please wait before trying again"
    return _Refusal(429, "rate_limited", message, wait)


_UPLOADS_UNAVAILABLE = _Refusal(
    503, "uploads_unavailable", "Uploads are temporarily unavailable. Please try again", 10
)
_TOO_MANY_AT_ONCE = _Refusal(
    429, "uploads_in_progress", "Please wait until your other uploads have finished", 10
)
_BUSY = _Refusal(503, "too_many_uploads", "The service is busy. Please try again", 10)


def _minutes(seconds: int) -> str:
    minutes = -(-seconds // 60)
    return f"{minutes} minute{'' if minutes == 1 else 's'}"


def seconds_until_room(before: int, current: int, size: int, limit: int, passed: int) -> int:
    """How long until size more bytes fit into a sliding hour. 0 means now.

    The bytes of the clock hour before count in proportion to how much of it lies within the last
    60 minutes, so nobody can use two full allowances around the turn of an hour.
    """
    if before * (HOUR - passed) / HOUR + current + size <= limit:
        return 0
    room = limit - current - size
    if room >= 0:
        # Enough of the hour before must drop out. It does so by the end of this hour at the latest.
        return max(1, math.ceil(HOUR - room * HOUR / before) - passed)
    # Not within this hour, so what is used now must drop out of the next one.
    drop = max(0.0, HOUR - (limit - size) * HOUR / current)
    return HOUR - passed + math.ceil(drop)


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
        self._uploads = {
            MINUTE: settings.rate_limit_uploads_per_minute,
            HOUR: settings.rate_limit_uploads_per_hour,
        }
        self._jobs = {MINUTE: settings.rate_limit_jobs_per_minute}
        self._others = {MINUTE: settings.rate_limit_requests_per_minute}
        self._bytes_per_hour = settings.upload_bytes_per_hour
        self._largest_body = settings.max_upload_bytes + MULTIPART_OVERHEAD_BYTES
        self._max_uploading = settings.max_concurrent_uploads_per_visitor
        self._max_uploading_all = settings.max_concurrent_uploads
        self._place_seconds = math.ceil(settings.upload_timeout_seconds) + PLACE_MARGIN_SECONDS
        self._redis_paused_until = 0.0
        # Used only while Redis cannot be asked.
        self._local: Counter[tuple[str, str]] = Counter()
        self._local_window = 0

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

    def _count_locally(self, group: str, who: str, limit: int) -> int:
        """Like _count for one minute, but in this process only."""
        now = int(time.time())
        if self._local_window != now // MINUTE:
            self._local_window = now // MINUTE
            self._local.clear()
        self._local[group, who] += 1
        return MINUTE - now % MINUTE if self._local[group, who] > limit else 0

    def _begin(self, redis: Redis, who: str, size: int) -> _Upload | _Refusal:
        """Reserve a place and the bytes for an upload.

        It is reserved first and checked afterwards, in one transaction: uploads that arrive at the
        same moment, at any process, each see the ones before them.
        """
        if wait := self._count(redis, "upload", who, self._uploads):
            return _rate_limited(wait)
        now = time.time()
        hour, passed = divmod(int(now), HOUR)
        prefix = f"toolnest:rate:upload-bytes:{HOUR}"
        upload = _Upload(uuid4().hex, who, f"{prefix}:{hour}:{who}", size)
        mine = f"toolnest:uploading:{who}"
        with redis.pipeline(transaction=True) as pipeline:
            for key in (mine, _ALL):
                pipeline.zremrangebyscore(key, "-inf", now)
                pipeline.zadd(key, {upload.id: now + self._place_seconds})
                pipeline.zcard(key)
                pipeline.expire(key, self._place_seconds)
            pipeline.incrby(upload.bytes_key, size)
            pipeline.expire(upload.bytes_key, 2 * HOUR)
            pipeline.get(f"{prefix}:{hour - 1}:{who}")
            results = pipeline.execute()
        uploading, uploading_all, used, before = results[2], results[6], results[8], results[10]
        refusal = None
        if wait := seconds_until_room(
            int(before or 0), used - size, size, self._bytes_per_hour, passed
        ):
            megabytes = self._bytes_per_hour // 1024**2
            refusal = _Refusal(
                429,
                "upload_allowance_used",
                f"You can upload {megabytes} MB per hour. Please try again in {_minutes(wait)}",
                wait,
            )
        elif uploading > self._max_uploading:
            refusal = _TOO_MANY_AT_ONCE
        elif uploading_all > self._max_uploading_all:
            refusal = _BUSY
        if refusal:
            self._end(redis, upload, 0)
            return refusal
        return upload

    def _end(self, redis: Redis, upload: _Upload, used: int) -> None:
        """Give the place back, and the reserved bytes that were not used."""
        with redis.pipeline(transaction=True) as pipeline:
            pipeline.zrem(f"toolnest:uploading:{upload.who}", upload.id)
            pipeline.zrem(_ALL, upload.id)
            if used != upload.reserved:
                pipeline.incrby(upload.bytes_key, used - upload.reserved)
                pipeline.expire(upload.bytes_key, 2 * HOUR)
            pipeline.execute()

    async def _ask[T](self, scope: Scope, question: Callable[..., T], *values: object) -> T | None:
        """Run a question to Redis in a thread. None if Redis cannot be asked."""
        if time.monotonic() < self._redis_paused_until:
            return None
        try:
            return await run_in_threadpool(question, scope["app"].state.redis, *values)
        except redis.exceptions.RedisError as exc:
            self._redis_paused_until = time.monotonic() + REDIS_PAUSE_SECONDS
            logger.error("Rate limits unavailable", extra={"fields": describe_exception(exc)})
            return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == self._exempt:
            await self.app(scope, receive, send)
            return
        who = self._hash(scope)
        if scope["path"] == self._upload_path:
            await self._upload(scope, receive, send, who)
            return
        if scope["path"] == self._jobs_path:
            group, limits = "job", self._jobs
        else:
            group, limits = "other", self._others
        wait = await self._ask(scope, self._count, group, who, limits)
        if wait is None:
            # Existing work stays reachable, but not without any limit.
            wait = self._count_locally(group, who, limits[MINUTE])
        if wait:
            await self._refuse(_rate_limited(wait), scope, receive, send)
            return
        await self.app(scope, receive, send)

    async def _upload(self, scope: Scope, receive: Receive, send: Send, who: str) -> None:
        length = Headers(scope=scope).get("content-length", "")
        # Without a usable length, as much as a body may have. BodySizeLimitMiddleware refuses more.
        known = length.isascii() and length.isdigit() and len(length) <= 20
        size = min(int(length), self._largest_body) if known else self._largest_body
        upload = await self._ask(scope, self._begin, who, size)
        if not isinstance(upload, _Upload):
            # Uploads cost the most, so without working limits there are none.
            await self._refuse(upload or _UPLOADS_UNAVAILABLE, scope, receive, send)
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
            await self._ask(scope, self._end, upload, received if stored else 0)

    @staticmethod
    async def _refuse(refusal: _Refusal, scope: Scope, receive: Receive, send: Send) -> None:
        response = error_response(
            refusal.status,
            refusal.code,
            refusal.message,
            headers={"Retry-After": str(refusal.wait)},
        )
        await response(scope, receive, send)
