import io
import logging
from types import SimpleNamespace

import pytest

from app.core.config import Settings, load_settings

HEALTH_TOKEN = "unit-test-health-token-0123456789abcdef"
DB_PASSWORD = "db-p4ssword-sentinel"
REDIS_PASSWORD = "redis-p4ssword-sentinel"


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stop a developer's real environment variables from reaching the tests."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


@pytest.fixture(autouse=True)
def log_output(monkeypatch: pytest.MonkeyPatch) -> io.StringIO:
    """Send application logs to a buffer; pytest closes its own stdout between test phases."""
    buffer = io.StringIO()
    monkeypatch.setattr("app.core.logging.sys", SimpleNamespace(stdout=buffer))
    # The test client logs full URLs itself; that is not application output.
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    return buffer


@pytest.fixture
def make_settings():
    """Build settings without reading .env, so tests never see real credentials."""

    def factory(**overrides: object) -> Settings:
        values = {
            "environment": "test",
            "database_url": f"postgresql+psycopg://app:{DB_PASSWORD}@db.invalid:5432/app",
            "redis_url": f"redis://:{REDIS_PASSWORD}@redis.invalid:6379/0",
            "health_token": HEALTH_TOKEN,
            "cors_origins": ["https://toolnest.example"],
            # Out of the way, except in the tests about them.
            "max_concurrent_uploads_per_visitor": 1000,
            "rate_limit_uploads_per_minute": 100_000,
            "rate_limit_uploads_per_hour": 100_000,
            "rate_limit_jobs_per_minute": 100_000,
            "rate_limit_requests_per_minute": 100_000,
        }
        return load_settings(_env_file=None, **(values | overrides))

    return factory
