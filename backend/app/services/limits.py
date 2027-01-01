"""How much one visitor, and all of them together, may send. Shared by every API process.

The numbers are kept in Redis, or in PostgreSQL where there is no Redis. Both only store; the
decisions are here, so they are the same for both.
"""

import math
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol
from uuid import uuid4

from redis import Redis
from sqlalchemy import delete, func, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.core.config import MULTIPART_OVERHEAD_BYTES, Settings
from app.db.models import Counter, UploadPlace, utcnow
from app.db.session import Database, take_turns

MINUTE, HOUR = 60, 3600
# A place among the simultaneous uploads is given back when the upload ends. If the process dies
# first, the place frees itself this long after the upload would have timed out.
PLACE_MARGIN_SECONDS = 30
_ALL = "toolnest:uploading:all"


@dataclass(frozen=True)
class Refusal:
    status: int
    code: str
    message: str
    wait: int


@dataclass(frozen=True)
class Upload:
    """What an accepted upload has reserved."""

    id: str
    who: str
    bytes_key: str
    reserved: int


@dataclass(frozen=True)
class Usage:
    """What is in use, including the upload that has just been added."""

    uploading: int
    uploading_all: int
    bytes_this_hour: int
    bytes_hour_before: int


class LimitStore(Protocol):
    def count(self, keys: dict[str, int]) -> list[int]:
        """Add one to each key, which lives for the given seconds. Returns the new values."""

    def begin(self, upload: Upload, before_key: str, now: float, seconds: int) -> Usage:
        """Add an upload in one step, so that uploads at the same moment see each other."""

    def end(self, upload: Upload, used: int) -> None:
        """Give the place back, and the reserved bytes that were not used."""


class RedisStore:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    def count(self, keys: dict[str, int]) -> list[int]:
        with self._redis.pipeline(transaction=True) as pipeline:
            for key, seconds in keys.items():
                pipeline.incr(key)
                pipeline.expire(key, seconds)
            return pipeline.execute()[::2]

    def begin(self, upload: Upload, before_key: str, now: float, seconds: int) -> Usage:
        with self._redis.pipeline(transaction=True) as pipeline:
            for key in (f"toolnest:uploading:{upload.who}", _ALL):
                pipeline.zremrangebyscore(key, "-inf", now)
                pipeline.zadd(key, {upload.id: now + seconds})
                pipeline.zcard(key)
                pipeline.expire(key, seconds)
            pipeline.incrby(upload.bytes_key, upload.reserved)
            pipeline.expire(upload.bytes_key, 2 * HOUR)
            pipeline.get(before_key)
            results = pipeline.execute()
        return Usage(results[2], results[6], results[8], int(results[10] or 0))

    def end(self, upload: Upload, used: int) -> None:
        with self._redis.pipeline(transaction=True) as pipeline:
            pipeline.zrem(f"toolnest:uploading:{upload.who}", upload.id)
            pipeline.zrem(_ALL, upload.id)
            if used != upload.reserved:
                pipeline.incrby(upload.bytes_key, used - upload.reserved)
                pipeline.expire(upload.bytes_key, 2 * HOUR)
            pipeline.execute()


class DatabaseStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    @staticmethod
    def _add(session: Session, key: str, amount: int, seconds: int) -> int:
        dialect = postgresql if session.get_bind().dialect.name == "postgresql" else sqlite
        insert = dialect.insert(Counter).values(
            key=key, value=amount, expires_at=utcnow() + timedelta(seconds=seconds)
        )
        return session.scalar(
            insert.on_conflict_do_update(
                index_elements=[Counter.key], set_={"value": Counter.value + amount}
            ).returning(Counter.value)
        )

    def count(self, keys: dict[str, int]) -> list[int]:
        with self._database.transaction() as session:
            return [self._add(session, key, 1, seconds) for key, seconds in keys.items()]

    def begin(self, upload: Upload, before_key: str, now: float, seconds: int) -> Usage:
        with self._database.transaction() as session:
            take_turns(session, "uploads")
            session.execute(delete(UploadPlace).where(UploadPlace.expires_at <= utcnow()))
            session.add(
                UploadPlace(
                    id=upload.id,
                    visitor=upload.who,
                    expires_at=utcnow() + timedelta(seconds=seconds),
                )
            )
            session.flush()
            places = select(func.count()).select_from(UploadPlace)
            before = session.scalar(select(Counter.value).where(Counter.key == before_key))
            return Usage(
                session.scalar(places.where(UploadPlace.visitor == upload.who)),
                session.scalar(places),
                self._add(session, upload.bytes_key, upload.reserved, 2 * HOUR),
                before or 0,
            )

    def end(self, upload: Upload, used: int) -> None:
        with self._database.transaction() as session:
            session.execute(delete(UploadPlace).where(UploadPlace.id == upload.id))
            if used != upload.reserved:
                self._add(session, upload.bytes_key, used - upload.reserved, 2 * HOUR)


