"""The shared cases with SQLite and a Redis imitation. Not proof of behaviour on real services."""

import pytest

from tests.pipeline_cases import *  # noqa: F403
from tests.support import make_pdf

UPLOAD = "/api/v1/files/upload"


def test_upload_response_and_record(pipeline):
    content = make_pdf()
    response = pipeline.upload(content, name="../../My report.PDF")
    assert response.status_code == 201
    data = response.json()["data"]
    assert data["filename"] == "My report.pdf"
    assert (data["file_type"], data["size_bytes"]) == ("pdf", len(content))
    stored = [p for p in pipeline.settings.local_storage_dir.rglob("*") if p.is_file()]
    assert [p.read_bytes() for p in stored] == [content]
    assert "report" not in str(stored[0]).lower()


def test_upload_size_limit_is_exact(make_pipeline):
    content = make_pdf()
    with make_pipeline(max_upload_bytes=1024) as pipeline:
        exact = content + b"\n" * (1024 - len(content))
        assert pipeline.upload(exact).status_code == 201
        response = pipeline.upload(exact + b"\n")
        assert (response.status_code, response.json()["error"]["code"]) == (
            413,
            "content_too_large",
        )
        # Far over the limit: refused by the middleware before the body is parsed.
        assert pipeline.upload(b"%PDF-" + b"x" * 200_000).status_code == 413


def test_upload_requires_exactly_one_file(pipeline):
    assert pipeline.client.post(UPLOAD).status_code == 422
    files = [("file", ("a.pdf", make_pdf(), "application/pdf"))] * 2
    assert pipeline.client.post(UPLOAD, files=files).status_code == 400


def test_failed_save_leaves_no_usable_file(pipeline, monkeypatch, read_logs):
    from app.storage.base import StorageError

    def broken(*_):
        raise StorageError("disk at /secret/path")

    monkeypatch.setattr(pipeline.storage, "save", broken)
    response = pipeline.upload()
    assert (response.status_code, response.json()["error"]["code"]) == (503, "storage_unavailable")
    assert "secret" not in response.text + str(read_logs())
    assert pipeline.cleaner.run().files_deleted == 1


def test_low_disk_space_refuses_uploads(make_pipeline):
    with make_pipeline(storage_min_free_bytes=2**62) as pipeline:
        assert pipeline.upload().status_code == 503


def test_access_requires_the_right_token(pipeline):
    with pipeline.worker():
        job_id, headers = pipeline.submit()
        pipeline.wait(job_id, headers)
    other = pipeline.upload().json()["data"]
    client = pipeline.client
    for path, method in (("", "GET"), ("/download", "GET"), ("", "DELETE")):
        url = f"/api/v1/jobs/{job_id}{path}"
        assert client.request(method, url).status_code == 401
        for token in ("wrong", other["access_token"], b"\xff"):
            response = client.request(method, url, headers={"X-Access-Token": token})
            assert response.status_code == 404
        assert client.request(method, f"{url}?access_token={headers}").status_code == 401
    assert pipeline.create(other["file_id"], headers).status_code == 404
    assert pipeline.status(job_id, headers)["status"] == "completed"


def test_wrong_token_and_missing_job_look_the_same(pipeline):
    job_id, _ = pipeline.submit()
    bad = {"X-Access-Token": "wrong"}
    errors = [
        pipeline.client.get(f"/api/v1/jobs/{i}", headers=bad).json()["error"]
        for i in (job_id, "00000000-0000-0000-0000-000000000000")
    ]
    assert errors[0] == errors[1]


def test_repeated_request_returns_the_same_job(pipeline):
    uploaded = pipeline.upload().json()["data"]
    headers = {"X-Access-Token": uploaded["access_token"]}
    first = pipeline.create(uploaded["file_id"], headers)
    again = pipeline.create(uploaded["file_id"], headers)
    different = pipeline.create(uploaded["file_id"], headers, angle=180)
    assert (first.status_code, again.status_code, different.status_code) == (202, 200, 202)
    ids = [r.json()["data"]["job_id"] for r in (first, again, different)]
    assert ids[0] == ids[1] != ids[2]


def test_identical_job_can_be_created_after_failure(pipeline):
    uploaded = pipeline.upload(b"%PDF-broken").json()["data"]
    headers = {"X-Access-Token": uploaded["access_token"]}
    job_id = pipeline.create(uploaded["file_id"], headers).json()["data"]["job_id"]
    pipeline.runner.run(job_id)
    assert pipeline.create(uploaded["file_id"], headers).status_code == 202


