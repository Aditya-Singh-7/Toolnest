import asyncio
import json

import fakeredis
import httpx2
import pytest
import redis.exceptions
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.middleware import rate_limit
from app.middleware.rate_limit import HOUR, RateLimitMiddleware, seconds_until_room, visitor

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
        assert {limited.status(job_id, headers)["status"] for _ in range(2)} == {"queued"}
        assert len(calls) == 1, "Redis is left alone for a while after a failure"
    assert "secret-host" not in str(read_logs())
    monkeypatch.setattr(rate_limit, "REDIS_PAUSE_SECONDS", 0)
    limited.app.middleware_stack = None
    assert limited.upload().status_code == 201


class Uploads:
    """API processes that share one Redis, with an application that finishes only when told to."""

    def __init__(self, settings, processes=1, status=201):
        self.redis = store = fakeredis.FakeRedis(server=fakeredis.FakeServer())
        self.release, self.arrivals, self.status = asyncio.Event(), asyncio.Queue(), status

        class App:
            class state:
                redis = store

        self.app = App
        self.processes = [
            RateLimitMiddleware(
                self.slow, settings, upload_path=UPLOAD, jobs_path=JOBS, exempt="/health"
            )
            for _ in range(processes)
        ]

    async def slow(self, scope, receive, send):
        self.arrivals.put_nowait(1)
        await self.release.wait()
        await receive()
        await send({"type": "http.response.start", "status": self.status, "headers": []})

    def start(self, address, size: int | None = 1000, process=0, received=None):
        """Begin an upload. The task ends with its status and error code."""

        async def run():
            answer = {}

            async def receive():
                return {"type": "http.request", "body": b"x" * (received or size or 0)}

            async def send(message):
                if message["type"] == "http.response.start":
                    answer["status"] = message["status"]
                elif message.get("body"):
                    answer["error"] = json.loads(message["body"])["error"]["code"]

            headers = [] if size is None else [(b"content-length", str(size).encode())]
            scope = {"type": "http", "path": UPLOAD, "client": (address, 1), "app": self.app}
            await self.processes[process](scope | {"headers": headers}, receive, send)
            return answer.get("status"), answer.get("error")

        return asyncio.create_task(run())

    async def accept(self, *args, **kwargs):
        task = self.start(*args, **kwargs)
        await self.arrivals.get()
        return task

    async def settle(self, tasks):
        """Until each upload is either refused or has reached the application."""
        for _ in range(1000):
            if sum(task.done() for task in tasks) + self.arrivals.qsize() == len(tasks):
                return
            await asyncio.sleep(0.01)
        raise AssertionError("some uploads got no answer")

    def in_progress(self) -> int:
        return self.redis.zcard("toolnest:uploading:all")

    def counted_bytes(self) -> int:
        return sum(int(self.redis.get(key)) for key in self.redis.keys("*upload-bytes*"))


def run_async(test):
    asyncio.run(asyncio.wait_for(test(), 20))


def test_simultaneous_uploads_per_visitor(make_settings):
    """One visitor cannot hold every upload slot, whichever process they reach."""
    settings = make_settings(max_concurrent_uploads_per_visitor=2)

    async def test():
        uploads = Uploads(settings, processes=2)
        tasks = [await uploads.accept("a", process=0), await uploads.accept("a", process=1)]
        for process in (0, 1):
            assert await uploads.start("a", process=process) == (429, "uploads_in_progress")
        other = await uploads.accept("b", process=1)
        # A cancelled upload gives its place back like a finished one.
        tasks[0].cancel()
        await asyncio.gather(tasks[0], return_exceptions=True)
        again = await uploads.accept("a", process=1)
        uploads.release.set()
        assert await asyncio.gather(tasks[1], other, again) == [(201, None)] * 3
        assert uploads.in_progress() == 0

    run_async(test)


def test_simultaneous_uploads_in_total(make_settings):
    settings = make_settings(max_concurrent_uploads=3)

    async def test():
        uploads = Uploads(settings, processes=2)
        tasks = [await uploads.accept(f"visitor-{n}", process=n % 2) for n in range(3)]
        assert await uploads.start("late", process=1) == (503, "too_many_uploads")
        uploads.release.set()
        await asyncio.gather(*tasks)
        assert await uploads.start("late", process=1) == (201, None)

    run_async(test)


def test_many_uploads_at_the_same_moment(make_settings):
    settings = make_settings(max_concurrent_uploads_per_visitor=3)

    async def test():
        uploads = Uploads(settings, processes=3)
        tasks = [uploads.start("a", process=n % 3) for n in range(9)]
        await uploads.settle(tasks)
        assert uploads.arrivals.qsize() <= 3
        uploads.release.set()
        answers = await asyncio.gather(*tasks)
        assert set(answers) == {(201, None), (429, "uploads_in_progress")}

    run_async(test)


