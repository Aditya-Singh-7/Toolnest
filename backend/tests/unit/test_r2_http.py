"""The R2 adapter over real HTTP against tests/fake_s3.py. Simulated: no Cloudflare R2 involved."""

import io

import pytest
from sqlalchemy import update

from app.db.models import Job, StoredFile, utcnow
from app.services import jobs
from app.storage.__main__ import run_checks
from app.storage.base import ObjectMissingError, StorageError, new_key
from app.storage.factory import create_storage
from app.storage.r2 import R2Storage
from tests.fake_s3 import run_fake_s3
from tests.support import make_photo_pdf, read_pages
from tests.unit.conftest import HEALTH_TOKEN
from tests.unit.test_config import R2

PDF = "application/pdf"


@pytest.fixture
def server():
    with run_fake_s3() as value:
        yield value


@pytest.fixture
def make_r2(make_settings, server, monkeypatch):
    # So that boto3's own retries do not slow the tests down.
    monkeypatch.setattr("botocore.endpoint.time.sleep", lambda _: None)
    storages = []

    def factory(**overrides: object) -> R2Storage:
        # Set after validation, which insists on https.
        settings = make_settings(**R2 | overrides).model_copy(
            update={"r2_endpoint_url": server.url}
        )
        storages.append(create_storage(settings))
        return storages[-1]

    yield factory
    for storage in storages:
        storage._client.close()


@pytest.fixture
def r2(make_r2):
    return make_r2()


@pytest.fixture
def cloud(make_pipeline, r2):
    """The whole pipeline with its files in the fake service."""
    with make_pipeline() as pipeline:
        pipeline.storage = pipeline.app.state.storage = r2
        yield pipeline


def test_round_trip_is_signed_and_private(r2, server):
    key, content = new_key("pdf"), b"%PDF-" + bytes(300_000)
    r2.save(key, io.BytesIO(content), PDF)
    assert server.objects[key] == (content, PDF)
    stream = r2.open(key)
    assert stream.read() == content
    stream.close()
    assert r2.exists(key)
    r2.delete(key)
    r2.delete(key)
    assert not r2.exists(key) and server.objects == {}
    for _, path, headers in server.requests:
        names = {name.lower() for name in headers}
        assert "authorization" in names
        assert not any(name.startswith("x-amz-acl") or "grant" in name for name in names)
        assert "sentinel" not in path


@pytest.mark.parametrize("trouble", [(500, "InternalError"), (503, "SlowDown"), "lost"], ids=str)
def test_short_trouble_is_retried_with_the_whole_content(r2, server, trouble):
    key, content = new_key("pdf"), bytes(range(256)) * 1000
    server.trouble = [trouble]
    r2.save(key, io.BytesIO(content), PDF)
    assert server.objects[key][0] == content
    assert [method for method, *_ in server.requests] == ["PUT", "PUT"]


@pytest.mark.parametrize("code", ["AccessDenied", "InvalidAccessKeyId", "SignatureDoesNotMatch"])
def test_refused_credentials_are_an_error_everywhere(r2, server, code):
    key = new_key("pdf")
    for action in (
        lambda: r2.save(key, io.BytesIO(b"x"), PDF),
        lambda: r2.open(key),
        lambda: r2.delete(key),
        r2.check,
    ):
        server.trouble = [(403, code)]
        with pytest.raises(StorageError, match=code) as error:
            action()
        assert not isinstance(error.value, ObjectMissingError)
        assert "detail" not in str(error.value)


def test_missing_bucket_is_not_a_missing_file(make_r2):
    """Otherwise cleanup would record files as deleted that it never reached."""
    wrong = make_r2(r2_bucket="wrong")
    for action in (
        wrong.check,
        lambda: wrong.open(new_key("pdf")),
        lambda: wrong.delete(new_key("pdf")),
    ):
        with pytest.raises(StorageError, match="NoSuchBucket") as error:
            action()
        assert not isinstance(error.value, ObjectMissingError)


def test_unreachable_service(make_r2, server, monkeypatch):
    monkeypatch.setattr(type(server), "url", "http://127.0.0.1:1")
    with pytest.raises(StorageError, match=r"EndpointConnectionError|ConnectTimeoutError"):
        make_r2().check()


@pytest.mark.parametrize("tool", ["rotate-pdf", "compress-pdf"])
def test_whole_workflow_with_files_in_the_bucket(cloud, server, tool):
    original = make_photo_pdf()
    with cloud.worker():
        job_id, headers = cloud.submit(original, tool)
        assert cloud.wait(job_id, headers)["status"] == "completed"
    response = cloud.download(job_id, headers)
    assert response.status_code == 200 and len(read_pages(response.content)) == 2
    # The visitor gets the file from the API and never learns about the bucket.
    assert "127.0.0.1" not in str(response.headers) and "location" not in response.headers
    assert len(server.objects) == 2
    assert not cloud.settings.local_storage_dir.exists()
    assert cloud.client.delete(f"/api/v1/jobs/{job_id}", headers=headers).status_code == 204
    assert cloud.cleaner.run().files_deleted == 2
    assert server.objects == {}