def give_back_place(store: LimitStore, upload_id: str, who: str) -> None:
    """End an upload that was accepted in an earlier request. Its bytes stay counted."""
    store.end(Upload(upload_id, who, "", 0), 0)


def purge_counters(session: Session) -> None:
    for table in (Counter, UploadPlace):
        session.execute(delete(table).where(table.expires_at <= utcnow()))


def rate_limited(wait: int) -> Refusal:
    message = "Too many requests. Please wait before trying again"
    return Refusal(429, "rate_limited", message, wait)


UPLOADS_UNAVAILABLE = Refusal(
    503, "uploads_unavailable", "Uploads are temporarily unavailable. Please try again", 10
)
_TOO_MANY_AT_ONCE = Refusal(
    429, "uploads_in_progress", "Please wait until your other uploads have finished", 10
)
_BUSY = Refusal(503, "too_many_uploads", "The service is busy. Please try again", 10)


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


class Limits:
    def __init__(self, settings: Settings) -> None:
        self._uploads = {
            MINUTE: settings.rate_limit_uploads_per_minute,
            HOUR: settings.rate_limit_uploads_per_hour,
        }
        self._bytes_per_hour = settings.upload_bytes_per_hour
        self.largest_body = settings.max_upload_bytes + MULTIPART_OVERHEAD_BYTES
        self._max_uploading = settings.max_concurrent_uploads_per_visitor
        self._max_uploading_all = settings.max_concurrent_uploads
        # With a link, the browser may begin to send just before it expires.
        presigned = settings.transfer_mode == "presigned"
        longest = settings.transfer_link_seconds if presigned else settings.upload_timeout_seconds
        self._place_seconds = math.ceil(longest) + PLACE_MARGIN_SECONDS

    def count(self, store: LimitStore, group: str, who: str, limits: dict[int, int]) -> int:
        """Count a request. Returns the seconds to wait, or 0 if it is within the limits."""
        now = int(time.time())
        counts: Iterable[int] = store.count(
            {
                f"toolnest:rate:{group}:{seconds}:{now // seconds}:{who}": seconds
                for seconds in limits
            }
        )
        return max(
            seconds - now % seconds if count > limit else 0
            for (seconds, limit), count in zip(limits.items(), counts, strict=False)
        )

    def begin_upload(
        self, store: LimitStore, who: str, size: int, upload_id: str | None = None
    ) -> Upload | Refusal:
        """Reserve a place and the bytes for an upload.

        It is reserved first and checked afterwards, in one transaction: uploads that arrive at the
        same moment, at any process, each see the ones before them.
        """
        if wait := self.count(store, "upload", who, self._uploads):
            return rate_limited(wait)
        now = time.time()
        hour, passed = divmod(int(now), HOUR)
        prefix = f"toolnest:rate:upload-bytes:{HOUR}"
        upload = Upload(upload_id or uuid4().hex, who, f"{prefix}:{hour}:{who}", size)
        usage = store.begin(upload, f"{prefix}:{hour - 1}:{who}", now, self._place_seconds)
        refusal = None
        if wait := seconds_until_room(
            usage.bytes_hour_before,
            usage.bytes_this_hour - size,
            size,
            self._bytes_per_hour,
            passed,
        ):
            megabytes = self._bytes_per_hour // 1024**2
            refusal = Refusal(
                429,
                "upload_allowance_used",
                f"You can upload {megabytes} MB per hour. Please try again in {_minutes(wait)}",
                wait,
            )
        elif usage.uploading > self._max_uploading:
            refusal = _TOO_MANY_AT_ONCE
        elif usage.uploading_all > self._max_uploading_all:
            refusal = _BUSY
        if refusal:
            store.end(upload, 0)
            return refusal
        return upload
