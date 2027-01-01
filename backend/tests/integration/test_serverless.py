"""The version without Redis, with real processes and PostgreSQL. Google and R2 are stand-ins."""

import os
import signal
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID

import httpx2
import pytest
from sqlalchemy import func, select, update

from app.core.config import BACKEND_DIR
from app.db.models import Counter, Job, StoredFile, UploadPlace, utcnow
from app.db.session import Database
from app.services.limits import DatabaseStore, Limits, Refusal
from tests.conftest import HEALTH_TOKEN
from tests.fake_google import run_fake_google
from tests.fake_s3 import run_fake_s3
from tests.integration.test_pipeline import pipeline  # noqa: F401  (a fixture)
from tests.support import make_pdf, read_pages

pytestmark = pytest.mark.integration
WORKER = "https://worker.example"
TASKS = "tasks@project.iam.gserviceaccount.com"
SCHEDULER = "scheduler@project.iam.gserviceaccount.com"


# --- The limits, which SQLite cannot put to the test: it has only one writer


@pytest.fixture
def instances(pipeline, database_url, make_settings):  # noqa: F811
    """Three API instances, each with its own connections."""

    def clear():
        with pipeline.database.transaction() as session:
            session.query(UploadPlace).delete()
            session.query(Counter).delete()

    clear()
    settings = make_settings(
        database_url=database_url,
        max_concurrent_uploads_per_visitor=3,
        max_concurrent_uploads=8,
        max_upload_bytes=10_000,
        upload_bytes_per_hour=200_000,
    )
    databases = [Database(settings) for _ in range(3)]
    yield SimpleNamespace(stores=[DatabaseStore(d) for d in databases], limits=Limits(settings))
    for database in databases:
        database.close()
    clear()


def at_once(instances, visitors: list[str], size: int = 100) -> list:
    barrier = threading.Barrier(len(visitors))

    def begin(number: int, who: str):
        barrier.wait(10)
        return instances.limits.begin_upload(instances.stores[number % 3], who, size)

    with ThreadPoolExecutor(len(visitors)) as pool:
        return list(pool.map(begin, range(len(visitors)), visitors))


def codes(results: list) -> dict[str, int]:
    found = [r.code if isinstance(r, Refusal) else "accepted" for r in results]
    return {code: found.count(code) for code in found}


def test_simultaneous_uploads_of_one_visitor(instances):
    result = codes(at_once(instances, ["a"] * 12))
    # Each sees at least those before it, so never too many. One that is refused may for a moment
    # keep another one out, so perhaps fewer.
    assert 1 <= result["accepted"] <= 3
    assert result["uploads_in_progress"] == 12 - result["accepted"]


def test_simultaneous_uploads_of_all_visitors(instances):
    result = codes(at_once(instances, [str(n) for n in range(15)]))
    assert 1 <= result["accepted"] <= 8
    assert result["too_many_uploads"] == 15 - result["accepted"]


def test_bytes_are_counted_exactly_by_all_instances(instances, pipeline):  # noqa: F811
    for _ in range(4):
        for upload in at_once(instances, ["a", "a"], 20_000):
            instances.stores[0].end(upload, 20_000)
    with pipeline.database.transaction() as session:
        used = session.scalar(select(Counter.value).where(Counter.key.contains("upload-bytes")))
    assert used == 160_000
    assert codes(at_once(instances, ["a"], 40_000)) == {"accepted": 1}
    assert codes(at_once(instances, ["a"], 40_000)) == {"upload_allowance_used": 1}
    assert codes(at_once(instances, ["b"], 40_000)) == {"accepted": 1}


def test_requests_are_counted_exactly(instances):
    def count(number: int) -> int:
        return instances.stores[number % 3].count({"toolnest:rate:test": 60})[0]

    with ThreadPoolExecutor(12) as pool:
        assert sorted(pool.map(count, range(60))) == list(range(1, 61))


