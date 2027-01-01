"""When files in the bucket are deleted. Simulated by tests/fake_s3.py: no Cloudflare R2 involved.

The clock is moved instead of the records, so the real retention settings are what is tested.
"""

import json
import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from app.core.logging import configure_logging
from app.db.models import Job, StoredFile
from app.services import jobs
from app.storage.base import SETTLE_SECONDS, StorageError
from tests.conftest import DB_PASSWORD, HEALTH_TOKEN, REDIS_PASSWORD
from tests.pipeline_cases import Crash
from tests.unit.test_config import R2

HOUR = 3600
TEN_MINUTES = 600


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        now = datetime(2030, 1, 1, tzinfo=UTC)

        def set(self, seconds: float) -> None:
            self.now = datetime(2030, 1, 1, tzinfo=UTC) + timedelta(seconds=seconds)

    value = Clock()
    for module in ("services.files", "services.jobs", "services.cleanup", "worker.runner"):
        monkeypatch.setattr(f"app.{module}.utcnow", lambda: value.now)
    monkeypatch.setattr(jobs, "RETRY_DELAYS_SECONDS", (0,))
    return value


def records(cloud, model) -> int:
    with cloud.database.transaction() as session:
        return session.scalar(select(func.count()).select_from(model))


def test_retention_settings(cloud):
    assert cloud.settings.file_retention_seconds == HOUR
    assert cloud.settings.file_max_lifetime_seconds == 2 * HOUR
    assert cloud.settings.unused_upload_seconds == TEN_MINUTES


def test_upload_without_a_job_goes_after_ten_minutes(cloud, server, clock):
    uploaded = cloud.upload().json()["data"]
    clock.set(TEN_MINUTES - 1)
    assert cloud.cleaner.run().files_deleted == 0 and len(server.objects) == 1
    clock.set(TEN_MINUTES)
    late = cloud.create(uploaded["file_id"], {"X-Access-Token": uploaded["access_token"]})
    assert late.status_code == 404
    assert cloud.cleaner.run().files_deleted == 1 and server.objects == {}


def test_upload_with_a_failed_job_stays_for_the_hour(cloud, server, clock):
    """So that trying again, or with other settings, needs no new upload."""
    job_id, headers = cloud.submit(pages="99")
    cloud.runner.run(job_id)
    assert cloud.status(job_id, headers)["status"] == "failed"
    clock.set(HOUR - 1)
    assert cloud.cleaner.run().files_deleted == 0 and len(server.objects) == 1
    clock.set(HOUR)
    assert cloud.cleaner.run().files_deleted == 1 and server.objects == {}


def test_unused_upload_is_deleted_once_storage_works_again(cloud, server, clock, monkeypatch):
    cloud.upload()
    clock.set(TEN_MINUTES)
    real = cloud.storage.delete

    def broken(_):
        raise OSError("storage is down")

    monkeypatch.setattr(cloud.storage, "delete", broken)
    result = cloud.cleaner.run()
    assert (result.files_failed, result.succeeded, len(server.objects)) == (1, False, 1)
    monkeypatch.setattr(cloud.storage, "delete", real)
    assert cloud.cleaner.run().files_deleted == 1 and server.objects == {}


def test_upload_that_arrives_after_its_expiry_is_deleted(cloud, server, clock, monkeypatch):
    """Cleanup has given it up by then. The object must not stay behind without a record."""
    real = cloud.storage.save

    def slow(*args):
        clock.set(TEN_MINUTES)
        assert cloud.cleaner.run().files_deleted == 1
        real(*args)

    monkeypatch.setattr(cloud.storage, "save", slow)
    assert cloud.upload().status_code == 503
    assert len(server.objects) == 1
    assert cloud.cleaner.run().files_deleted == 1 and server.objects == {}


def test_completed_job(cloud, server, clock):
    """The result has its own hour, and the records go a week later."""
    job_id, headers = cloud.submit()
    clock.set(1800)
    cloud.runner.run(job_id)
    result = list(server.objects)[1]
    clock.set(HOUR)
    cloud.cleaner.run()
    assert list(server.objects) == [result]
    assert cloud.download(job_id, headers).status_code == 200
    clock.set(1800 + HOUR)
    assert cloud.download(job_id, headers).status_code == 404
    cloud.cleaner.run()
    assert server.objects == {}

    assert (records(cloud, Job), records(cloud, StoredFile)) == (1, 2)
    clock.set(1800 + HOUR + cloud.settings.metadata_retention_seconds + 1)
    cloud.cleaner.run()
    assert (records(cloud, Job), records(cloud, StoredFile)) == (0, 0)


