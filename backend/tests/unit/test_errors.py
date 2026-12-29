"""Error handling, exercised through temporary routes that exist only in these tests."""

import asyncio
from typing import Annotated

import pytest
from fastapi import HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.core.errors import AppError
from tests.conftest import DB_PASSWORD


class Item(BaseModel):
    count: int


@pytest.fixture
def app(make_app):
    return add_routes(make_app(max_request_body_bytes=100, request_timeout_seconds=0.2))


def add_routes(app):
    @app.get("/boom")
    def boom():
        raise RuntimeError(f"failed with {DB_PASSWORD}")

    @app.get("/slow")
    async def slow():
        await asyncio.sleep(5)

    @app.get("/inner-timeout")
    async def inner_timeout():
        raise TimeoutError

    @app.get("/app-error")
    def app_error():
        raise AppError(409, "conflict_example", "Safe message")

    @app.get("/http/{status}")
    def http_error(status: int):
        raise HTTPException(status, "detail text")

    @app.get("/query")
    def query(limit: Annotated[int, Query(le=10)]):
        return limit

    @app.post("/items")
    def items(item: Item):
        return item

    @app.get("/broken-stream")
    async def broken_stream():
        async def body():
            yield b"partial"
            raise RuntimeError("stream failed")

        return StreamingResponse(body())

    return app


def assert_error(response, status, code):
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"success", "error", "request_id"}
    assert body["success"] is False
    assert body["error"]["code"] == code
    assert body["request_id"] == response.headers["X-Request-ID"]
    return body["error"]


def test_framework_errors_use_the_envelope(client):
    assert_error(client.get("/missing"), 404, "not_found")
    response = client.post("/api/v1/health")
    assert_error(response, 405, "method_not_allowed")
    assert "GET" in response.headers["Allow"]


def test_expected_errors(client):
    assert assert_error(client.get("/app-error"), 409, "conflict_example")["message"] == (
        "Safe message"
    )
    assert assert_error(client.get("/http/403"), 403, "forbidden")["message"] == "detail text"
    # 5xx details are never passed on.
    assert "detail" not in assert_error(client.get("/http/502"), 502, "bad_gateway")["message"]


def test_validation_errors_name_fields_without_echoing_input(client):
    error = assert_error(client.get("/query?limit=PRIVATE"), 422, "validation_error")
    assert error["details"][0]["field"] == "query.limit"
    assert "PRIVATE" not in str(error)

    error = assert_error(client.post("/items", json={"count": "PRIVATE"}), 422, "validation_error")
    assert error["details"][0]["field"] == "body.count"
    assert "PRIVATE" not in str(error)


@pytest.mark.parametrize("environment", ["test", "production"])
def test_unhandled_exception_is_contained(read_logs, make_app, environment):
    from fastapi.testclient import TestClient

    with TestClient(add_routes(make_app(environment=environment))) as client:
        response = client.get("/boom", headers={"Origin": "https://toolnest.example"})
    assert_error(response, 500, "internal_server_error")
    assert "RuntimeError" not in response.text and DB_PASSWORD not in response.text
    assert response.headers["Access-Control-Allow-Origin"] == "https://toolnest.example"

    logs = read_logs()
    entry = next(entry for entry in logs if entry["message"] == "Unhandled exception")
    assert entry["request_id"] == response.headers["X-Request-ID"]
    assert entry["exception_type"] == "builtins.RuntimeError"
    assert "in boom" in entry["exception_location"]
    assert ("traceback" in entry) is (environment != "production")
    assert DB_PASSWORD not in str(logs)


def test_slow_request_times_out(client):
    assert_error(client.get("/slow"), 504, "request_timeout")


def test_unrelated_timeout_error_is_not_reported_as_request_timeout(client):
    assert_error(client.get("/inner-timeout"), 500, "internal_server_error")


def test_body_size_limit(client):
    assert client.post("/items", json={"count": 1}).status_code == 200
    assert_error(client.post("/items", content=b"x" * 101), 413, "content_too_large")


def test_body_size_limit_without_content_length(client):
    response = client.post(
        "/items",
        content=(b"x" * 60 for _ in range(3)),
        headers={"Content-Type": "application/json"},
    )
    assert_error(response, 413, "content_too_large")


def test_invalid_content_length(client):
    response = client.post("/items", content=b"{}", headers={"Content-Length": "-1"})
    assert_error(response, 400, "bad_request")


def test_failure_after_response_started_is_logged_once(read_logs, client):
    client.get("/broken-stream")
    messages = [entry["message"] for entry in read_logs()]
    assert messages.count("Unhandled exception") == 1


def test_started_response_gets_its_own_time_limit(make_app):
    """A download may take longer than an ordinary request, but not forever."""
    from fastapi.testclient import TestClient

    app = make_app(request_timeout_seconds=0.2, download_timeout_seconds=0.6)

    @app.get("/stream/{seconds}")
    async def stream(seconds: float):
        async def body():
            yield b"start"
            await asyncio.sleep(seconds)
            yield b"end"

        return StreamingResponse(body())

    with TestClient(app) as client:
        assert client.get("/stream/0.4").content == b"startend"
        assert b"end" not in client.get("/stream/5").content


def test_concurrent_uploads_are_limited():
    from app.middleware.safeguards import ConcurrencyLimitMiddleware

    async def scenario():
        release, statuses = asyncio.Event(), []

        async def inner(scope, receive, send):
            await release.wait()
            await send({"type": "http.response.start", "status": 201, "headers": []})

        async def call(path):
            async def send(message):
                if message["type"] == "http.response.start":
                    statuses.append((path, message["status"]))

            await limited({"type": "http", "path": path}, None, send)

        limited = ConcurrencyLimitMiddleware(inner, "/upload", 2)
        tasks = [asyncio.create_task(call(p)) for p in ("/upload", "/upload", "/upload", "/other")]
        await asyncio.sleep(0.01)
        assert statuses == [("/upload", 503)]
        release.set()
        await asyncio.gather(*tasks)
        # Finished uploads free their places.
        await call("/upload")
        return statuses

    statuses = asyncio.run(scenario())
    assert statuses.count(("/upload", 201)) == 3
    assert statuses.count(("/other", 201)) == 1
