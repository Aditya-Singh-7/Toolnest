"""Shows when cleanup last succeeded, so that monitoring notices if it stops."""

import time

from redis import Redis

_KEY = "toolnest:cleanup:succeeded"


def record_cleanup(redis: Redis) -> None:
    redis.set(_KEY, int(time.time()))


def seconds_since_cleanup(redis: Redis) -> int | None:
    """None if no cleanup is known, for example because Redis lost its data."""
    value = redis.get(_KEY)
    return None if value is None else max(0, int(time.time()) - int(value))
