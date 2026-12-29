import logging

import pytest

from app.core.logging import REDACTED, configure_logging
from tests.conftest import DB_PASSWORD, HEALTH_TOKEN

ORIGIN = "https://toolnest.example"


def test_request_ids_are_unique(client):
    ids = {client.get("/api/v1/health").headers["X-Request-ID"] for _ in range(5)}
    assert len(ids) == 5


def test_valid_request_id_is_kept(client):
    response = client.get("/api/v1/health", headers={"X-Request-ID": "caller-id-123"})
    assert response.headers["X-Request-ID"] == response.json()["request_id"] == "caller-id-123"


@pytest.mark.parametrize("bad", ["short", "x" * 65, "has spaces in it", 'quote"injection'])
def test_unsafe_request_id_is_replaced(client, bad):
    response = client.get("/api/v1/health", headers={"X-Request-ID": bad})
    assert response.headers["X-Request-ID"] != bad


def test_access_log(read_logs, client, auth):
    response = client.get("/api/v1/health/redis?email=private@example.com", headers=auth)
    logs = read_logs()
    entry = next(entry for entry in logs if entry["logger"] == "app.access")
    assert entry["request_id"] == response.headers["X-Request-ID"]
    assert (entry["method"], entry["path"], entry["status"]) == (
        "GET",
        "/api/v1/health/redis",
        200,
    )
    assert "private@example.com" not in str(logs)
    assert HEALTH_TOKEN not in str(logs)


def test_baseline_headers(client):
    headers = client.get("/api/v1/health").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cache-Control"] == "no-store"


def test_cors_allows_only_configured_origins(client):
    allowed = client.get("/api/v1/health", headers={"Origin": ORIGIN})
    assert allowed.headers["Access-Control-Allow-Origin"] == ORIGIN
    assert "Access-Control-Allow-Credentials" not in allowed.headers
    other = client.get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in other.headers


@pytest.mark.parametrize(
    ("origin", "method", "status"),
    [
        (ORIGIN, "GET", 200),
        (ORIGIN, "DELETE", 200),
        (ORIGIN, "PUT", 400),
        ("https://evil.example", "GET", 400),
    ],
)
def test_cors_preflight(client, origin, method, status):
    headers = {"Origin": origin, "Access-Control-Request-Method": method}
    assert client.options("/api/v1/health", headers=headers).status_code == status


def test_logs_redact_secrets(read_logs, make_settings):
    configure_logging(make_settings())
    logging.getLogger("uvicorn.error").error(
        "using %s and redis://user:other-pass@host/0",
        DB_PASSWORD,
        extra={"fields": {"api_key": "abc", "nested": {"Authorization": "Bearer x"}, "n": 1}},
    )
    (entry,) = read_logs()
    assert DB_PASSWORD not in str(entry) and "other-pass" not in str(entry)
    assert entry["api_key"] == entry["nested"]["Authorization"] == REDACTED
    assert entry["n"] == 1
