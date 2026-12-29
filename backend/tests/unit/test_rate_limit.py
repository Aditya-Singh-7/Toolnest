import asyncio

import fakeredis
import httpx2
import pytest
import redis.exceptions
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.middleware import rate_limit
from app.middleware.rate_limit import RateLimitMiddleware, visitor

UPLOAD, JOBS = "/api/v1/files/upload", "/api/v1/jobs"
STATUS = f"{JOBS}/00000000-0000-0000-0000-000000000000"
ORIGIN = "https://toolnest.example"
LIMITS = {
    "rate_limit_uploads_per_minute": 2,
    "rate_limit_uploads_per_hour": 3,
    "rate_limit_jobs_per_minute": 2,
    "rate_limit_requests_per_minute": 2,
}


@pytest.fixture
def clock(monkeypatch):
    """A clock that moves only when told to, starting 10 seconds into a minute and an hour."""

    class Clock:
        now = 1_800_000_000 - 1_800_000_000 % 3600 + 10

    monkeypatch.setattr(rate_limit.time, "time", lambda: Clock.now)
    return Clock


@pytest.fixture
def limited(make_pipeline, clock):
    with make_pipeline(**LIMITS) as pipeline:
        yield pipeline


def refused(response) -> bool:
    if response.status_code != 429:
        return False
    assert response.json()["error"]["code"] == "rate_limited"
    return True


def test_uploads_are_limited_per_minute_and_hour(limited, clock):
    assert [limited.upload().status_code for _ in range(2)] == [201, 201]
    response = limited.upload()
    assert refused(response) and response.headers["Retry-After"] == "50"
    # The refused request counts too, so the hour is now used up.
    clock.now += 60
    response = limited.upload()
    assert refused(response) and response.headers["Retry-After"] == str(3600 - 70)
    clock.now += 3600
    assert limited.upload().status_code == 201


def test_groups_have_their_own_limits(limited):
    for _ in range(2):
        assert limited.client.post(JOBS).status_code == 401
        assert limited.client.get(STATUS).status_code == 401
    assert refused(limited.client.post(JOBS))
    assert refused(limited.client.get(STATUS))
    assert refused(limited.client.delete(STATUS))
    assert limited.upload().status_code == 201
    # Monitoring must keep working.
    assert {limited.client.get("/api/v1/health").status_code for _ in range(5)} == {200}


def test_refused_upload_is_not_read(limited):
    for _ in range(2):
        limited.upload()

    async def receive():
        raise AssertionError("the body was read")

    sent = []

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": "POST",
        "path": UPLOAD,
        "raw_path": UPLOAD.encode(),
        "query_string": b"",
        "headers": [],
        "client": ("testclient", 1),
        "http_version": "1.1",
        "scheme": "http",
        "server": ("testserver", 80),
        "root_path": "",
    }
    asyncio.run(limited.app(scope, receive, send))
    assert sent[0]["status"] == 429


def test_browsers_can_read_the_refusal(limited):
    for _ in range(3):
        response = limited.client.get(STATUS, headers={"Origin": ORIGIN})
    assert refused(response)
    assert response.headers["Access-Control-Allow-Origin"] == ORIGIN
    assert "Retry-After" in response.headers["Access-Control-Expose-Headers"]


def ask(app, address: str, forwarded: str | None = None) -> int:
    async def run() -> int:
        transport = httpx2.ASGITransport(app, client=(address, 1))
        async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
            headers = {"X-Forwarded-For": forwarded} if forwarded else {}
            return (await client.get(STATUS, headers=headers)).status_code

    return asyncio.run(run())


def test_visitors_are_counted_separately(limited):
    assert [ask(limited.app, "203.0.113.1") for _ in range(3)] == [401, 401, 429]
    assert ask(limited.app, "203.0.113.2") == 401
    # Without a proxy the header is only a claim, and changes nothing.
    assert ask(limited.app, "203.0.113.1", "203.0.113.9") == 429