def test_nothing_is_kept_past_two_hours(cloud, server, clock):
    job_id, headers = cloud.submit()
    cloud.upload()
    clock.set(HOUR - 1)
    # Other work on the same upload, begun at the last moment and finished later.
    with cloud.database.transaction() as session:
        file_id = str(session.get_one(Job, jobs.UUID(job_id)).input_file_id)
    late = cloud.create(file_id, headers, angle=180).json()["data"]["job_id"]
    clock.set(HOUR + 1800)
    cloud.runner.run(late)
    clock.set(2 * HOUR - 1)
    assert cloud.download(late, headers).status_code == 200
    clock.set(2 * HOUR)
    assert cloud.download(late, headers).status_code == 404
    cloud.cleaner.run()
    assert server.objects == {}


def test_failed_job(cloud, server, clock):
    job_id, headers = cloud.submit(pages="9")
    cloud.runner.run(job_id)
    assert cloud.status(job_id, headers)["error"]["code"] == "invalid_pages"
    clock.set(HOUR)
    cloud.cleaner.run()
    assert server.objects == {}


def test_job_that_no_worker_took(cloud, server, clock):
    cloud.submit()
    clock.set(HOUR)
    result = cloud.cleaner.run()
    assert (result.jobs_expired, result.files_deleted) == (1, 1) and server.objects == {}


@pytest.mark.parametrize("state", ["queued", "saving", "completed"])
def test_cancelled_job(cloud, server, clock, monkeypatch, state):
    job_id, headers = cloud.submit()

    def cancel():
        url = f"/api/v1/jobs/{job_id}"
        assert cloud.client.delete(url, headers=headers).status_code == 204

    if state == "saving":
        save = cloud.storage.save
        monkeypatch.setattr(cloud.storage, "save", lambda *a: (cancel(), save(*a)))
    if state != "queued":
        cloud.runner.run(job_id)
    if state != "saving":
        cancel()
    assert len(server.objects) == (1 if state == "queued" else 2)
    cloud.cleaner.run()
    assert server.objects == {}, "without waiting for any expiry"


@pytest.mark.parametrize("started", [1800, 2 * HOUR - 1], ids=["early", "at-the-limit"])
@pytest.mark.parametrize("saved", [False, True], ids=["before-saving", "after-saving"])
def test_worker_that_dies_while_saving(cloud, server, clock, monkeypatch, started, saved):
    job_id, _ = cloud.submit()
    with cloud.database.transaction() as session:
        session.execute(update(Job).values(expires_at=clock.now + timedelta(hours=2)))
    clock.set(started)
    save = cloud.storage.save

    def crash(*arguments):
        cloud.cleaner.run()
        if saved:
            save(*arguments)
        raise Crash

    with monkeypatch.context() as patch, pytest.raises(Crash):
        patch.setattr(cloud.storage, "save", crash)
        # Not even its own tidying up happens.
        patch.setattr("app.worker.runner.update", lambda *_: (_ for _ in ()).throw(Crash()))
        cloud.runner.run(job_id)
    assert len(server.objects) == 1 + saved
    clock.set(max(started + 241, 2 * HOUR))
    result = cloud.cleaner.run()
    assert (result.jobs_recovered, result.jobs_expired) == (1, 1)
    assert server.objects == {}


@pytest.mark.parametrize("seconds", [10, SETTLE_SECONDS + 60], ids=["usual", "very-slow"])
def test_limit_reached_while_a_result_is_saved(cloud, server, clock, monkeypatch, seconds):
    """Cleanup must not forget an object that arrives only after it has looked."""
    job_id, headers = cloud.submit()
    with cloud.database.transaction() as session:
        session.execute(update(Job).values(expires_at=clock.now + timedelta(hours=2)))
    clock.set(2 * HOUR - 5)
    save = cloud.storage.save

    def slow_save(*arguments):
        clock.set(2 * HOUR - 5 + seconds)
        cloud.cleaner.run()
        save(*arguments)

    with monkeypatch.context() as patch:
        patch.setattr(cloud.storage, "save", slow_save)
        cloud.runner.run(job_id)
    assert cloud.download(job_id, headers).status_code == 404
    cloud.cleaner.run()
    assert server.objects == {}


