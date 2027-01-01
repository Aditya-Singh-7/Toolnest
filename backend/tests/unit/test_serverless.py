"""The version without Redis and without servers: direct transfers, Cloud Tasks, private worker."""

import base64
import json
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from uuid import UUID, uuid4

import jwt
import pytest
import urllib3
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app.core.config import ConfigurationError
from app.core.logging import configure_logging
from app.db.models import Counter, Job, StoredFile, UploadPlace, utcnow
from app.services import limits
from app.services.cleanup import STORAGE_ALLOWANCE_SECONDS
from app.services.limits import DatabaseStore, Limits, Refusal
from app.worker import http as worker_http
from app.worker import sandbox
from app.worker.auth import REMOVED, CallerCheck
from app.worker.cloud_tasks import CloudTasksQueue
from app.worker.http import create_app as create_worker_app
from tests.support import make_pdf, read_pages
from tests.unit.test_config import R2

WORKER = "https://worker.example"
TASKS = "tasks@project.iam.gserviceaccount.com"
SCHEDULER = "scheduler@project.iam.gserviceaccount.com"
SERVERLESS = R2 | {
    "redis_url": None,
    "queue_provider": "cloud_tasks",
    "tasks_queue": "projects/p/locations/asia-south1/queues/jobs",
    "worker_url": WORKER,
    "tasks_service_account": TASKS,
    "scheduler_service_account": SCHEDULER,
    "transfer_mode": "presigned",
    "trusted_proxy_hops": 1,
    "worker_threads": 1,
}
HTTP = urllib3.PoolManager()


class Sent:
    """Stands in for Cloud Tasks: remembers what was sent."""

    def __init__(self) -> None:
        self.jobs: list[tuple[UUID, int]] = []
        self.works = True

    def enqueue(self, job_id: UUID, delay_seconds: int = 0) -> bool:
        if self.works:
            self.jobs.append((job_id, delay_seconds))
        return self.works

    def close(self) -> None:
        pass


@pytest.fixture
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def token(key, monkeypatch):
    """Makes tokens as Google does, and lets the worker know their key."""
    monkeypatch.setattr(
        jwt.PyJWKClient,
        "get_signing_key_from_jwt",
        lambda *_: SimpleNamespace(key=key.public_key()),
    )

    def make(signer=key, **changes) -> str:
        now = int(time.time())
        claims = {
            "iss": "https://accounts.google.com",
            "aud": WORKER,
            "email": TASKS,
            "email_verified": True,
            "iat": now,
            "exp": now + 600,
        }
        return jwt.encode(claims | changes, signer, algorithm="RS256")

    return make


class Cloud:
    """The public API, the private worker, and what is between them."""

    def __init__(self, pipeline, worker, sent, token) -> None:
        self.api, self.worker, self.sent, self.token = pipeline, worker, sent, token
        self.client = pipeline.client

    def start(self, content: bytes, address="203.0.113.1", **changes):
        body = {"filename": "My file.pdf", "size_bytes": len(content)} | changes
        return self.client.post(
            "/api/v1/files/uploads", json=body, headers={"X-Forwarded-For": address}
        )

    def send(self, upload: dict, content: bytes, **changes) -> int:
        """What the browser does. Returns the status."""
        headers = upload["upload_headers"] | changes
        return HTTP.request("PUT", upload["upload_url"], body=content, headers=headers).status

    def create(self, upload: dict, angle=90):
        return self.api.create(
            upload["file_id"], {"X-Access-Token": upload["access_token"]}, angle=angle
        )

    def submit(self, content: bytes | None = None) -> tuple[str, dict]:
        content = make_pdf() if content is None else content
        upload = self.start(content).json()["data"]
        assert self.send(upload, content) == 200
        response = self.create(upload)
        assert response.status_code == 202, response.text
        return response.json()["data"]["job_id"], {"X-Access-Token": upload["access_token"]}

    def deliver(self, job_id: str, **claims):
        """What Cloud Tasks does."""
        return self.worker.post(
            "/internal/jobs/run",
            json={"job_id": str(job_id)},
            headers={"Authorization": f"Bearer {self.token(**claims)}"},
        )

    def change(self, model, id: str, **values) -> None:
        with self.api.database.transaction() as session:
            session.execute(update(model).where(model.id == UUID(id)).values(**values))

    def count(self, model) -> int:
        with self.api.database.transaction() as session:
            return session.scalar(select(func.count()).select_from(model))


