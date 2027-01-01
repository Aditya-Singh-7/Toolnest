"""Shows when cleanup last succeeded, so that monitoring notices if it stops."""

import time
from datetime import timedelta

from redis import Redis

from app.db.models import Counter, utcnow
from app.db.session import Database

_KEY = "toolnest:cleanup:succeeded"


def record_cleanup(store: Redis | Database) -> None:
    now = int(time.time())
    if isinstance(store, Database):
        with store.transaction() as session:
            kept = utcnow() + timedelta(days=30)
            session.merge(Counter(key=_KEY, value=now, expires_at=kept))
    else:
        store.set(_KEY, now)


def seconds_since_cleanup(store: Redis | Database) -> int | None:
    """None if no cleanup is known, for example because Redis lost its data."""
    if isinstance(store, Database):
        with store.transaction() as session:
            found = session.get(Counter, _KEY)
            value = found and found.value
    else:
        value = store.get(_KEY)
    return None if value is None else max(0, int(time.time()) - int(value))