@pytest.mark.parametrize("kind", ["upload", "result"])
def test_object_that_arrives_after_its_saving_failed(cloud, server, clock, kind):
    if kind == "upload":
        server.trouble = ["lost"] * 3
        assert cloud.upload().status_code == 503
    else:
        cloud.settings.job_max_retries = 0
        job_id, headers = cloud.submit()
        server.trouble = [None, "lost", "lost", "lost"]
        cloud.runner.run(job_id)
        assert cloud.status(job_id, headers)["error"]["code"] == "temporary_failure"
    key = list(server.objects)[-1]
    late = server.objects.pop(key)
    clock.set(60)
    cloud.cleaner.run()
    server.objects[key] = late
    clock.set(SETTLE_SECONDS)
    cloud.cleaner.run()
    assert key not in server.objects


def test_files_of_a_former_provider_are_reported(cloud, server, clock, read_logs):
    cloud.upload()
    with cloud.database.transaction() as session:
        session.execute(update(StoredFile).values(storage_provider="local"))
    assert cloud.cleaner.run().succeeded, "not expired yet"
    clock.set(HOUR)
    result = cloud.cleaner.run()
    assert (result.files_unreachable, result.files_deleted, result.succeeded) == (1, 0, False)
    assert "no longer configured" in str(read_logs())
    with cloud.database.transaction() as session:
        session.execute(update(StoredFile).values(storage_provider="r2"))
    assert cloud.cleaner.run().succeeded and server.objects == {}


def test_hanging_storage_does_not_hold_up_the_rest_of_cleanup(cloud, server, clock, monkeypatch):
    """One deletion can then take 90 seconds, and hundreds may be due."""
    for _ in range(5):
        cloud.upload()
    cloud.submit()
    clock.set(HOUR)
    with cloud.database.transaction() as session:
        session.execute(
            update(Job).values(
                status="processing", started_at=clock.now, expires_at=clock.now + timedelta(hours=1)
            )
        )
    elapsed, attempts = [0.0], []

    def hang(key):
        attempts.append(key)
        elapsed[0] += 90
        raise StorageError("timeout")

    with monkeypatch.context() as patch:
        patch.setattr("app.services.cleanup.time.monotonic", lambda: elapsed[0])
        patch.setattr(cloud.storage, "delete", hang)
        result = cloud.cleaner.run()
        assert (len(attempts), result.files_failed, result.succeeded) == (2, 2, False)
        clock.set(HOUR + 300)
        assert cloud.cleaner.run().jobs_recovered == 1
    # Afterwards nothing was forgotten.
    assert cloud.cleaner.run().files_deleted == 5
    assert len(server.objects) == 1


@pytest.mark.parametrize("error", [None, RuntimeError("r2-secret-sentinel")], ids=["r2", "bug"])
def test_failed_deletion_spares_no_other_file_and_logs_no_secret(
    cloud, server, clock, monkeypatch, log_output, read_logs, make_settings, error
):
    configure_logging(make_settings(**R2, log_level="DEBUG"))
    try:
        for _ in range(3):
            cloud.upload(name="private-name.pdf")
        stuck = list(server.objects)[1]
        clock.set(HOUR)
        delete = cloud.storage.delete

        def broken(key):
            if key == stuck:
                if error:
                    raise error
                server.trouble = [(403, "AccessDenied")]
            delete(key)

        with monkeypatch.context() as patch:
            patch.setattr(cloud.storage, "delete", broken)
            for _ in range(2):
                result = cloud.cleaner.run()
                assert (result.files_failed, result.succeeded) == (1, False)
                assert list(server.objects) == [stuck]
        with cloud.database.transaction() as session:
            states = sorted(session.scalars(select(StoredFile.deletion_status)))
        assert states == ["deleted", "deleted", "deleting"]
        assert cloud.cleaner.run().succeeded and server.objects == {}
    finally:
        logging.getLogger().setLevel(logging.WARNING)

    failures = [entry for entry in read_logs() if "tried again" in entry["message"]]
    assert len(failures) == 2 and all(entry["file_id"] for entry in failures)
    text = log_output.getvalue()
    signature = [h["Authorization"].split("Signature=")[1] for *_, h in server.requests]
    for private in (
        *("r2-key-sentinel", "r2-secret-sentinel", "private-name", stuck),
        *(HEALTH_TOKEN, DB_PASSWORD, REDIS_PASSWORD),
        *signature,
    ):
        assert private not in text
    assert json.loads(text.splitlines()[-1])