@pytest.fixture
def make_cloud(make_pipeline, make_r2, token, monkeypatch):
    @contextmanager
    def factory(**overrides):
        with make_pipeline(**SERVERLESS | overrides) as pipeline:
            sent = Sent()
            pipeline.queue = pipeline.app.state.queue = sent
            assert pipeline.app.state.redis is None
            pipeline.storage = pipeline.app.state.storage = make_r2()
            for name, value in (
                ("Database", pipeline.database),
                ("create_queue", sent),
                ("create_storage", pipeline.storage),
            ):
                monkeypatch.setattr(f"app.worker.http.{name}", lambda _, value=value: value)
            worker = TestClient(create_worker_app(pipeline.settings))
            yield Cloud(pipeline, worker, sent, token)

    return factory


@pytest.fixture
def cloud(make_cloud):
    with make_cloud() as value:
        yield value


# --- From the upload to the download


def test_the_whole_way(cloud, server):
    content = make_pdf((0, 90))
    job_id, headers = cloud.submit(content)
    assert cloud.sent.jobs == [(UUID(job_id), 0)]
    assert cloud.api.status(job_id, headers)["status"] == "queued"
    assert cloud.deliver(job_id).status_code == 204
    assert cloud.api.status(job_id, headers)["status"] == "completed"
    answer = cloud.client.get(f"/api/v1/jobs/{job_id}/download-link", headers=headers)
    link = answer.json()["data"]["url"]
    assert read_pages(HTTP.request("GET", link).data) == [(100, 90), (101, 180)]
    assert "My%2520file_rotated.pdf" in link or "My%20file" in link
    # No content went through the API.
    assert cloud.api.download(job_id, headers).status_code == 404
    assert cloud.api.upload().status_code == 404
    assert cloud.count(UploadPlace) == 0


def test_a_link_writes_one_file_of_the_announced_size_once(cloud):
    content = make_pdf()
    upload = cloud.start(content).json()["data"]
    signed = upload["upload_url"].split("X-Amz-SignedHeaders=")[1].split("&")[0]
    assert {"content-length", "content-type", "if-none-match"} <= set(signed.split("%3B"))
    assert "X-Amz-Expires=300" in upload["upload_url"]
    assert cloud.send(upload, content) == 200
    assert cloud.send(upload, content) == 412, "nobody can replace a file that was checked"


def test_a_job_needs_the_uploaded_file(cloud, server):
    content = make_pdf()
    upload = cloud.start(content).json()["data"]
    answer = cloud.create(upload)
    assert (answer.status_code, answer.json()["error"]["code"]) == (409, "upload_incomplete")
    assert cloud.create(upload | {"access_token": "wrong"}).status_code == 404
    assert cloud.send(upload, content) == 200
    assert cloud.create(upload).status_code == 202
    assert cloud.create(upload).status_code == 200


@pytest.mark.parametrize(
    ("content", "code"),
    [(b"%PDF-" + b"x" * 3000, "damaged_file"), (b"%PDF-startxref", "damaged_file")],
)
def test_a_file_that_is_not_what_was_announced(cloud, server, content, code):
    upload = cloud.start(make_pdf()).json()["data"]
    assert cloud.send(upload, content) == 200, "the stand-in does not compare the length"
    answer = cloud.create(upload)
    assert (answer.status_code, answer.json()["error"]["code"]) == (422, code)
    assert cloud.create(upload).status_code == 422, "asking again changes nothing"
    assert cloud.count(UploadPlace) == 0, "the visitor may send another file"
    assert cloud.sent.jobs == []


def test_the_worker_checks_the_beginning_of_the_file(cloud):
    content = b"<html>" + b" " * 3000 + b"startxref"
    job_id, headers = cloud.submit(content)
    assert cloud.deliver(job_id).status_code == 204
    job = cloud.api.status(job_id, headers)
    assert (job["status"], job["error"]["code"]) == ("failed", "invalid_file")


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"size_bytes": 0}, 422),
        ({"size_bytes": 26_214_401}, 413),
        ({"size_bytes": -1}, 422),
        ({"filename": "page.html"}, 415),
        ({"content_type": "text/html"}, 415),
        ({"other": 1}, 422),
    ],
)
def test_refused_before_anything_is_sent(cloud, changes, status):
    assert cloud.start(make_pdf(), **changes).status_code == status
    assert (cloud.count(StoredFile), cloud.count(UploadPlace)) == (0, 0)


