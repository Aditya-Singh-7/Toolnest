from uuid import uuid4

import pytest

from app.redis.client import create_redis_client

pytestmark = pytest.mark.integration


def test_diagnostic_endpoint(run_app, redis_url, make_settings):
    client = run_app(redis_url=redis_url)
    token = make_settings().health_token.get_secret_value()
    response = client.get("/api/v1/health/redis", headers={"X-Health-Token": token})
    assert response.status_code == 200, response.text


def test_read_and_write(make_settings, redis_url):
    client = create_redis_client(make_settings(redis_url=redis_url))
    key = f"toolnest-test:{uuid4().hex}"
    try:
        client.set(key, "value", ex=30)
        assert client.get(key) == b"value"
    finally:
        client.delete(key)
        client.close()