def test_outage_refuses_uploads_and_never_uses_the_local_disk(cloud, server):
    server.trouble = [(503, "ServiceUnavailable")] * 3
    response = cloud.upload()
    assert (response.status_code, response.json()["error"]["code"]) == (503, "storage_unavailable")
    assert "ServiceUnavailable" not in response.text
    assert not cloud.settings.local_storage_dir.exists()
    assert cloud.upload().status_code == 201


def test_upload_that_arrived_without_an_answer_is_deleted(cloud, server):
    server.trouble = ["lost"] * 3
    assert cloud.upload().status_code == 503
    assert len(server.objects) == 1, "the service has the file although the upload failed"
    assert cloud.cleaner.run().files_deleted == 1
    assert server.objects == {}


def test_interrupted_reading_is_retried_as_a_whole(cloud, server, monkeypatch):
    monkeypatch.setattr(jobs, "RETRY_DELAYS_SECONDS", (0,))
    job_id, headers = cloud.submit(make_photo_pdf())
    server.trouble = ["cut"]
    cloud.runner.run(job_id)
    assert cloud.status(job_id, headers)["status"] == "queued"
    cloud.runner.run(job_id)
    assert cloud.status(job_id, headers)["status"] == "completed"


def test_failed_deletion_is_repeated(cloud, server):
    cloud.upload()
    with cloud.database.transaction() as session:
        session.execute(update(StoredFile).values(expires_at=utcnow()))
    server.trouble = [(403, "AccessDenied")]
    assert not cloud.cleaner.run().succeeded
    assert len(server.objects) == 1
    assert cloud.cleaner.run().files_deleted == 1
    assert server.objects == {}


def test_object_removed_by_the_bucket_itself(cloud, server):
    """A lifecycle rule may delete first. The visitor is told that the result is gone."""
    job_id, headers = cloud.submit(make_photo_pdf())
    cloud.runner.run(job_id)
    server.objects.clear()
    assert cloud.download(job_id, headers).status_code == 410
    lost_id, lost_headers = cloud.submit()
    server.objects.clear()
    cloud.runner.run(lost_id)
    assert cloud.status(lost_id, lost_headers)["error"]["code"] == "input_missing"
    with cloud.database.transaction() as session:
        assert session.query(Job).count() == 2


def test_storage_diagnostic(cloud, server):
    auth = {"X-Health-Token": HEALTH_TOKEN}
    assert cloud.client.get("/api/v1/health/storage", headers=auth).status_code == 200
    server.trouble = [(403, "AccessDenied")]
    response = cloud.client.get("/api/v1/health/storage", headers=auth)
    assert (response.status_code, response.json()["error"]["code"]) == (503, "storage_unavailable")


def test_check_command(make_r2, make_settings, server):
    settings = make_settings(**R2).model_copy(update={"r2_endpoint_url": server.url})
    lines = []
    assert run_checks(settings, make_r2(), lines.append)
    assert [line.split()[0] for line in lines[:-1]] == ["ok"] * 5
    assert server.objects == {}

    server.trouble = [(403, "AccessDenied")] * 2
    lines.clear()
    assert not run_checks(settings, make_r2(), lines.append)
    assert "AccessDenied" in lines[0] and "sentinel" not in str(lines)


@pytest.fixture
def check(make_r2, make_settings, server):
    settings = make_settings(**R2).model_copy(update={"r2_endpoint_url": server.url})
    storage, lines = make_r2(), []
    return storage, lines, lambda: run_checks(settings, storage, lines.append)


def test_check_command_survives_an_interrupted_read(check, server):
    _, lines, run = check
    server.trouble = [None, None, "cut"]
    assert not run()
    assert [line.split()[:2] for line in lines[:-1]] == [
        ["ok", "connect"],
        ["ok", "save"],
        ["FAIL", "read:"],
        ["ok", "private"],
        ["ok", "delete"],
    ]
    assert "127.0.0.1" not in str(lines)
    assert server.objects == {}


def test_check_command_deletes_an_object_whose_upload_seemed_to_fail(check, server):
    _, lines, run = check
    server.trouble = [None, "lost", "lost", "lost"]
    assert not run()
    assert lines[1].startswith("FAIL  save") and lines[4] == "ok    delete"
    assert server.objects == {}


def test_check_command_deletes_its_object_when_stopped(check, server, monkeypatch):
    storage, _, run = check
    save = storage.save

    def save_then_stop(*arguments):
        save(*arguments)
        assert len(server.objects) == 1
        raise KeyboardInterrupt

    monkeypatch.setattr(storage, "save", save_then_stop)
    with pytest.raises(KeyboardInterrupt):
        run()
    assert server.objects == {}


def test_check_command_names_an_object_it_could_not_delete(check, server):
    _, lines, run = check
    server.trouble = [None, None, None, None, (403, "AccessDenied")]
    assert not run()
    (left,) = server.objects
    assert "FAIL  delete" in lines[4] and lines[5].endswith(left)