def test_the_other_mode_has_no_links(pipeline):
    body = {"filename": "a.pdf", "size_bytes": 1000}
    assert pipeline.client.post("/api/v1/files/uploads", json=body).status_code == 404
    job_id, headers = pipeline.submit()
    link = pipeline.client.get(f"/api/v1/jobs/{job_id}/download-link", headers=headers)
    assert link.status_code == 404


def test_download_link_ends_with_the_job(cloud):
    job_id, headers = cloud.submit()
    path = f"/api/v1/jobs/{job_id}/download-link"
    assert cloud.client.get(path, headers=headers).status_code == 409
    cloud.deliver(job_id)
    cloud.change(Job, job_id, expires_at=utcnow() + timedelta(seconds=40))
    url = cloud.client.get(path, headers=headers).json()["data"]["url"]
    assert 30 <= int(url.split("X-Amz-Expires=")[1].split("&")[0]) <= 40
    assert cloud.client.get(path, headers={"X-Access-Token": "wrong"}).status_code == 404


# --- Expiry


def test_a_file_is_not_deleted_while_its_link_can_write_it(cloud, server):
    job_id, headers = cloud.submit()
    cloud.deliver(job_id)
    assert cloud.client.delete(f"/api/v1/jobs/{job_id}", headers=headers).status_code == 204
    assert cloud.api.cleaner.run().files_deleted == 1, "the result has no such link"
    with cloud.api.database.transaction() as session:
        upload = session.scalar(select(StoredFile.id).where(StoredFile.kind == "input"))
    past = utcnow() - timedelta(seconds=181)
    cloud.change(StoredFile, str(upload), upload_link_expires_at=past)
    assert cloud.api.cleaner.run().files_deleted == 1
    assert server.objects == {}


def test_an_upload_that_never_arrives_is_forgotten(cloud):
    upload = cloud.start(make_pdf()).json()["data"]
    past = utcnow() - timedelta(seconds=1)
    cloud.change(
        StoredFile,
        upload["file_id"],
        expires_at=past,
        upload_link_expires_at=past - timedelta(seconds=180),
    )
    result = cloud.api.cleaner.run()
    assert (result.files_deleted, result.succeeded) == (1, True)


# --- Limits without Redis


def test_limits_per_visitor_hold_without_redis(make_cloud):
    with make_cloud(max_concurrent_uploads_per_visitor=2) as cloud:
        content = make_pdf()
        first = cloud.start(content).json()["data"]
        assert cloud.start(content).status_code == 201
        refused = cloud.start(content)
        assert (refused.status_code, refused.json()["error"]["code"]) == (
            429,
            "uploads_in_progress",
        )
        assert refused.headers["Retry-After"] == "10"
        assert cloud.start(content, address="203.0.113.2").status_code == 201
        # An address that the visitor wrote into the header themselves changes nothing.
        assert cloud.start(content, address="198.51.100.9, 203.0.113.1").status_code == 429
        assert cloud.send(first, content) == 200
        answer = cloud.client.post(
            "/api/v1/jobs",
            json={"file_id": first["file_id"], "tool": "rotate-pdf", "parameters": {"angle": 90}},
            headers={
                "X-Access-Token": first["access_token"],
                "X-Forwarded-For": "203.0.113.1",
            },
        )
        assert answer.status_code == 202
        assert cloud.start(content).status_code == 201, "the place is free again"
        with cloud.api.database.transaction() as session:
            stored = str(session.execute(select(Counter.key)).all())
            stored += str(session.execute(select(UploadPlace.visitor)).all())
        assert "203.0.113" not in stored


def test_bytes_per_hour_without_redis(make_cloud):
    allowance = {"max_upload_bytes": 1024**2, "upload_bytes_per_hour": 3 * 1024**2}
    with make_cloud(**allowance) as cloud:
        content = bytes(1024**2)
        assert [cloud.start(content).status_code for _ in range(4)] == [201, 201, 201, 429]
        answer = cloud.start(content).json()["error"]
        assert answer["code"] == "upload_allowance_used"
        assert cloud.start(content, address="203.0.113.2").status_code == 201


