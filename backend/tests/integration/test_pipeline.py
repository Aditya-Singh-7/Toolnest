"""The shared pipeline cases with real PostgreSQL and Redis."""

from datetime import timedelta
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select, text

from app.core.config import ENV_FILE, Settings
from app.db.models import Job, StoredFile
from app.db.session import Database
from app.worker.queue import JobQueue, create_broker
from tests.pipeline_cases import *  # noqa: F403
from tests.support import open_pipeline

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
        assert stored.expires_at == job.expires_at == job.created_at + timedelta(hours=1)


def test_requests_and_jobs_return_their_connections(pipeline):
    with pipeline.worker():
        job_id, headers = pipeline.submit()
        pipeline.wait(job_id, headers)
        pipeline.download(job_id, headers)
        pipeline.upload(b"not a pdf")
        pipeline.create(str(uuid4()), headers)
    assert pipeline.database.engine.pool.checkedout() == 0
