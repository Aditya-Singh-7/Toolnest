"""End-to-end cases, run by both suites.

tests/unit runs them with SQLite and an in-memory Redis imitation; tests/integration runs the
same cases with real PostgreSQL and Redis. Both use the real API, queue library, worker, sandbox
process and local storage.
"""

import io
import os
import sys
import threading
import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError

from app.db.models import Job, StoredFile, utcnow
from app.services import cleanup, jobs
from app.services.files import store_upload
from app.storage.base import StorageError
from app.worker import sandbox
from tests.support import make_pdf, make_photo_pdf, read_pages


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    monkeypatch.setattr(jobs, "RETRY_DELAYS_SECONDS", (0,))


def test_rotate_pdf_end_to_end(pipeline):
    original = make_pdf((0, 0, 90, 270))
    with pipeline.worker():
        job_id, headers = pipeline.submit(original, angle=90, pages="2-4")
        job = pipeline.wait(job_id, headers)
    assert (job["status"], job["progress"], job["error"]) == ("completed", 100, None)
    assert job["completed_at"]

    response = pipeline.download(job_id, headers)
    assert response.status_code == 200
    assert response.headers["Content-Type"] == "application/pdf"
    assert response.headers["Content-Disposition"].startswith('attachment; filename="doc-rotated')
    assert int(response.headers["Content-Length"]) == len(response.content)
    # Same pages in the same order; 270 + 90 wraps around to 0.
    assert read_pages(response.content) == [(100, 0), (101, 90), (102, 180), (103, 0)]

    with pipeline.database.transaction() as session:
        stored = session.scalar(select(StoredFile).where(StoredFile.kind == "input"))
        with pipeline.storage.open(stored.storage_key) as content:
            assert content.read() == original, "the upload must not be modified"


def test_compress_pdf_end_to_end(pipeline):
    original = make_photo_pdf()
    with pipeline.worker():
        job_id, headers = pipeline.submit(original, "compress-pdf", level="small")
        job = pipeline.wait(job_id, headers)
    assert (job["status"], job["error"]) == ("completed", None)
    response = pipeline.download(job_id, headers)
    assert response.headers["Content-Disposition"].startswith(
        'attachment; filename="doc-compressed'
    )
    # The sizes in the answer are those of the real files.
    assert job["input_size_bytes"] == len(original)
    assert job["output_size_bytes"] == len(response.content) < len(original) / 2
    assert read_pages(response.content) == read_pages(original) == [(400, 0), (300, 90)]


def test_file_that_cannot_be_compressed_gives_no_result(pipeline):
    with pipeline.worker():
        job_id, headers = pipeline.submit(make_pdf(), "compress-pdf")
        job = pipeline.wait(job_id, headers)
    assert (job["status"], job["error"]["code"]) == ("failed", "not_smaller")
    assert "could not be made smaller" in job["error"]["message"]
    assert (job["input_size_bytes"], job["output_size_bytes"]) == (len(make_pdf()), None)
    assert pipeline.download(job_id, headers).status_code == 409
    with pipeline.database.transaction() as session:
        assert session.scalar(select(Job.retry_count)) == 0
        assert session.scalar(select(func.count()).select_from(StoredFile)) == 1


def test_two_tools_can_use_one_upload(pipeline):
    uploaded = pipeline.upload(make_photo_pdf()).json()["data"]
    headers = {"X-Access-Token": uploaded["access_token"]}
    for tool in ("rotate-pdf", "compress-pdf"):
        job_id = pipeline.create(uploaded["file_id"], headers, tool).json()["data"]["job_id"]
        pipeline.runner.run(job_id)
        assert pipeline.status(job_id, headers)["status"] == "completed"


@pytest.mark.parametrize(
    ("tool", "suffix", "remaining"),
    [
        ("extract-pdf-pages", "extracted", [(100, 0), (102, 180)]),
        ("delete-pdf-pages", "trimmed", [(101, 90), (103, 270)]),
    ],
)
def test_page_tools_end_to_end(pipeline, tool, suffix, remaining):
    with pipeline.worker():
        job_id, headers = pipeline.submit(make_pdf((0, 90, 180, 270)), tool, pages="3, 1")
        job = pipeline.wait(job_id, headers)
    assert (job["status"], job["error"]) == ("completed", None)
    response = pipeline.download(job_id, headers)
    disposition = response.headers["Content-Disposition"]
    assert disposition.startswith(f'attachment; filename="doc-{suffix}')
    assert read_pages(response.content) == remaining
    assert job["output_size_bytes"] == len(response.content)


