"""The sandbox's Linux resource limits, with real worker processes, PostgreSQL and Redis.

Each process under test is held to 512 MiB, and none tries to use much more than 1 GiB, so a limit
that does not work fails the test without endangering the machine.
"""

import io
import json
import signal
import subprocess
import sys
from datetime import timedelta

import pikepdf
import pytest
from sqlalchemy import func, select, update

from app.db.models import Job, StoredFile, utcnow
from tests.integration.test_pipeline import pipeline  # noqa: F401  (a fixture)
from tests.integration.test_processes import start, stop  # noqa: F401  (a fixture)
from tests.support import make_inflating_pdf

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(sys.platform == "win32", reason="Windows has no resource limits"),
]
MEMORY_MB = 512


def test_file_that_needs_too_much_memory_fails_safely(pipeline, start):  # noqa: F811
    pipeline.settings.job_memory_limit_mb = MEMORY_MB
    workers = [start("app.worker"), start("app.worker")]
    bomb = make_inflating_pdf(700)
    assert len(bomb) < 10 * 2**20
    bomb_id, bomb_headers = pipeline.submit(bomb)
    # The same kind of file, but small: it shows that only the memory limit is to blame.
    normal = [pipeline.submit(make_inflating_pdf(1)) for _ in range(4)]

    failed = pipeline.wait(bomb_id, bomb_headers, seconds=60)
    assert (failed["status"], failed["error"]["code"]) == ("failed", "processing_failed")
    assert pipeline.download(bomb_id, bomb_headers).status_code == 409
    for job_id, headers in normal:
        assert pipeline.wait(job_id, headers, seconds=60)["status"] == "completed"
        with pikepdf.open(io.BytesIO(pipeline.download(job_id, headers).content)) as result:
            assert result.pages[0].obj.Marker.Kept

    # The API and both workers are still there, and new work is done.
    assert pipeline.client.get("/api/v1/health").status_code == 200
    assert [worker.poll() for worker in workers] == [None, None]
    assert pipeline.wait(*pipeline.submit(), seconds=60)["status"] == "completed"
    for worker in workers:
        stop(worker)

    # Nothing is left behind, on disk or in the database.
    assert list(pipeline.settings.work_dir.iterdir()) == []
    with pipeline.database.transaction() as session:
        assert session.scalar(select(Job.retry_count).where(Job.status == "failed")) == 0
        files = session.scalar(select(func.count()).select_from(StoredFile))
        assert files == 6 + 5, "six uploads, and results for all but the bomb"
        session.execute(update(StoredFile).values(expires_at=utcnow() - timedelta(minutes=1)))
    assert pipeline.cleaner.run().files_deleted == files
    assert list(pipeline.settings.local_storage_dir.iterdir()) == []


LIMITED = """
import json, sys
from app.tools.__main__ import _apply_limits
_apply_limits(json.load(sys.stdin))
"""
ALLOCATE = LIMITED + "blocks = [bytearray(2**24) for _ in range(70)]"
SPIN = LIMITED + "while True: pass"


@pytest.mark.parametrize(
    ("code", "cpu_seconds", "exit_codes"),
    [
        # Python reports a refused allocation as MemoryError and exits.
        (ALLOCATE, None, {1}),
        (SPIN, 1, {-getattr(signal, "SIGXCPU", 0), -getattr(signal, "SIGKILL", 0)}),
    ],
    ids=["memory", "cpu"],
)
def test_child_over_its_limit_is_stopped(
    pipeline,  # noqa: F811
    monkeypatch,
    code,
    cpu_seconds,
    exit_codes,
):
    """A stand-in for a tool gone wrong. The limits and the handling of the failure are real."""
    pipeline.settings.job_memory_limit_mb = MEMORY_MB
    real_run, finished = subprocess.run, []

    def run_instead(command, **options):
        if cpu_seconds:
            # Normally above the time limit, which would end the child first.
            request = json.loads(options["input"]) | {"cpu_seconds": cpu_seconds}
            options["input"] = json.dumps(request).encode()
        finished.append(real_run([sys.executable, "-P", "-c", code], **options))

    hostile, headers = pipeline.submit()
    monkeypatch.setattr("app.worker.sandbox.subprocess.run", run_instead)
    pipeline.runner.run(hostile)
    monkeypatch.undo()
    assert finished[0].returncode in exit_codes
    assert pipeline.status(hostile, headers)["error"]["code"] == "processing_failed"
    assert list(pipeline.settings.work_dir.iterdir()) == []

    job_id, headers = pipeline.submit()
    pipeline.runner.run(job_id)
    assert pipeline.status(job_id, headers)["status"] == "completed"