# --- Real processes


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Cloud:
    def __init__(self, database, google, s3, environment) -> None:
        self.database, self.google, self.s3 = database, google, s3
        self._environment = environment
        self._processes: list[subprocess.Popen] = []
        self.ports = {"api": free_port(), "worker": int(google.worker.rpartition(":")[2])}
        self.http = httpx2.Client(timeout=30)

    def start(self, name: str, **variables: str) -> subprocess.Popen:
        process = subprocess.Popen(  # noqa: S603
            [sys.executable, "-m", "tests.serverless_process", name, str(self.ports[name])],
            cwd=BACKEND_DIR,
            env=self._environment | variables,
        )
        self._processes.append(process)
        path = {"api": "/api/v1/health", "worker": "/health"}[name]
        for _ in range(150):
            try:
                if self.http.get(f"{self.url(name)}{path}").status_code == 200:
                    return process
            except httpx2.TransportError:
                assert process.poll() is None, f"{name} did not start"
            time.sleep(0.1)
        raise AssertionError(f"{name} does not answer")

    def url(self, name: str) -> str:
        return f"http://127.0.0.1:{self.ports[name]}"

    def submit(self, tool: str, parameters: dict, content: bytes) -> tuple[str, dict]:
        api = f"{self.url('api')}/api/v1"
        body = {"filename": "doc.pdf", "size_bytes": len(content)}
        upload = self.http.post(f"{api}/files/uploads", json=body).json()["data"]
        sent = self.http.put(
            upload["upload_url"], content=content, headers=upload["upload_headers"]
        )
        assert sent.status_code == 200
        headers = {"X-Access-Token": upload["access_token"]}
        body = {"file_id": upload["file_id"], "tool": tool, "parameters": parameters}
        job = self.http.post(f"{api}/jobs", json=body, headers=headers)
        assert job.status_code == 202, job.text
        return job.json()["data"]["job_id"], headers

    def wait(self, job_id: str, headers: dict, *wanted: str) -> dict:
        for _ in range(300):
            answer = self.http.get(f"{self.url('api')}/api/v1/jobs/{job_id}", headers=headers)
            job = answer.json()["data"]
            if job["status"] in (wanted or ("completed", "failed")):
                return job
            time.sleep(0.1)
        raise AssertionError(job)

    def result(self, job_id: str, headers: dict) -> bytes:
        path = f"{self.url('api')}/api/v1/jobs/{job_id}/download-link"
        link = self.http.get(path, headers=headers).json()["data"]["url"]
        return self.http.get(link).content

    def call_worker(self, path: str, email: str, **options) -> httpx2.Response:
        headers = {"Authorization": f"Bearer {self.google.token(email, WORKER)}"}
        return self.http.post(self.url("worker") + path, headers=headers, **options)

    def close(self) -> None:
        self.http.close()
        for process in self._processes:
            if process.poll() is None:
                process.send_signal(signal.SIGTERM)
        for process in self._processes:
            try:
                process.wait(15)
            except subprocess.TimeoutExpired:
                process.kill()


@pytest.fixture
def cloud(pipeline, database_url, tmp_path):  # noqa: F811
    with (
        run_fake_s3() as s3,
        run_fake_google(f"http://127.0.0.1:{free_port()}") as google,
    ):
        environment = {k: v for k, v in os.environ.items() if not k.startswith("REDIS")}
        environment |= {
            "ENVIRONMENT": "test",
            "DATABASE_URL": database_url,
            "HEALTH_TOKEN": HEALTH_TOKEN,
            "QUEUE_PROVIDER": "cloud_tasks",
            "TASKS_QUEUE": "projects/p/locations/l/queues/q",
            "WORKER_URL": WORKER,
            "TASKS_SERVICE_ACCOUNT": TASKS,
            "SCHEDULER_SERVICE_ACCOUNT": SCHEDULER,
            "TRANSFER_MODE": "presigned",
            "STORAGE_PROVIDER": "r2",
            "R2_ENDPOINT_URL": "https://replaced.r2.cloudflarestorage.com",
            "R2_BUCKET": "bucket",
            "R2_ACCESS_KEY_ID": "test",
            "R2_SECRET_ACCESS_KEY": "test",
            "WORKER_THREADS": "1",
            "WORK_DIR": str(tmp_path / "work"),
            "LOCAL_STORAGE_DIR": str(tmp_path / "storage"),
            "MAX_CONCURRENT_UPLOADS_PER_VISITOR": "20",
            "RATE_LIMIT_UPLOADS_PER_MINUTE": "1000",
            "FAKE_GOOGLE_URL": google.url,
            "FAKE_S3_URL": s3.url,
        }
        value = Cloud(pipeline.database, google, s3, environment)
        try:
            yield value
        finally:
            value.close()
            with pipeline.database.transaction() as session:
                session.query(UploadPlace).delete()
                session.query(Counter).delete()