@pytest.mark.parametrize(
    ("tool", "pages", "code"),
    [
        ("extract-pdf-pages", "3", "invalid_pages"),
        ("delete-pdf-pages", "2-3", "invalid_pages"),
        ("delete-pdf-pages", "1-2", "no_pages_left"),
    ],
)
def test_page_selections_without_a_result(pipeline, tool, pages, code):
    with pipeline.worker():
        job_id, headers = pipeline.submit(make_pdf((0, 0)), tool, pages=pages)
        job = pipeline.wait(job_id, headers)
    assert (job["status"], job["error"]["code"]) == ("failed", code)
    assert pipeline.download(job_id, headers).status_code == 409


@pytest.mark.parametrize(
    ("content", "parameters", "code"),
    [
        (b"%PDF-1.7\nnot really a pdf\nstartxref\n0\n%%EOF", {}, "invalid_file"),
        (b"%PDF-1.7\n" + make_pdf((0,) * 5)[300:], {}, "invalid_file"),
        (make_pdf((0, 0)), {"pages": "3"}, "invalid_pages"),
    ],
    ids=["garbage", "truncated", "page-out-of-range"],
)
def test_bad_input_fails_without_retry(pipeline, content, parameters, code):
    with pipeline.worker():
        job_id, headers = pipeline.submit(content, **parameters)
        job = pipeline.wait(job_id, headers)
    assert (job["status"], job["error"]["code"]) == ("failed", code)
    assert pipeline.download(job_id, headers).status_code == 409
    with pipeline.database.transaction() as session:
        assert session.scalar(select(Job.retry_count)) == 0
        assert session.scalar(select(func.count()).select_from(StoredFile)) == 1


def test_damaged_upload_is_refused_and_not_stored(pipeline):
    response = pipeline.upload(make_pdf((0,) * 5)[:-200])
    assert (response.status_code, response.json()["error"]["code"]) == (422, "damaged_file")
    assert not pipeline.settings.local_storage_dir.exists()
    with pipeline.database.transaction() as session:
        assert session.scalar(select(func.count()).select_from(StoredFile)) == 0


def test_stored_files_are_capped(pipeline):
    size = len(make_pdf())
    pipeline.settings.max_stored_bytes = 2 * size + 10
    pipeline.settings.upload_storage_percent = 100
    job_id, headers = pipeline.submit()
    assert pipeline.upload().status_code == 201
    response = pipeline.upload()
    assert (response.status_code, response.json()["error"]["code"]) == (503, "storage_full")
    assert int(response.headers["Retry-After"]) > 0

    # Results count too. There is no room for this one, so the job is tried again later.
    pipeline.runner.run(job_id)
    assert pipeline.status(job_id, headers)["status"] == "queued"
    assert pipeline.client.delete(f"/api/v1/jobs/{job_id}", headers=headers).status_code == 204
    assert pipeline.upload().status_code == 503, "a file takes room until it is really gone"
    assert pipeline.cleaner.run().files_deleted == 1
    assert pipeline.upload().status_code == 201


def test_uploads_leave_room_for_results(pipeline):
    """The jobs already accepted must not fail because others keep uploading."""
    size = len(make_pdf())
    pipeline.settings.max_stored_bytes = 4 * size
    pipeline.settings.upload_storage_percent = 50
    job_id, headers = pipeline.submit()
    assert [pipeline.upload().status_code for _ in range(2)] == [201, 503]
    pipeline.runner.run(job_id)
    assert pipeline.status(job_id, headers)["status"] == "completed"


def test_results_of_one_upload_are_capped(pipeline, monkeypatch):
    """Otherwise one upload could fill the storage, because every setting makes another result."""
    file_id, headers = upload(pipeline)
    monkeypatch.setattr("app.services.quota.RESULTS_EXTRA_BYTES", 100)

    def turn(angle):
        job_id = pipeline.create(file_id, headers, angle=angle).json()["data"]["job_id"]
        pipeline.runner.run(job_id)
        return job_id, pipeline.status(job_id, headers)

    first, job = turn(90)
    assert [job["status"], turn(180)[1]["status"]] == ["completed"] * 2
    refused = turn(270)[1]
    assert (refused["status"], refused["error"]["code"]) == ("failed", "too_many_results")
    # Another visitor's upload is not affected, and deleting a result makes room again.
    other, others = pipeline.submit()
    pipeline.runner.run(other)
    assert pipeline.status(other, others)["status"] == "completed"
    pipeline.client.delete(f"/api/v1/jobs/{first}", headers=headers)
    pipeline.cleaner.run()
    assert turn(270)[1]["status"] == "completed"


