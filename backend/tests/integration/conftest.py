"""Integration tests use only TEST_DATABASE_URL and TEST_REDIS_URL, never the app's own URLs."""

import os
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from app.main import create_app

LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def _test_url(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        if os.environ.get("REQUIRE_INTEGRATION"):
            pytest.fail(f"{name} is not set, but REQUIRE_INTEGRATION is")
        pytest.skip(f"{name} is not set")
    return value


@pytest.fixture(scope="session")
def database_url() -> str:
    value = _test_url("TEST_DATABASE_URL")
    url = make_url(value)
    if url.host not in LOOPBACK or not (url.database or "").endswith("_test") or url.query:
        pytest.fail("TEST_DATABASE_URL must be a local database whose name ends in _test")
    return value


@pytest.fixture(scope="session")
def redis_url() -> str:
    value = _test_url("TEST_REDIS_URL")
    if urlsplit(value).hostname not in LOOPBACK:
        pytest.fail("TEST_REDIS_URL must point to a local Redis")
    return value


@pytest.fixture
def run_app(make_settings):
    """Start the real app with the given settings."""
    clients = []

    def factory(**overrides: object) -> TestClient:
        client = TestClient(create_app(make_settings(**overrides)))
        client.__enter__()
        clients.append(client)
        return client

    yield factory
    for client in clients:
        client.__exit__(None, None, None)
