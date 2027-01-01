"""The shared pipeline cases with real PostgreSQL and Redis."""

import threading
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select, text

from app.core.config import ENV_FILE, Settings
from app.db.models import Job, StoredFile, utcnow
from app.db.session import Database
from app.worker.queue import JobQueue, create_broker
from tests.pipeline_cases import *  # noqa: F403
from tests.pipeline_cases import upload
from tests.support import make_pdf, open_pipeline

pytestmark = pytest.mark.integration


def empty_tables(settings: Settings) -> None:
    database = Database(settings)
    try:
        with database.transaction() as session:
            session.execute(text("TRUNCATE jobs, files"))
    finally:
        # Psycopg warns about connections that are not closed, and warnings fail the tests.
        database.close()


@pytest.fixture
def pipeline(make_settings, database_url, redis_url, tmp_path, monkeypatch):
    settings = make_settings(
        database_url=database_url,
        redis_url=redis_url,
        local_storage_dir=tmp_path / "storage",
        work_dir=tmp_path / "work",
        storage_min_free_bytes=0,
    )
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    command.upgrade(Config(ENV_FILE.with_name("alembic.ini")), "head")
    empty_tables(settings)
    database = Database(settings)
    # A namespace of its own, so that no other queue on this server is touched.
    queue = JobQueue(create_broker(settings, namespace=f"toolnest-test-{uuid4().hex}"))
    try:
        with open_pipeline(settings, database, queue) as value:
            yield value
            queue.broker.flush_all()
    finally:
        empty_tables(settings)


def test_migrations_can_be_undone_and_repeated(pipeline):
    config = Config(ENV_FILE.with_name("alembic.ini"))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    command.check(config)


def test_metadata_is_stored_with_the_right_types(pipeline):
    assert {"files", "jobs"} <= set(inspect(pipeline.database.engine).get_table_names())
    job_id, _ = pipeline.submit(angle=180, pages="1")
    with pipeline.database.transaction() as session:
        job = session.scalar(select(Job).where(Job.parameters["angle"].as_integer() == 180))
        stored = session.get_one(StoredFile, job.input_file_id)
        assert str(job.id) == job_id
        assert job.parameters == {"angle": 180, "pages": "1"}
        assert (stored.kind, stored.original_filename) == ("input", "doc.pdf")
        assert (stored.mime_type, stored.deletion_status) == ("application/pdf", "active")
        # Times must come back with a time zone, whichever one the server uses.
        assert job.created_at.tzinfo is not None
        assert stored.expires_at == stored.created_at + timedelta(hours=1)
        assert job.expires_at == job.created_at + timedelta(hours=1)


def test_requests_and_jobs_return_their_connections(pipeline):
    with pipeline.worker():
        job_id, headers = pipeline.submit()
        pipeline.wait(job_id, headers)
        pipeline.download(job_id, headers)
        pipeline.upload(b"not a pdf")
        pipeline.create(str(uuid4()), headers)
    assert pipeline.database.engine.pool.checkedout() == 0


def test_simultaneous_requests_cannot_pass_the_job_limit(pipeline):
    limit = pipeline.settings.max_active_jobs_per_file
    file_id, headers = upload(pipeline)
    barrier, codes = threading.Barrier(8), []

    def create(pages: int) -> None:
        barrier.wait()
        # Different parameters, so that these are not duplicates of each other.
        codes.append(pipeline.create(file_id, headers, pages=",".join("1" * pages)).status_code)

    threads = [threading.Thread(target=create, args=(count,)) for count in range(1, 9)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(codes) == [202] * limit + [429] * (8 - limit)
    with pipeline.database.transaction() as session:
        assert len(session.scalars(select(Job.id)).all()) == limit


def at_once(action, count: int = 8) -> list:
    barrier, results = threading.Barrier(count), []

    def run(index: int) -> None:
        barrier.wait()
        results.append(action(index))

    threads = [threading.Thread(target=run, args=(index,)) for index in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def test_simultaneous_requests_cannot_pass_the_queue_limit(pipeline):
    pipeline.settings.max_active_jobs = 2
    files = [upload(pipeline) for _ in range(8)]
    codes = at_once(lambda index: pipeline.create(*files[index]).status_code)
    assert sorted(codes) == [202] * 2 + [503] * 6


def test_simultaneous_uploads_cannot_pass_the_storage_cap(pipeline):
    pipeline.settings.max_stored_bytes = 3 * len(make_pdf())
    pipeline.settings.upload_storage_percent = 100
    codes = at_once(lambda _: pipeline.upload().status_code)
    assert sorted(codes) == [201] * 3 + [503] * 5


def test_cleanup_waits_for_a_job_that_is_being_created(pipeline):
    """A job accepted just before its file expires must still find the file."""
    file_id, _ = upload(pipeline)
    now = utcnow()
    with pipeline.database.transaction() as session:
        # What create_job does up to its commit, which here comes after the file has expired.
        stored = session.scalar(
            select(StoredFile).where(StoredFile.id == UUID(file_id)).with_for_update()
        )
        session.add(
            Job(
                tool="rotate-pdf",
                parameters={"angle": 90},
                dedupe_key="x",
                input_file_id=stored.id,
                expires_at=now + timedelta(hours=1),
            )
        )
        session.flush()
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr("app.services.cleanup.utcnow", lambda: now + timedelta(minutes=61))
            assert pipeline.cleaner.run().files_deleted == 0
    with pipeline.database.transaction() as session:
        assert session.scalar(select(StoredFile.deletion_status)) == "active"