def test_temporary_failure_is_retried(pipeline, monkeypatch):
    real_open, calls = pipeline.storage.open, []

    def flaky(key):
        calls.append(key)
        if len(calls) == 1:
            raise StorageError("temporary")
        return real_open(key)

    monkeypatch.setattr(pipeline.storage, "open", flaky)
    with pipeline.worker():
        job_id, headers = pipeline.submit()
        assert pipeline.wait(job_id, headers)["status"] == "completed"
    with pipeline.database.transaction() as session:
        assert session.scalar(select(Job.retry_count)) == 1


def test_retries_are_limited(pipeline, monkeypatch):
    calls = []

    def broken(key):
        calls.append(key)
        raise StorageError("still broken")

    monkeypatch.setattr(pipeline.storage, "open", broken)
    with pipeline.worker():
        job_id, headers = pipeline.submit()
        job = pipeline.wait(job_id, headers)
    assert job["error"]["code"] == "temporary_failure"
    assert "broken" not in str(job)
    assert len(calls) == pipeline.settings.job_max_retries + 1


def test_duplicate_messages_run_once(pipeline, monkeypatch):
    real_open, calls = pipeline.storage.open, []
    monkeypatch.setattr(pipeline.storage, "open", lambda key: calls.append(key) or real_open(key))
    job_id, headers = pipeline.submit()
    for _ in range(3):
        pipeline.queue.enqueue(job_id)
    with pipeline.worker():
        assert pipeline.wait(job_id, headers)["status"] == "completed"
        pipeline.queue.broker.join("jobs", timeout=10_000)
    assert len(calls) == 1


