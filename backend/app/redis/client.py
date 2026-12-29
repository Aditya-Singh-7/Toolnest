"""Redis connection management."""

from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.core.config import Settings


def create_redis_client(settings: Settings) -> Redis:
    """Create a pooled client. Connections open on first use, so startup needs no Redis."""
    timeout = settings.redis_timeout_seconds
    return Redis.from_url(
        settings.redis_url.get_secret_value(),
        socket_connect_timeout=timeout,
        socket_timeout=timeout,
        health_check_interval=30,
        # One immediate retry replaces a stale pooled connection; more would delay failures.
        retry=Retry(NoBackoff(), 1),
    )