def test_address_from_the_proxy_cannot_be_forged(limited):
    """The proxy appends the real address, so whatever the visitor sent is to the left of it."""
    app = ProxyHeadersMiddleware(limited.app, trusted_hosts="127.0.0.1")
    codes = [ask(app, "127.0.0.1", f"198.51.100.{i}, 203.0.113.5") for i in range(3)]
    assert codes == [401, 401, 429]
    assert ask(app, "127.0.0.1", "203.0.113.6") == 401


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("203.0.113.1", "203.0.113.1"),
        ("::ffff:203.0.113.1", "203.0.113.1"),
        ("2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"),
        ("not an address", "not an address"),
    ],
)
def test_visitor(address, expected):
    assert visitor(address) == expected


def test_address_is_neither_stored_nor_logged(limited, read_logs):
    store = limited.app.state.redis
    ask(limited.app, "203.0.113.77")
    keys = [key.decode() for key in store.keys("toolnest:rate:*")]
    assert len(keys) == 1
    assert "203.0.113" not in str(keys) + str(read_logs())
    assert 0 < store.ttl(keys[0]) <= 60


def test_without_redis_uploads_stop_but_jobs_stay_reachable(limited, monkeypatch, read_logs):
    file = limited.upload().json()["data"]
    headers = {"X-Access-Token": file["access_token"]}
    calls = []

    def down(*_, **__):
        calls.append(1)
        raise redis.exceptions.ConnectionError("secret-host")

    with monkeypatch.context() as patch:
        patch.setattr(limited.app.state.redis, "pipeline", down)
        response = limited.upload()
        assert (response.status_code, response.json()["error"]["code"]) == (
            503,
            "uploads_unavailable",
        )
        job_id = limited.create(file["file_id"], headers).json()["data"]["job_id"]
        assert {limited.status(job_id, headers)["status"] for _ in range(5)} == {"queued"}
        assert len(calls) == 1, "Redis is left alone for a while after a failure"
    assert "secret-host" not in str(read_logs())
    monkeypatch.setattr(rate_limit, "REDIS_PAUSE_SECONDS", 0)
    limited.app.middleware_stack = None
    assert limited.upload().status_code == 201


def test_simultaneous_uploads_per_visitor(make_settings):
    """One visitor cannot hold every upload slot."""
    settings = make_settings(max_concurrent_uploads_per_visitor=2)
    store = fakeredis.FakeRedis()

    class App:
        class state:
            redis = store

    async def run():
        release, arrivals, answers = asyncio.Event(), asyncio.Queue(), {}

        async def slow(scope, receive, send):
            arrivals.put_nowait(1)
            await release.wait()

        async def send_to(name, message):
            if message["type"] == "http.response.start":
                answers[name] = message["status"]

        middleware = RateLimitMiddleware(
            slow, settings, upload_path=UPLOAD, jobs_path=JOBS, exempt="/health"
        )

        def upload(name, address):
            scope = {"type": "http", "path": UPLOAD, "client": (address, 1), "app": App}
            return asyncio.create_task(
                middleware(scope, None, lambda message: send_to(name, message))
            )

        tasks = [upload("first", "a"), upload("second", "a")]
        await arrivals.get()
        await arrivals.get()
        await upload("third", "a")
        other = upload("other", "b")
        await arrivals.get()
        assert answers == {"third": 429}
        # A cancelled upload gives its place back like a finished one.
        tasks[0].cancel()
        await asyncio.gather(tasks[0], return_exceptions=True)
        again = upload("again", "a")
        await arrivals.get()
        release.set()
        await asyncio.gather(tasks[1], other, again)
        assert not middleware._uploading

    asyncio.run(asyncio.wait_for(run(), 10))
    store.close()


def test_the_pilot_stays_within_the_default_limits(make_settings):
    """It asks once a second for 10 seconds, then every 3 seconds, for each open page."""
    settings = make_settings()
    default = type(settings).model_fields["rate_limit_requests_per_minute"].default
    assert default >= 5 * (10 + 50 / 3)