def test_rates_without_redis(make_cloud, monkeypatch):
    monkeypatch.setattr(limits.time, "time", lambda: 1_800_000_010.0)
    with make_cloud(rate_limit_requests_per_minute=2) as cloud:
        path = f"/api/v1/jobs/{uuid4()}"
        answers = [cloud.client.get(path).status_code for _ in range(3)]
        assert answers == [401, 401, 429]


def test_without_a_database_there_are_no_uploads(cloud, monkeypatch):
    from sqlalchemy.exc import OperationalError

    def down(*_, **__):
        raise OperationalError("SELECT", {}, Exception("secret-host"))

    monkeypatch.setattr(DatabaseStore, "begin", down)
    answer = cloud.start(make_pdf())
    assert answer.status_code == 503
    assert "secret-host" not in answer.text


def test_places_and_counters_expire(cloud, monkeypatch):
    store = DatabaseStore(cloud.api.database)
    rules = Limits(cloud.api.settings)
    assert not isinstance(rules.begin_upload(store, "a", 1000), Refusal)
    past = utcnow() - timedelta(seconds=1)
    with cloud.api.database.transaction() as session:
        session.execute(update(UploadPlace).values(expires_at=past))
        session.execute(update(Counter).values(expires_at=past))
    cloud.api.cleaner.run()
    assert (cloud.count(UploadPlace), cloud.count(Counter)) == (0, 0)


# --- The worker service


def test_only_cloud_tasks_may_run_a_job(cloud, token):
    job_id, headers = cloud.submit()
    body = {"job_id": job_id}
    stranger = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    expired = {"iat": int(time.time()) - 900, "exp": int(time.time()) - 300}
    unsigned = jwt.encode({"email": TASKS, "aud": WORKER}, None, algorithm="none")
    bad = {
        "nobody": "",
        "not a token": "Bearer x",
        "another scheme": f"Basic {token()}",
        "another signer": f"Bearer {token(stranger)}",
        "another service": f"Bearer {token(aud='https://api.example')}",
        "another account": f"Bearer {token(email=SCHEDULER)}",
        "another issuer": f"Bearer {token(iss='https://evil.example')}",
        "unverified address": f"Bearer {token(email_verified=False)}",
        "expired": f"Bearer {token(**expired)}",
        "unsigned": f"Bearer {unsigned}",
        "signature removed elsewhere": f"Bearer {token().rpartition('.')[0]}.{REMOVED}",
    }
    for reason, header in bad.items():
        answer = cloud.worker.post(
            "/internal/jobs/run", json=body, headers={"Authorization": header}
        )
        assert answer.status_code == 401, reason
    assert (
        cloud.worker.post(
            "/internal/cleanup", headers={"Authorization": f"Bearer {token()}"}
        ).status_code
        == 401
    ), "Cloud Tasks may not clean up"
    assert cloud.api.status(job_id, headers)["status"] == "queued"


def test_behind_cloud_run_the_claims_still_count(token):
    check = CallerCheck(WORKER, behind_cloud_run=True)

    def ask(**changes):
        removed = f"{token(**changes).rpartition('.')[0]}.{REMOVED}"
        check(SimpleNamespace(headers={"authorization": f"Bearer {removed}"}), TASKS)

    ask()
    for changes in ({"aud": "other"}, {"email": SCHEDULER}, {"exp": 1}, {"iss": "other"}):
        with pytest.raises(Exception, match="Not allowed"):
            ask(**changes)


def test_the_worker_has_no_other_endpoints(cloud):
    for path in ("/docs", "/openapi.json", "/api/v1/jobs", "/internal/other"):
        assert cloud.worker.get(path).status_code == 404
    assert cloud.worker.get("/health").json() == {"status": "ok"}
    assert cloud.worker.get("/internal/jobs/run").status_code == 405


def test_a_second_delivery_changes_nothing(cloud, server):
    job_id, headers = cloud.submit()
    assert [cloud.deliver(job_id).status_code for _ in range(3)] == [204] * 3
    assert cloud.api.status(job_id, headers)["status"] == "completed"
    assert cloud.count(StoredFile) == 2 and len(server.objects) == 2
    assert cloud.deliver(uuid4()).status_code == 204, "a deleted job is not asked for again"