def test_only_one_worker_can_claim_a_job(pipeline):
    job_id, _ = pipeline.submit()
    barrier, claimed = threading.Barrier(5), []

    def claim():
        barrier.wait()
        with pipeline.database.transaction() as session:
            claimed.append(jobs.claim_job(session, jobs.UUID(job_id)))

    threads = [threading.Thread(target=claim) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(claimed) == 5
    assert sum(job is not None for job in claimed) == 1


def test_lost_message_is_sent_again_by_cleanup(pipeline):
    job_id, headers = pipeline.submit()
    pipeline.queue.broker.flush_all()
    with pipeline.database.transaction() as session:
        session.execute(update(Job).values(queued_at=utcnow() - timedelta(hours=1)))
    assert pipeline.cleaner.run().jobs_requeued == 1
    assert pipeline.cleaner.run().jobs_requeued == 0
    with pipeline.worker():
        assert pipeline.wait(job_id, headers)["status"] == "completed"


def test_interrupted_job_is_recovered_and_old_worker_is_ignored(pipeline):
    job_id, headers = pipeline.submit()
    with pipeline.database.transaction() as session:
        lost = jobs.claim_job(session, jobs.UUID(job_id))
        session.execute(update(Job).values(started_at=utcnow() - timedelta(hours=1)))
    assert pipeline.cleaner.run().jobs_recovered == 1
    # The first worker turns out to be alive and reports late.
    with pipeline.database.transaction() as session:
        assert jobs.fail_job(session, lost.id, lost.attempt, "processing_failed") is None
    assert pipeline.status(job_id, headers)["status"] == "queued"
    with pipeline.worker():
        assert pipeline.wait(job_id, headers)["status"] == "completed"


def test_expired_files_and_records_are_removed(pipeline):
    with pipeline.worker():
        job_id, headers = pipeline.submit()
        pipeline.wait(job_id, headers)
    root = pipeline.settings.local_storage_dir
    assert len([p for p in root.rglob("*") if p.is_file()]) == 2

    assert pipeline.cleaner.run().files_deleted == 0, "nothing has expired yet"
    with pipeline.database.transaction() as session:
        past = utcnow() - timedelta(minutes=1)
        session.execute(update(Job).values(expires_at=past))
        session.execute(update(StoredFile).values(expires_at=past))
    assert pipeline.client.get(f"/api/v1/jobs/{job_id}", headers=headers).status_code == 404
    assert pipeline.cleaner.run().files_deleted == 2
    assert list(root.iterdir()) == []
    assert pipeline.cleaner.run().files_deleted == 0

    with pipeline.database.transaction() as session:
        assert set(session.scalars(select(StoredFile.original_filename))) == {""}
        old = utcnow() - timedelta(days=30)
        session.execute(update(Job).values(expires_at=old))
        session.execute(update(StoredFile).values(deleted_at=old))
    assert pipeline.cleaner.run().records_purged == 3


def stored_files(pipeline) -> list:
    root = pipeline.settings.local_storage_dir
    return [path for path in root.rglob("*") if path.is_file()]


def expire_files(pipeline) -> None:
    with pipeline.database.transaction() as session:
        session.execute(update(StoredFile).values(expires_at=utcnow() - timedelta(minutes=1)))


class Crash(BaseException):
    """Ends the work where it is raised, without the handling that ordinary errors get."""


def test_crash_during_an_upload_leaves_nothing_behind(pipeline, monkeypatch):
    def crash(key, *_):
        folder = pipeline.settings.local_storage_dir / key.split("/")[0]
        folder.mkdir(parents=True)
        (folder / "half.part").write_bytes(b"%PDF-")
        raise Crash

    with monkeypatch.context() as patch, pytest.raises(Crash):
        patch.setattr(pipeline.storage, "save", crash)
        with pipeline.database.transaction() as session:
            store_upload(
                session,
                pipeline.storage,
                pipeline.settings,
                filename="a.pdf",
                content_type=None,
                content=io.BytesIO(make_pdf()),
            )
    assert len(stored_files(pipeline)) == 1
    expire_files(pipeline)
    assert pipeline.cleaner.run().files_deleted == 1
    assert list(pipeline.settings.local_storage_dir.iterdir()) == []


@pytest.mark.parametrize("saved", [False, True], ids=["before-saving", "after-saving"])
def test_crash_while_storing_a_result_leaves_nothing_behind(pipeline, monkeypatch, saved):
    job_id, headers = pipeline.submit()
    real_save = pipeline.storage.save

    def crash(*args):
        if saved:
            real_save(*args)
        raise Crash

    # Not even the runner's own tidying up happens, as if the process had been killed.
    with monkeypatch.context() as patch, pytest.raises(Crash):
        patch.setattr(pipeline.storage, "save", crash)
        patch.setattr("app.worker.runner.update", lambda *_: (_ for _ in ()).throw(Crash()))
        pipeline.runner.run(job_id)
    assert len(stored_files(pipeline)) == 1 + saved
    with pipeline.database.transaction() as session:
        session.execute(update(Job).values(started_at=utcnow() - timedelta(hours=1)))
    assert pipeline.cleaner.run().jobs_recovered == 1
    pipeline.runner.run(job_id)
    assert pipeline.status(job_id, headers)["status"] == "completed"
    expire_files(pipeline)
    # The upload, the lost result and the good one.
    assert pipeline.cleaner.run().files_deleted == 3
    assert list(pipeline.settings.local_storage_dir.iterdir()) == []


def test_crash_during_deletion_is_resumed(pipeline, monkeypatch):
    for _ in range(3):
        pipeline.upload()
    expire_files(pipeline)
    real_delete, calls = pipeline.storage.delete, []

    def crash(key):
        calls.append(key)
        if len(calls) == 2:
            raise Crash
        real_delete(key)

    with monkeypatch.context() as patch, pytest.raises(Crash):
        patch.setattr(pipeline.storage, "delete", crash)
        pipeline.cleaner.run()
    assert len(stored_files(pipeline)) == 2
    assert pipeline.cleaner.run().files_deleted == 2
    assert list(pipeline.settings.local_storage_dir.iterdir()) == []


def test_trouble_in_one_cleanup_step_does_not_stop_the_others(pipeline, monkeypatch):
    pipeline.upload()
    expire_files(pipeline)

    def broken(*_):
        raise RuntimeError("broken")

    cleaner = pipeline.cleaner
    monkeypatch.setattr(cleaner, "_recover_interrupted", broken)
    broken.__name__ = "_recover_interrupted"
    result = cleaner.run()
    assert (result.files_deleted, result.steps_failed, result.succeeded) == (1, 1, False)
    assert pipeline.cleaner.run().succeeded


def test_file_that_cannot_be_deleted_is_reported_and_retried(pipeline, monkeypatch):
    pipeline.upload()
    expire_files(pipeline)

    def broken(_):
        raise StorageError("no")

    with monkeypatch.context() as patch:
        patch.setattr(pipeline.storage, "delete", broken)
        result = pipeline.cleaner.run()
    assert (result.files_failed, result.succeeded) == (1, False)
    result = pipeline.cleaner.run()
    assert (result.files_deleted, result.succeeded) == (1, True)


def test_work_directories_of_killed_workers_are_removed(pipeline):
    work = pipeline.settings.work_dir
    for name in ("job-old", "job-new", "unrelated"):
        (work / name).mkdir(parents=True)
        (work / name / "input").write_bytes(b"private")
    for name in ("job-old", "unrelated"):
        os.utime(work / name, (0, 0))
    assert pipeline.cleaner.run().succeeded
    assert {path.name for path in work.iterdir()} == {"job-new", "unrelated"}


def test_file_in_use_is_not_deleted(pipeline):
    job_id, _ = pipeline.submit()
    with pipeline.database.transaction() as session:
        jobs.claim_job(session, jobs.UUID(job_id))
        session.execute(update(StoredFile).values(expires_at=utcnow() - timedelta(minutes=1)))
    assert pipeline.cleaner.run().files_deleted == 0


def test_deleted_job_is_hidden_and_its_files_removed(pipeline):
    with pipeline.worker():
        job_id, headers = pipeline.submit()
        pipeline.wait(job_id, headers)
    url = f"/api/v1/jobs/{job_id}"
    assert pipeline.client.delete(url, headers=headers).status_code == 204
    assert pipeline.client.get(url, headers=headers).status_code == 404
    assert pipeline.download(job_id, headers).status_code == 404
    assert pipeline.client.delete(url, headers=headers).status_code == 404
    assert pipeline.cleaner.run().files_deleted == 2


def test_result_of_a_job_deleted_while_running_is_discarded(pipeline, monkeypatch):
    job_id, headers = pipeline.submit()
    real_save = pipeline.storage.save

    def delete_then_save(*args):
        pipeline.client.delete(f"/api/v1/jobs/{job_id}", headers=headers)
        real_save(*args)

    monkeypatch.setattr(pipeline.storage, "save", delete_then_save)
    pipeline.runner.run(job_id)
    with pipeline.database.transaction() as session:
        job = session.scalar(select(Job))
        assert (job.status, job.error_code) == ("failed", "deleted")
    assert pipeline.cleaner.run().files_deleted == 2


def test_deleting_a_running_job_stops_its_process(pipeline, monkeypatch):
    # A stand-in for a slow document. Without being stopped it would hold the worker for a minute.
    endless = "import pathlib, time; pathlib.Path('started').touch(); time.sleep(50)"
    monkeypatch.setattr(sandbox, "COMMAND", [sys.executable, "-c", endless])
    job_id, headers = pipeline.submit()
    running = threading.Thread(target=pipeline.runner.run, args=(job_id,))
    running.start()
    deadline = time.monotonic() + 20
    while not list(pipeline.settings.work_dir.glob("*/started")):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert pipeline.status(job_id, headers)["status"] == "processing"
    assert pipeline.client.delete(f"/api/v1/jobs/{job_id}", headers=headers).status_code == 204
    running.join(10)
    stopped = not running.is_alive()
    running.join()
    assert stopped
    assert list(pipeline.settings.work_dir.iterdir()) == []
    with pipeline.database.transaction() as session:
        job = session.scalar(select(Job))
        assert (job.status, job.error_code, job.retry_count) == ("failed", "deleted", 0)
    assert pipeline.cleaner.run().files_deleted == 1


def test_running_job_survives_when_the_database_cannot_be_asked(pipeline, monkeypatch):
    def down(*_):
        raise OperationalError("SELECT", {}, Exception("down"))

    monkeypatch.setattr(sandbox, "CANCEL_CHECK_SECONDS", 0.01)
    monkeypatch.setattr(jobs, "is_current", down)
    job_id, headers = pipeline.submit()
    pipeline.runner.run(job_id)
    assert pipeline.status(job_id, headers)["status"] == "completed"


def test_job_that_completes_while_it_is_being_deleted_leaves_no_result(pipeline, monkeypatch):
    job_id, headers = pipeline.submit()
    real_get = jobs.get_job

    def complete_after_reading(*args):
        job = real_get(*args)
        pipeline.runner.run(job_id)
        return job

    monkeypatch.setattr(jobs, "get_job", complete_after_reading)
    assert pipeline.client.delete(f"/api/v1/jobs/{job_id}", headers=headers).status_code == 204
    with pipeline.database.transaction() as session:
        job = session.scalar(select(Job))
        assert job.status == "completed" and job.output_file_id and job.deleted_at
    assert pipeline.cleaner.run().files_deleted == 2


def upload(pipeline) -> tuple[str, dict]:
    uploaded = pipeline.upload().json()["data"]
    return uploaded["file_id"], {"X-Access-Token": uploaded["access_token"]}


def age_file(pipeline, *, age: int, remaining: int) -> None:
    """Pretend the upload happened `age` seconds ago and expires in `remaining` seconds."""
    now = utcnow()
    with pipeline.database.transaction() as session:
        session.execute(
            update(StoredFile)
            .where(StoredFile.kind == "input")
            .values(
                created_at=now - timedelta(seconds=age),
                expires_at=now + timedelta(seconds=remaining),
            )
        )


def test_active_jobs_per_file_are_limited(pipeline):
    pipeline.settings.max_active_jobs_per_file = 2
    file_id, headers = upload(pipeline)
    created = [pipeline.create(file_id, headers, angle=angle) for angle in (90, 180)]
    assert [response.status_code for response in created] == [202, 202]
    first, second = (response.json()["data"]["job_id"] for response in created)

    refused = pipeline.create(file_id, headers, angle=270)
    assert (refused.status_code, refused.json()["error"]["code"]) == (429, "too_many_active_jobs")
    assert int(refused.headers["Retry-After"]) > 0
    # Repeating a request creates nothing, and other files are not affected.
    assert pipeline.create(file_id, headers, angle=90).status_code == 200
    assert pipeline.create(*upload(pipeline)).status_code == 202

    # Completed, failed and deleted jobs all make room.
    pipeline.runner.run(first)
    assert pipeline.status(first, headers)["status"] == "completed"
    third = pipeline.create(file_id, headers, angle=270)
    assert third.status_code == 202
    assert pipeline.create(file_id, headers, pages="1").status_code == 429
    assert pipeline.client.delete(f"/api/v1/jobs/{second}", headers=headers).status_code == 204
    bad = pipeline.create(file_id, headers, pages="9")
    assert bad.status_code == 202
    assert pipeline.create(file_id, headers, pages="1").status_code == 429
    pipeline.runner.run(bad.json()["data"]["job_id"])
    assert pipeline.create(file_id, headers, pages="1").status_code == 202


def test_a_retry_reuses_its_job_and_its_place(pipeline, monkeypatch):
    def broken(_):
        raise StorageError("temporary")

    pipeline.settings.max_active_jobs_per_file = 1
    file_id, headers = upload(pipeline)
    job_id = pipeline.create(file_id, headers).json()["data"]["job_id"]
    with monkeypatch.context() as patch:
        patch.setattr(pipeline.storage, "open", broken)
        pipeline.runner.run(job_id)
    assert pipeline.status(job_id, headers)["status"] == "queued"
    assert pipeline.create(file_id, headers, angle=180).status_code == 429
    pipeline.runner.run(job_id)
    assert pipeline.status(job_id, headers)["status"] == "completed"
    with pipeline.database.transaction() as session:
        assert session.scalar(select(func.count()).select_from(Job)) == 1


def test_jobs_do_not_extend_the_life_of_an_upload(pipeline):
    file_id, headers = upload(pipeline)
    age_file(pipeline, age=3500, remaining=100)

    def file_expiry():
        with pipeline.database.transaction() as session:
            return session.scalar(select(StoredFile.expires_at).where(StoredFile.kind == "input"))

    before = file_expiry()
    for angle in (90, 180, 270):
        job_id = pipeline.create(file_id, headers, angle=angle).json()["data"]["job_id"]
        pipeline.runner.run(job_id)
    assert file_expiry() == before


def test_results_never_outlive_the_maximum_lifetime(pipeline):
    file_id, headers = upload(pipeline)
    maximum = pipeline.settings.file_max_lifetime_seconds
    age_file(pipeline, age=maximum - 60, remaining=30)
    job_id = pipeline.create(file_id, headers).json()["data"]["job_id"]
    pipeline.runner.run(job_id)
    assert pipeline.download(job_id, headers).status_code == 200
    with pipeline.database.transaction() as session:
        job = session.scalar(select(Job))
        deadline = job.input_file.created_at + timedelta(seconds=maximum)
        assert job.expires_at == job.output_file.expires_at == deadline


def test_result_finished_after_the_maximum_lifetime_is_not_offered(pipeline):
    file_id, headers = upload(pipeline)
    job_id = pipeline.create(file_id, headers).json()["data"]["job_id"]
    age_file(pipeline, age=pipeline.settings.file_max_lifetime_seconds + 60, remaining=-60)
    pipeline.runner.run(job_id)
    assert pipeline.download(job_id, headers).status_code == 404
    assert pipeline.cleaner.run().files_deleted == 2
    assert pipeline.cleaner.run().files_deleted == 0


@pytest.mark.parametrize("cleaned", [False, True], ids=["usual", "very-slow"])
def test_maximum_lifetime_ends_while_a_result_is_saved(pipeline, monkeypatch, cleaned):
    """Cleanup must not forget a file that arrives only after it has looked."""
    job_id, headers = pipeline.submit()
    age_file(pipeline, age=pipeline.settings.file_max_lifetime_seconds + 60, remaining=-60)
    real_save = pipeline.storage.save

    def clean_then_save(*args):
        if cleaned:
            expire_files(pipeline)
        assert pipeline.cleaner.run().files_deleted == cleaned
        real_save(*args)

    with monkeypatch.context() as patch:
        patch.setattr(pipeline.storage, "save", clean_then_save)
        pipeline.runner.run(job_id)
    assert pipeline.download(job_id, headers).status_code == 404
    assert pipeline.cleaner.run().files_deleted == 2
    assert stored_files(pipeline) == []


@pytest.mark.parametrize("running", [False, True], ids=["queued", "processing"])
def test_upload_that_expires_during_a_job_is_kept_until_it_ends(pipeline, monkeypatch, running):
    file_id, headers = upload(pipeline)
    job_id = pipeline.create(file_id, headers).json()["data"]["job_id"]
    age_file(pipeline, age=3700, remaining=-100)
    # No new work for an expired file, but the accepted job may finish.
    assert pipeline.create(file_id, headers, angle=180).status_code == 404
    if running:
        real_open = pipeline.storage.open

        def clean_then_open(key):
            assert pipeline.cleaner.run().files_deleted == 0
            return real_open(key)

        monkeypatch.setattr(pipeline.storage, "open", clean_then_open)
    else:
        assert pipeline.cleaner.run().files_deleted == 0
    pipeline.runner.run(job_id)
    monkeypatch.undo()
    # Now only the upload is due. The result keeps its own, later expiry.
    assert pipeline.cleaner.run().files_deleted == 1
    assert pipeline.cleaner.run().files_deleted == 0
    assert read_pages(pipeline.download(job_id, headers).content) == [(100, 90)]


def test_requests_are_counted(pipeline):
    for limit in ("uploads_per_minute", "requests_per_minute"):
        setattr(pipeline.settings, f"rate_limit_{limit}", 2)
    pipeline.app.middleware_stack = None  # Built again, with these limits.
    # A visitor of its own, because the counts of an earlier test may still be there.
    visitor = (f"visitor-{jobs.UUID(bytes=os.urandom(16))}", 1)
    client = TestClient(pipeline.app, client=visitor)
    pdf = {"file": ("a.pdf", make_pdf(), "application/pdf")}
    uploads = [client.post("/api/v1/files/upload", files=pdf) for _ in range(3)]
    others = [client.get("/api/v1/health/redis").status_code for _ in range(3)]
    # A new minute may begin in between, which only allows more.
    assert [response.status_code for response in uploads][:2] == [201, 201]
    assert uploads[2].status_code in (201, 429) and others[:2] == [401, 401]
    assert 429 in (uploads[2].status_code, others[2])
    assert int(uploads[2].headers.get("Retry-After", 1)) in range(1, 3601)


@pytest.mark.parametrize(
    "values",
    [
        {"status": "unknown"},
        {"progress": 101},
        {"retry_count": -1},
        {"status": "completed"},
        {"status": "failed"},
    ],
    ids=str,
)
def test_database_rejects_invalid_jobs(pipeline, values):
    pipeline.submit()
    with pytest.raises(IntegrityError), pipeline.database.transaction() as session:
        session.execute(update(Job).values(**values))


def test_database_rejects_duplicate_live_jobs_and_missing_files(pipeline):
    pipeline.submit()
    with pipeline.database.transaction() as session:
        job = session.scalar(select(Job))
        copy = {c.key: getattr(job, c.key) for c in Job.__table__.columns if c.key not in ("id",)}
    with pytest.raises(IntegrityError), pipeline.database.transaction() as session:
        session.add(Job(**copy))
    with pytest.raises(IntegrityError), pipeline.database.transaction() as session:
        session.add(Job(**copy | {"dedupe_key": "other", "input_file_id": jobs.UUID(int=1)}))


def check_queue(pipeline) -> tuple[int, object]:
    """The status of the queue diagnostic, and the number of waiting jobs or the error code."""
    token = {"X-Health-Token": pipeline.settings.health_token.get_secret_value()}
    response = pipeline.client.get("/api/v1/health/queue", headers=token)
    body = response.json()
    found = body["data"]["waiting_jobs"] if body["success"] else body["error"]["code"]
    return response.status_code, found


def test_queue_diagnostic_notices_jobs_that_no_worker_takes(pipeline):
    def change(**values: object) -> None:
        with pipeline.database.transaction() as session:
            session.execute(update(Job).values(**values))

    now, limit = utcnow(), pipeline.settings.queue_max_wait_seconds
    long_ago = now - timedelta(seconds=limit + 5)
    assert check_queue(pipeline) == (200, 0)
    job_id, headers = pipeline.submit()
    assert check_queue(pipeline) == (200, 1)
    change(ready_at=now - timedelta(seconds=limit - 30))
    assert check_queue(pipeline) == (200, 1)
    change(ready_at=long_ago)
    assert check_queue(pipeline) == (503, "queue_overdue")
    # Jobs from before the column existed.
    change(ready_at=None)
    assert check_queue(pipeline) == (200, 1)
    change(queued_at=long_ago)
    assert check_queue(pipeline) == (503, "queue_overdue")
    with pipeline.worker():
        assert pipeline.wait(job_id, headers)["status"] == "completed"
    assert check_queue(pipeline) == (200, 0)


@pytest.mark.parametrize("retried", [False, True])
def test_queue_diagnostic_keeps_failing_while_cleanup_sends_a_job_again(
    pipeline, monkeypatch, retried
):
    start = utcnow()
    clock = [start]
    for module in (jobs, cleanup):
        monkeypatch.setattr(module, "utcnow", lambda: clock[0])
    monkeypatch.setattr(jobs, "RETRY_DELAYS_SECONDS", (90,))
    job_id, headers = pipeline.submit()
    due = 0
    if retried:
        # Long ago for a first attempt, but the wait of a retry counts from when it is due.
        clock[0] = start = start + timedelta(minutes=10)
        with pipeline.database.transaction() as session:
            lost = jobs.claim_job(session, jobs.UUID(job_id))
            assert jobs.fail_job(session, lost.id, lost.attempt, "worker_lost", max_retries=2) == 90
        assert check_queue(pipeline) == (200, 0)
        due = 90

    # No worker runs, and cleanup runs every minute.
    failing, sent_again = [], []
    for second in range(due + 1, due + 1202, 60):
        clock[0] = start + timedelta(seconds=second)
        if pipeline.cleaner.run().jobs_requeued:
            sent_again.append(second - due)
        if check_queue(pipeline) == (503, "queue_overdue"):
            failing.append(second - due)
    # From the limit of 3 minutes on without a gap, although the job is sent every 6 minutes.
    assert failing == list(range(181, 1202, 60))
    assert sent_again == [301, 661, 1021]

    with pipeline.worker():
        assert pipeline.wait(job_id, headers)["status"] == "completed"
    assert check_queue(pipeline) == (200, 0)
