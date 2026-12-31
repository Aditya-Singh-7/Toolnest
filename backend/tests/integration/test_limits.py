"""The sandbox's Linux resource limits, with real worker processes, PostgreSQL and Redis.

Each process under test is held to 512 MiB, and none tries to use much more than 1 GiB, so a limit
that does not work fails the test without endangering the machine.
"""

import io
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
from tests.support import (
    add_photo,
    make_inflating_pdf,
    make_large_photo,
    make_pdf,
    make_photo_pdf,
    read_pages,
)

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


LARGE = (8000, 6000)


def test_large_photo_fits_in_the_default_limit(pipeline, start):  # noqa: F811
    assert pipeline.settings.job_memory_limit_mb == 1024
    worker = start("app.worker")
    content = make_photo_pdf(make_large_photo(LARGE), size=LARGE)
    # The level that keeps the most pixels, and so needs the most memory.
    job_id, headers = pipeline.submit(content, "compress-pdf", level="quality")
    job = pipeline.wait(job_id, headers, seconds=60)
    assert (job["status"], job["error"]) == ("completed", None)
    assert job["output_size_bytes"] < job["input_size_bytes"]
    with pikepdf.open(io.BytesIO(pipeline.download(job_id, headers).content)) as result:
        assert result.pages[0].Resources.XObject.Photo.Width == LARGE[0] * 0.9
    stop(worker)


def test_photo_that_needs_too_much_memory_is_left_alone(pipeline, start):  # noqa: F811
    pipeline.settings.job_memory_limit_mb = MEMORY_MB
    worker = start("app.worker")
    large = make_large_photo(LARGE)
    both = add_photo(make_photo_pdf(), large, LARGE)
    job_id, headers = pipeline.submit(both, "compress-pdf", level="quality")
    job = pipeline.wait(job_id, headers, seconds=60)
    assert (job["status"], job["error"]) == ("completed", None)
    with pikepdf.open(io.BytesIO(pipeline.download(job_id, headers).content)) as result:
        images = result.pages[0].Resources.XObject
        assert images.Second.read_raw_bytes() == large
        assert images.Photo.Width < 1600

    # With no other photo there is nothing to gain, and no result that pretends otherwise.
    alone = pipeline.submit(make_photo_pdf(large, size=LARGE), "compress-pdf", level="quality")
    job = pipeline.wait(*alone, seconds=60)
    assert (job["status"], job["error"]["code"]) == ("failed", "not_smaller")
    assert pipeline.download(*alone).status_code == 409

    assert worker.poll() is None
    assert pipeline.wait(*pipeline.submit(), seconds=60)["status"] == "completed"
    stop(worker)
    assert list(pipeline.settings.work_dir.iterdir()) == []


@pytest.mark.parametrize(
    ("tool", "parameters"),
    [
        ("rotate-pdf", {"angle": 90}),
        ("compress-pdf", {}),
        ("extract-pdf-pages", {"pages": "1-190"}),
        ("delete-pdf-pages", {"pages": "1"}),
    ],
)
def test_result_over_the_size_limit_is_named_as_such(pipeline, tool, parameters):  # noqa: F811
    """With the real tools. The system refuses to write more than the limit, before we can look."""
    pipeline.settings.max_output_bytes = 4096
    large = make_photo_pdf() if tool == "compress-pdf" else make_pdf((0,) * 200)
    job_id, headers = pipeline.submit(large, tool, **parameters)
    pipeline.runner.run(job_id)
    job = pipeline.status(job_id, headers)
    assert (job["status"], job["output_size_bytes"]) == ("failed", None)
    assert pipeline.download(job_id, headers).status_code == 409
    assert list(pipeline.settings.work_dir.iterdir()) == []
    with pipeline.database.transaction() as session:
        assert session.scalar(select(Job.retry_count)) == 0
        assert session.scalar(select(func.count()).select_from(StoredFile)) == 1

    # Only the size is to blame: a small result passes under the same limit.
    small_id, small_headers = pipeline.submit(make_pdf((0, 0)))
    pipeline.runner.run(small_id)
    assert pipeline.status(small_id, small_headers)["status"] == "completed"
    assert read_pages(pipeline.download(small_id, small_headers).content) == [(100, 90), (101, 90)]

    # Last, so that everything above is known to hold if only the message is wrong.
    assert job["error"]["code"] == "output_too_large"


LIMITED = """
import json, sys
from app.tools.__main__ import _apply_limits
_apply_limits(json.load(sys.stdin) | {changes})
"""
ALLOCATE = LIMITED.format(changes={}) + "blocks = [bytearray(2**24) for _ in range(70)]"
# Normally above the time limit, which would end the child first.
SPIN = LIMITED.format(changes={"cpu_seconds": 1}) + "while True: pass"


@pytest.mark.parametrize(
    ("code", "exit_codes"),
    [
        # Python reports a refused allocation as MemoryError and exits.
        (ALLOCATE, {1}),
        (SPIN, {-getattr(signal, "SIGXCPU", 0), -getattr(signal, "SIGKILL", 0)}),
    ],
    ids=["memory", "cpu"],
)
def test_child_over_its_limit_is_stopped(
    pipeline,  # noqa: F811
    monkeypatch,
    code,
    exit_codes,
):
    """A stand-in for a tool gone wrong. The limits and the handling of the failure are real."""
    pipeline.settings.job_memory_limit_mb = MEMORY_MB
    real_popen, started = subprocess.Popen, []

    def run_instead(_, **options):
        started.append(real_popen([sys.executable, "-P", "-c", code], **options))
        return started[0]

    hostile, headers = pipeline.submit()
    monkeypatch.setattr("app.worker.sandbox.subprocess.Popen", run_instead)
    pipeline.runner.run(hostile)
    monkeypatch.undo()
    assert started[0].returncode in exit_codes
    assert pipeline.status(hostile, headers)["error"]["code"] == "processing_failed"
    assert list(pipeline.settings.work_dir.iterdir()) == []

    job_id, headers = pipeline.submit()
    pipeline.runner.run(job_id)
    assert pipeline.status(job_id, headers)["status"] == "completed"