def test_a_job_whose_worker_died_is_taken_over(cloud):
    """Cloud Tasks asks again. The job goes on as soon as its first worker must have ended."""
    job_id, headers = cloud.submit()
    cloud.change(Job, job_id, status="processing", started_at=utcnow())
    answer = cloud.deliver(job_id)
    assert (answer.status_code, answer.json()["error"]["code"]) == (503, "job_running")
    limit = cloud.api.settings.job_timeout_seconds + STORAGE_ALLOWANCE_SECONDS
    cloud.change(Job, job_id, started_at=utcnow() - timedelta(seconds=limit + 1))
    assert cloud.deliver(job_id).status_code == 204
    assert cloud.sent.jobs[-1] == (UUID(job_id), 10)
    assert cloud.api.status(job_id, headers)["status"] == "queued"
    assert cloud.deliver(job_id).status_code == 204
    assert cloud.api.status(job_id, headers)["status"] == "completed"


def test_storage_trouble_is_retried_through_the_queue(cloud, server):
    job_id, headers = cloud.submit()
    server.trouble = [(500, "InternalError")] * 3
    assert cloud.deliver(job_id).status_code == 204
    assert cloud.sent.jobs[1:] == [(UUID(job_id), 10)]
    assert cloud.deliver(job_id).status_code == 204
    assert cloud.api.status(job_id, headers)["status"] == "completed"


def test_a_job_that_could_not_be_sent_is_sent_by_cleanup(cloud, token):
    cloud.sent.works = False
    job_id, _ = cloud.submit()
    cloud.sent.works = True
    cloud.change(Job, job_id, queued_at=utcnow() - timedelta(seconds=301))
    header = {"Authorization": f"Bearer {token(email=SCHEDULER)}"}
    answer = cloud.worker.post("/internal/cleanup", headers=header)
    assert (answer.status_code, answer.json()["jobs_requeued"]) == (200, 1)
    assert cloud.sent.jobs == [(UUID(job_id), 0)]
    diagnostics = {"X-Health-Token": cloud.api.settings.health_token.get_secret_value()}
    for name, status in (("cleanup", 200), ("redis", 404)):
        answer = cloud.client.get(f"/api/v1/health/{name}", headers=diagnostics)
        assert answer.status_code == status


def test_one_job_at_a_time(cloud, monkeypatch):
    first, second = cloud.submit()[0], cloud.submit()[0]
    entered, leave = threading.Event(), threading.Event()

    def slow(self, job_id):
        entered.set()
        assert leave.wait(10)

    monkeypatch.setattr("app.worker.runner.JobRunner.run", slow)
    thread = threading.Thread(target=cloud.deliver, args=(first,))
    thread.start()
    assert entered.wait(10)
    answer = cloud.deliver(second)
    leave.set()
    thread.join()
    assert (answer.status_code, answer.json()["error"]["code"]) == (503, "worker_busy")


@pytest.mark.parametrize("error", [None, RuntimeError("unexpected")])
def test_after_a_forced_stop_no_other_job_starts(cloud, monkeypatch, error):
    """What still runs in a stopped sandbox could read the next visitor's file."""
    replaced = []
    monkeypatch.setattr(worker_http, "_replace_instance", lambda: replaced.append(True))
    monkeypatch.setattr(sandbox, "must_replace_process", threading.Event())
    first, second = cloud.submit()[0], cloud.submit()[0]

    def run(self, job_id):
        sandbox.must_replace_process.set()
        if error:
            raise error

    monkeypatch.setattr(worker_http.JobRunner, "run", run)
    cloud.deliver(first)
    assert replaced == [True]
    answer = cloud.deliver(second)
    assert (answer.status_code, answer.json()["error"]["code"]) == (503, "worker_busy")


def test_each_step_is_timed(cloud, read_logs):
    job_id, _ = cloud.submit()
    cloud.deliver(job_id)
    logs = read_logs()
    started = next(entry for entry in logs if entry["message"] == "Job started")
    done = next(entry for entry in logs if entry["message"] == "Job completed")
    assert started["waited_ms"] >= 0
    for step in ("load_ms", "process_ms", "store_ms", "database_ms"):
        assert done[step] >= 0


# --- Cloud Tasks