@pytest.mark.parametrize(
    "parameters",
    [
        {"angle": 45},
        {"angle": "90"},
        {"angle": None},
        {"pages": "abc"},
        {"pages": "1;2"},
        {"pages": ""},
        {"pages": "1," * 400 + "1"},
        {"unknown": 1},
    ],
    ids=str,
)
def test_invalid_parameters(pipeline, parameters):
    uploaded = pipeline.upload().json()["data"]
    headers = {"X-Access-Token": uploaded["access_token"]}
    response = pipeline.create(uploaded["file_id"], headers, **parameters)
    assert response.status_code == 422
    field = response.json()["error"]["details"][0]["field"]
    assert field == f"body.parameters.{next(iter(parameters))}"


def test_unknown_tool(pipeline):
    uploaded = pipeline.upload().json()["data"]
    response = pipeline.client.post(
        "/api/v1/jobs",
        json={"file_id": uploaded["file_id"], "tool": "../evil"},
        headers={"X-Access-Token": uploaded["access_token"]},
    )
    assert (response.status_code, response.json()["error"]["code"]) == (422, "unsupported_tool")


def test_queue_limit(make_pipeline):
    with make_pipeline(max_active_jobs=1) as pipeline:
        pipeline.submit()
        uploaded = pipeline.upload().json()["data"]
        response = pipeline.create(
            uploaded["file_id"], {"X-Access-Token": uploaded["access_token"]}
        )
        assert (response.status_code, response.headers["Retry-After"]) == (503, "30")


def test_job_survives_redis_being_down(pipeline, monkeypatch):
    import redis.exceptions

    def down(*_, **__):
        raise redis.exceptions.ConnectionError("no redis")

    monkeypatch.setattr(pipeline.queue.broker, "enqueue", down)
    job_id, headers = pipeline.submit()
    assert pipeline.status(job_id, headers)["status"] == "queued"


def test_processing_timeout_kills_the_child(make_pipeline, monkeypatch, tmp_path):
    import subprocess
    import sys
    import time

    real_run = subprocess.run

    def slow_run(command, **options):
        return real_run([sys.executable, "-c", "import time; time.sleep(30)"], **options)

    with make_pipeline(job_timeout_seconds=1) as pipeline:
        job_id, headers = pipeline.submit()
        monkeypatch.setattr("app.worker.sandbox.subprocess.run", slow_run)
        started = time.monotonic()
        pipeline.runner.run(job_id)
        assert time.monotonic() - started < 10
        assert pipeline.status(job_id, headers)["error"]["code"] == "processing_timeout"
        assert list(pipeline.settings.work_dir.iterdir()) == []


def test_child_process_receives_no_credentials(pipeline, monkeypatch):
    import subprocess

    seen = {}
    real_run = subprocess.run

    def spy(command, **options):
        seen.update(options)
        return real_run(command, **options)

    monkeypatch.setenv("DATABASE_URL", "secret")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "secret")
    monkeypatch.setattr("app.worker.sandbox.subprocess.run", spy)
    job_id, _ = pipeline.submit()
    pipeline.runner.run(job_id)
    assert "secret" not in str(seen["env"])
    assert not any("sentinel" in str(value) for value in seen["env"].values())


def test_tokens_and_filenames_are_not_logged_or_stored(pipeline, read_logs):
    uploaded = pipeline.upload(name="private-name.pdf").json()["data"]
    headers = {"X-Access-Token": uploaded["access_token"]}
    with pipeline.worker():
        job_id = pipeline.create(uploaded["file_id"], headers).json()["data"]["job_id"]
        pipeline.wait(job_id, headers)
        pipeline.download(job_id, headers)
    pipeline.cleaner.run()
    logs = str(read_logs())
    assert job_id in logs
    assert uploaded["access_token"] not in logs and "private-name" not in logs

    from sqlalchemy import text

    with pipeline.database.transaction() as session:
        rows = session.execute(text("SELECT * FROM files")).all()
    assert uploaded["access_token"] not in str(rows)


def test_download_filename_is_safe(pipeline):
    uploaded = pipeline.upload(name='résumé "x"\r\nSet-Cookie: a.pdf').json()["data"]
    headers = {"X-Access-Token": uploaded["access_token"]}
    job_id = pipeline.create(uploaded["file_id"], headers).json()["data"]["job_id"]
    pipeline.runner.run(job_id)
    response = pipeline.download(job_id, headers)
    assert response.status_code == 200
    assert "Set-Cookie" not in response.headers
    disposition = response.headers["Content-Disposition"]
    assert disposition.count('"') == 2
    assert "filename*=UTF-8''r%C3%A9sum%C3%A9" in disposition


def test_missing_output_is_reported(pipeline):
    job_id, headers = pipeline.submit()
    pipeline.runner.run(job_id)
    for path in pipeline.settings.local_storage_dir.rglob("*.pdf"):
        path.unlink()
    assert pipeline.download(job_id, headers).status_code == 410
