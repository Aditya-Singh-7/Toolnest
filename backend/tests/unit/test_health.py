import time
from datetime import timedelta
from uuid import UUID

import pytest
import redis.exceptions
import sqlalchemy.exc
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.db.models import Job, utcnow
from tests.support import make_pdf

DIAGNOSTICS = [f"/api/v1/health/{name}" for name in ("database", "redis", "storage")]
CLEANUP = "/api/v1/health/cleanup"
QUEUE = "/api/v1/health/queue"
USAGE, FAILURES = "/api/v1/health/usage", "/api/v1/health/failures"


def test_liveness_is_public_and_checks_no_dependencies(app, client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "data": {"status": "ok"},
        "request_id": response.headers["X-Request-ID"],
    }
    app.state.database.ping.assert_not_called()
    app.state.redis.ping.assert_not_called()


@pytest.mark.parametrize("path", [*DIAGNOSTICS, CLEANUP, QUEUE, USAGE, FAILURES])
@pytest.mark.parametrize("headers", [{}, {"X-Health-Token": "wrong"}, {"X-Health-Token": b"\xff"}])
def test_diagnostics_require_the_token(app, client, path, headers):
    response = client.get(path, headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
    app.state.database.ping.assert_not_called()
    app.state.redis.ping.assert_not_called()


@pytest.mark.parametrize("path", DIAGNOSTICS)
def test_diagnostics_succeed(client, auth, path):
    response = client.get(path, headers=auth)
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] == "ok" and data["latency_ms"] >= 0


@pytest.mark.parametrize(
    ("name", "error"),
    [
        ("database", sqlalchemy.exc.OperationalError("SELECT 1", {}, Exception("host secret-db"))),
        ("database", sqlalchemy.exc.TimeoutError("pool secret-db")),
        ("redis", redis.exceptions.ConnectionError("secret-redis:6379")),
        ("redis", redis.exceptions.TimeoutError("secret-redis:6379")),
        ("redis", redis.exceptions.AuthenticationError("secret-redis")),
    ],
)
def test_unavailable_dependency_returns_safe_503(read_logs, app, client, auth, name, error):
    getattr(app.state, name).ping.side_effect = error
    response = client.get(f"/api/v1/health/{name}", headers=auth)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == f"{name}_unavailable"
    assert "secret" not in response.text
    logs = read_logs()
    assert any(type(error).__name__ in entry.get("exception_type", "") for entry in logs)
    assert "secret" not in str(logs)


@pytest.mark.parametrize(("age", "status"), [(None, 503), (0, 200), (590, 200), (700, 503)])
def test_cleanup_diagnostic(app, client, auth, age, status):
    app.state.redis.get.return_value = None if age is None else str(int(time.time()) - age).encode()
    response = client.get(CLEANUP, headers=auth)
    assert response.status_code == status
    if status == 503:
        assert response.json()["error"]["code"] == "cleanup_overdue"
    else:
        assert age <= response.json()["data"]["seconds_since_success"] <= age + 5


def test_cleanup_diagnostic_without_redis(app, client, auth):
    app.state.redis.get.side_effect = redis.exceptions.ConnectionError("secret-redis")
    response = client.get(CLEANUP, headers=auth)
    assert (response.status_code, "secret" in response.text) == (503, False)


def test_usage_diagnostic(pipeline, auth):
    size = len(make_pdf())
    pipeline.settings.max_stored_bytes = 10 * size
    for _ in range(6):
        assert pipeline.upload().status_code == 201
    data = pipeline.client.get(USAGE, headers=auth).json()["data"]
    assert data == {"status": "ok", "stored_bytes": 6 * size, "percent": 60}
    assert pipeline.upload().status_code == 201
    response = pipeline.client.get(USAGE, headers=auth)
    assert (response.status_code, response.json()["error"]["code"]) == (503, "storage_filling_up")
    assert pipeline.upload().status_code == 201, "it is a warning, and uploads go on"


def test_failures_diagnostic(pipeline, auth):
    pipeline.settings.failed_jobs_alert = 2
    jobs = [pipeline.submit()[0] for _ in range(4)]

    def fail(job_id, code, minutes=1):
        ended = utcnow() - timedelta(minutes=minutes)
        values = {"status": "failed", "error_code": code, "completed_at": ended}
        with pipeline.database.transaction() as session:
            session.execute(update(Job).where(Job.id == UUID(job_id)).values(**values))

    fail(jobs[0], "worker_lost")
    fail(jobs[1], "invalid_file")
    fail(jobs[2], "temporary_failure", minutes=61)
    assert pipeline.client.get(FAILURES, headers=auth).json()["data"]["failed_jobs"] == 1
    fail(jobs[3], "temporary_failure")
    response = pipeline.client.get(FAILURES, headers=auth)
    assert (response.status_code, response.json()["error"]["code"]) == (503, "jobs_failing")


def test_api_docs_are_hidden_in_production(make_app):
    with TestClient(make_app()) as client:
        assert client.get("/docs").status_code == 200
        assert client.get("/openapi.json").status_code == 200
    with TestClient(make_app(environment="production")) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