def test_place_of_a_crashed_process_becomes_free(make_settings, clock):
    settings = make_settings(max_concurrent_uploads_per_visitor=1, upload_timeout_seconds=60)

    async def test():
        uploads = Uploads(settings, processes=2)
        lost = await uploads.accept("a", process=0)
        clock.now += 60
        assert await uploads.start("a", process=1) == (429, "uploads_in_progress")
        clock.now += rate_limit.PLACE_MARGIN_SECONDS + 1
        again = await uploads.accept("a", process=1)
        lost.cancel()
        uploads.release.set()
        assert await again == (201, None)

    run_async(test)


MB = 1024**2
BYTES = {
    "max_upload_bytes": MB,
    "upload_bytes_per_hour": 3 * MB,
    "rate_limit_uploads_per_minute": 99,
}


def test_bytes_per_hour(make_settings, clock):
    settings = make_settings(**BYTES)

    async def test():
        uploads = Uploads(settings, processes=2)
        uploads.release.set()
        assert [await uploads.start("a", MB, n % 2) for n in range(3)] == [(201, None)] * 3
        for process in (0, 1):
            assert await uploads.start("a", 1, process) == (429, "upload_allowance_used")
        assert uploads.counted_bytes() == 3 * MB, "refused uploads take nothing"
        assert await uploads.start("b", MB) == (201, None)
        # The next clock hour is no fresh start: the allowance comes back bit by bit.
        clock.now += HOUR
        assert await uploads.start("a", MB) == (429, "upload_allowance_used")
        clock.now += HOUR // 3
        assert await uploads.start("a", MB) == (201, None)
        assert await uploads.start("a", MB) == (429, "upload_allowance_used")

    run_async(test)


def test_only_stored_bytes_count(make_settings):
    settings = make_settings(**BYTES)

    async def test():
        failing = Uploads(settings, status=422)
        failing.release.set()
        assert [(await failing.start("a", MB))[0] for _ in range(5)] == [422] * 5
        assert failing.counted_bytes() == failing.in_progress() == 0
        # Without a length, the largest size is reserved, and what arrived is counted.
        chunked = Uploads(settings)
        chunked.release.set()
        assert await chunked.start("a", None, received=500) == (201, None)
        assert chunked.counted_bytes() == 500

    run_async(test)


def test_simultaneous_uploads_cannot_pass_the_allowance(make_settings):
    settings = make_settings(**BYTES, max_concurrent_uploads_per_visitor=99)

    async def test():
        uploads = Uploads(settings, processes=3)
        tasks = [uploads.start("a", MB, n % 3) for n in range(9)]
        await uploads.settle(tasks)
        uploads.release.set()
        accepted = (await asyncio.gather(*tasks)).count((201, None))
        assert 1 <= accepted <= 3 and uploads.counted_bytes() == accepted * MB

    run_async(test)


def test_an_allowance_answer_says_how_long_to_wait(make_pipeline, clock):
    limits = {"max_upload_bytes": 1024, "upload_bytes_per_hour": 70_000}
    with make_pipeline(**limits, rate_limit_uploads_per_hour=999) as pipeline:
        pipeline.app.state.redis.incrby(
            f"toolnest:rate:upload-bytes:3600:{clock.now // HOUR}:{_hashed(pipeline)}", 69_900
        )
        response = pipeline.upload()
    error = response.json()["error"]
    assert (response.status_code, error["code"]) == (429, "upload_allowance_used")
    assert 0 < int(response.headers["Retry-After"]) <= 2 * HOUR
    assert "minutes" in error["message"]


def _hashed(pipeline) -> str:
    pipeline.upload()
    return pipeline.app.state.redis.keys("*upload-bytes*")[0].decode().rsplit(":", 1)[1]


@pytest.mark.parametrize("before", [0, 1, 40, 100])
@pytest.mark.parametrize("current", [0, 1, 40, 100])
@pytest.mark.parametrize("passed", [0, 1, 1800, 3599])
def test_waiting_as_told_is_enough(before, current, passed):
    """Nobody is sent away twice, and nobody waits a minute more than needed."""

    def fits(wait):
        moment = passed + wait
        hours, moment = divmod(moment, HOUR)
        old, new = [(before, current), (current, 0), (0, 0)][hours]
        return seconds_until_room(old, new, 30, 100, moment) == 0

    wait = seconds_until_room(before, current, 30, 100, passed)
    assert fits(wait)
    assert wait == 0 or not fits(max(0, wait - 60))


def test_without_redis_other_requests_are_still_limited(limited, monkeypatch, clock):
    def down(*_, **__):
        raise redis.exceptions.ConnectionError

    monkeypatch.setattr(limited.app.state.redis, "pipeline", down)
    assert [ask(limited.app, "203.0.113.1") for _ in range(3)] == [401, 401, 429]
    assert ask(limited.app, "203.0.113.2") == 401
    clock.now += 60
    assert ask(limited.app, "203.0.113.1") == 401


def test_the_pilot_stays_within_the_default_limits(make_settings):
    """It asks once a second for 10 seconds, then every 3 seconds, for each open page."""
    settings = make_settings()
    default = type(settings).model_fields["rate_limit_requests_per_minute"].default
    assert default >= 5 * (10 + 50 / 3)