TOOLS = [
    ("rotate-pdf", {"angle": 90}, [(100, 90), (101, 90), (102, 90)]),
    ("compress-pdf", {}, [(100, 0), (101, 0), (102, 0)]),
    ("extract-pdf-pages", {"pages": "2"}, [(101, 0)]),
    ("delete-pdf-pages", {"pages": "2"}, [(100, 0), (102, 0)]),
]


def test_every_tool_from_upload_to_download(cloud):
    cloud.start("api")
    cloud.start("worker")
    for tool, parameters, pages in TOOLS:
        job_id, headers = cloud.submit(tool, parameters, make_pdf((0, 0, 0)))
        job = cloud.wait(job_id, headers)
        # Compressing may find that nothing can be saved, which is an answer too.
        if tool != "compress-pdf" or job["status"] == "completed":
            assert job["status"] == "completed", (tool, job)
            assert read_pages(cloud.result(job_id, headers)) == pages


def test_duplicate_deliveries_process_a_job_once(cloud):
    cloud.start("api")
    cloud.start("worker")
    cloud.google.copies = 3
    jobs = [cloud.submit("rotate-pdf", {"angle": 90}, make_pdf()) for _ in range(4)]
    for job in jobs:
        assert cloud.wait(*job)["status"] == "completed"
    for _ in range(100):
        if sum(d["status"] == 204 for d in cloud.google.deliveries) == 12:
            break
        time.sleep(0.1)
    with cloud.database.transaction() as session:
        outputs = select(func.count()).where(StoredFile.kind == "output")
        assert session.scalar(outputs) == 4
        assert session.scalar(select(func.max(Job.retry_count))) == 0
    assert len(cloud.s3.objects) == 8, "four uploads and four results"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no SIGKILL")
def test_a_killed_worker_loses_no_job(cloud):
    cloud.start("api")
    worker = cloud.start("worker", STALL="1")
    job_id, headers = cloud.submit("rotate-pdf", {"angle": 90}, make_pdf())
    cloud.wait(job_id, headers, "processing")
    worker.kill()
    worker.wait(10)
    cloud.start("worker")
    time.sleep(2)
    assert cloud.wait(job_id, headers, "processing"), "its first worker might still be there"
    assert any(d["status"] == 503 for d in cloud.google.deliveries)
    with cloud.database.transaction() as session:
        long_ago = utcnow() - timedelta(seconds=241)
        session.execute(update(Job).where(Job.id == UUID(job_id)).values(started_at=long_ago))
    assert cloud.wait(job_id, headers)["status"] == "completed"
    with cloud.database.transaction() as session:
        assert session.get(Job, UUID(job_id)).retry_count == 1


def test_only_the_right_accounts_are_heard(cloud):
    cloud.start("worker")
    body = {"json": {"job_id": "00000000-0000-0000-0000-000000000000"}}
    assert cloud.http.post(f"{cloud.url('worker')}/internal/jobs/run", **body).status_code == 401
    assert cloud.call_worker("/internal/jobs/run", SCHEDULER, **body).status_code == 401
    assert cloud.call_worker("/internal/cleanup", TASKS).status_code == 401
    assert cloud.call_worker("/internal/jobs/run", TASKS, **body).status_code == 204
    assert cloud.call_worker("/internal/cleanup", SCHEDULER).status_code == 200
