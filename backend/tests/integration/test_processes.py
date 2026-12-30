"""The real worker and cleanup commands, as separate processes."""

import json
import os
import signal
import subprocess
import sys
import time
from datetime import timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import select, update

from app.core.config import BACKEND_DIR, Settings
from app.db.models import Job, StoredFile, utcnow
from app.services import cleanup, jobs
from app.worker.queue import JobQueue, create_broker
from tests.integration.test_pipeline import pipeline  # noqa: F401  (a fixture)
from tests.support import read_pages

pytestmark = pytest.mark.integration


def as_environment(settings: Settings) -> dict[str, str]:
    """Every setting, so that nothing is taken from a developer's .env file."""
    values = {}
    for name in Settings.model_fields:
        value = getattr(settings, name)
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if isinstance(value, list):
            value = ",".join(value)
        if value is not None:
            values[name.upper()] = str(value)
    return values


@pytest.fixture
def start(pipeline, tmp_path):  # noqa: F811
    """Start a command configured like the pipeline. Processes use the standard queue name."""
    pipeline.queue.close()
    pipeline.queue = JobQueue(create_broker(pipeline.settings))
    pipeline.app.state.queue = pipeline.queue
    processes = []

    def run(*command: str) -> subprocess.Popen:
        log = (tmp_path / f"{len(processes)}.log").open("w+", encoding="utf-8")
        windows = sys.platform == "win32"
        process = subprocess.Popen(  # noqa: S603
            [sys.executable, "-m", *command],
            cwd=BACKEND_DIR,
            env=os.environ | as_environment(pipeline.settings),
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if windows else 0,
        )
        process.log = log
        processes.append(process)
        return process

    yield run
    for process in processes:
        if process.poll() is None:
            process.kill()
            process.wait()
        process.log.close()


def stop(process: subprocess.Popen) -> str:
    """Ask a process to stop, check that it exits cleanly, and return its output."""
    process.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGTERM)
    code = process.wait(timeout=60)
    process.log.seek(0)
    output = process.log.read()
    assert code == 0, output
    return output


def test_worker_process_completes_a_job_and_stops_cleanly(pipeline, start):  # noqa: F811
    worker = start("app.worker")
    job_id, headers = pipeline.submit()
    assert pipeline.wait(job_id, headers, seconds=60)["status"] == "completed"
    assert read_pages(pipeline.download(job_id, headers).content) == [(100, 90)]

    output = stop(worker)
    messages = [json.loads(line)["message"] for line in output.splitlines()]
    assert "Job completed" in messages and messages[-1] == "Worker stopped"
    assert headers["X-Access-Token"] not in output


def test_jobs_survive_a_killed_worker(pipeline, start, monkeypatch):  # noqa: F811
    pipeline.settings.job_timeout_seconds = 5
    # Recover at once instead of waiting minutes.
    monkeypatch.setattr(cleanup, "STORAGE_ALLOWANCE_SECONDS", 0)
    monkeypatch.setattr(cleanup, "REQUEUE_AFTER_SECONDS", 0)
    monkeypatch.setattr(jobs, "RETRY_DELAYS_SECONDS", (0,))

    def statuses() -> list[str]:
        with pipeline.database.transaction() as session:
            return list(session.scalars(select(Job.status)))

    def wait_until(done, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while not done(statuses()):
            assert time.monotonic() < deadline, statuses()
            time.sleep(0.05)

    worker = start("app.worker")
    for _ in range(12):
        pipeline.submit()
    wait_until(lambda found: "completed" in found, 60)
    worker.kill()
    worker.wait()
    assert set(statuses()) != {"completed"}, "the worker was killed too late to test recovery"

    # Jobs it had started pass their time limit before cleanup takes them back. The margin covers
    # corrections of the system clock, which moves back by up to 2 seconds under WSL.
    time.sleep(pipeline.settings.job_timeout_seconds + 5)
    pipeline.cleaner.run()
    start("app.worker")
    wait_until(lambda found: set(found) == {"completed"}, 60)


def test_cleanup_process_deletes_expired_files(pipeline, start):  # noqa: F811
    pipeline.upload()
    with pipeline.database.transaction() as session:
        session.execute(update(StoredFile).values(expires_at=utcnow() - timedelta(minutes=1)))
    health = "/api/v1/health/cleanup"
    token = {"X-Health-Token": pipeline.settings.health_token.get_secret_value()}
    pipeline.app.state.redis.delete("toolnest:cleanup:succeeded")
    assert pipeline.client.get(health, headers=token).status_code == 503
    process = start("app.cleanup")
    assert process.wait(timeout=60) == 0
    assert pipeline.client.get(health, headers=token).status_code == 200
    with pipeline.database.transaction() as session:
        assert session.scalar(select(StoredFile.deletion_status)) == "deleted"
    assert list(pipeline.settings.local_storage_dir.iterdir()) == []