@pytest.fixture
def google(make_settings):
    """The metadata server and Cloud Tasks over real HTTP, and a queue that uses them."""
    requests, answers = [], {"status": 200}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _answer(self, body, status=200):
            content = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            requests.append(("GET", self.path, dict(self.headers), None))
            self._answer({"access_token": "access-sentinel", "expires_in": 3600})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(("POST", self.path, dict(self.headers), body))
            self._answer({"error": "secret-answer"}, answers["status"])

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        threading.Thread(target=http.serve_forever, kwargs={"poll_interval": 0.02}).start()
        url = f"http://127.0.0.1:{http.server_address[1]}"
        settings = make_settings(**SERVERLESS)
        queue = CloudTasksQueue(settings, api=url, metadata=url)
        yield SimpleNamespace(
            queue=queue, requests=requests, answers=answers, http=http, settings=settings
        )
        queue.close()
        http.shutdown()


def test_a_task_calls_the_worker_as_its_service_account(google):
    job_id = uuid4()
    assert google.queue.enqueue(job_id) and google.queue.enqueue(job_id, 30)
    (_, _, asked, _), (_, path, headers, body), (_, _, _, later) = google.requests
    assert asked["Metadata-Flavor"] == "Google"
    assert path == "/v2/projects/p/locations/asia-south1/queues/jobs/tasks"
    assert headers["Authorization"] == "Bearer access-sentinel"
    request = body["task"]["httpRequest"]
    assert request["url"] == f"{WORKER}/internal/jobs/run"
    assert request["oidcToken"] == {"serviceAccountEmail": TASKS, "audience": WORKER}
    assert json.loads(base64.b64decode(request["body"])) == {"job_id": str(job_id)}
    assert "scheduleTime" not in body["task"] and "scheduleTime" in later["task"]


def test_a_failing_queue_is_reported_without_secrets(google, log_output):
    configure_logging(google.settings)
    google.answers["status"] = 403
    assert google.queue.enqueue(uuid4()) is False
    google.http.shutdown()
    google.http.server_close()
    assert google.queue.enqueue(uuid4()) is False
    assert "Could not enqueue" in log_output.getvalue()
    for secret in ("access-sentinel", "secret-answer"):
        assert secret not in log_output.getvalue()


# --- Settings and the sandbox


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"tasks_queue": None}, "TASKS_QUEUE"),
        ({"tasks_queue": "jobs"}, "TASKS_QUEUE"),
        ({"worker_url": "http://worker.example"}, "WORKER_URL"),
        ({"worker_url": "https://worker.example/path"}, "WORKER_URL"),
        ({"tasks_service_account": None}, "TASKS_SERVICE_ACCOUNT"),
        ({"queue_provider": "redis"}, "REDIS_URL"),
        ({"storage_provider": "local"}, "TRANSFER_MODE"),
        ({"transfer_link_seconds": 421}, "TRANSFER_LINK_SECONDS"),
        ({"isolation": "cloud_run_sandbox", "worker_threads": 2}, "WORKER_THREADS"),
    ],
)
def test_incomplete_settings_are_refused(make_settings, changes, problem):
    with pytest.raises(ConfigurationError, match=problem):
        make_settings(**SERVERLESS | changes)


def test_the_worker_does_not_start_without_isolation(make_settings, monkeypatch, tmp_path):
    settings = make_settings(**SERVERLESS, isolation="cloud_run_sandbox", work_dir=tmp_path)
    with pytest.raises(ConfigurationError, match="no Cloud Run sandbox"):
        create_worker_app(settings)
    folders = []

    def leaky(command, **_):
        folder = command[command.index("--mount") + 1].split("source=")[1].split(",")[0]
        folders.append(folder)
        from pathlib import Path

        Path(folder, "probe").write_text(report)

    monkeypatch.setattr(subprocess, "run", leaky)
    report = "network,environment"
    with pytest.raises(ConfigurationError, match="allows network,environment"):
        create_worker_app(settings)
    report = "isolated"
    sandbox.check_cloud_run_sandbox(settings)


def test_sandbox_command_passes_on_no_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "secret-database")
    command = sandbox._sandbox_command(tmp_path, "-m", "app.tools")
    assert "secret-database" not in str(command)
    assert "--allow-egress" not in command and "--write" not in command
    assert command[:2] == ["/usr/local/gcp/bin/sandbox", "do"]
    assert command[command.index("--") + 2 :] == ["-m", "app.tools"]
    # Cloud Run cannot mount at a path that does not exist in the image.
    assert f"type=bind,source={tmp_path},destination={tmp_path}" in command
