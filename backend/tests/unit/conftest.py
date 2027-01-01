import json
from contextlib import contextmanager
from datetime import UTC
from unittest.mock import MagicMock, Mock

import fakeredis
import pytest
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from dramatiq.brokers.redis import RedisBroker
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import DateTime, create_engine, event
from sqlalchemy.dialects.sqlite import DATETIME

from app.core.config import BACKEND_DIR
from app.db.session import Database
from app.main import create_app
from app.storage.factory import create_storage
from app.storage.r2 import R2Storage
from app.worker.queue import JobQueue
from tests.conftest import HEALTH_TOKEN
from tests.fake_s3 import run_fake_s3
from tests.support import open_pipeline


class UtcDateTime(DATETIME):
    """SQLite drops time zones; put UTC back, as PostgreSQL would."""

    def result_processor(self, dialect, coltype):
        parse = super().result_processor(dialect, coltype)
        return lambda value: value and parse(value).replace(tzinfo=UTC)


ALEMBIC_INI = BACKEND_DIR / "alembic.ini"


@pytest.fixture
def make_app(make_settings, tmp_path):
    """Create an app whose PostgreSQL and Redis clients are mocks."""

    def factory(**overrides: object) -> FastAPI:
        app = create_app(make_settings(**{"local_storage_dir": tmp_path / "storage"} | overrides))
        app.state.database.close()
        app.state.redis.close()
        app.state.queue.close()
        app.state.queue = Mock()
        app.state.database = Mock()
        app.state.redis = MagicMock()
        # The rate limits count one request, and one upload in progress.
        pipeline = app.state.redis.pipeline.return_value.__enter__.return_value
        pipeline.execute.return_value = [1] * 12
        return app

    return factory


@pytest.fixture
def app(make_app) -> FastAPI:
    return make_app()


@pytest.fixture
def client(app: FastAPI):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth() -> dict[str, str]:
    return {"X-Health-Token": HEALTH_TOKEN}


@pytest.fixture
def read_logs(log_output):
    """Return the JSON log entries written so far."""

    def read() -> list[dict]:
        return [json.loads(line) for line in log_output.getvalue().splitlines()]

    return read


@pytest.fixture
def make_pipeline(make_settings, tmp_path):
    """The whole pipeline with SQLite for PostgreSQL and fakeredis for Redis."""

    @contextmanager
    def factory(**overrides: object):
        settings = make_settings(
            **{
                "local_storage_dir": tmp_path / "storage",
                "work_dir": tmp_path / "work",
                "storage_min_free_bytes": 0,
            }
            | overrides
        )
        engine = create_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
        engine.dialect.colspecs = engine.dialect.colspecs | {DateTime: UtcDateTime}
        event.listen(
            engine, "connect", lambda connection, _: connection.execute("PRAGMA foreign_keys=ON")
        )
        with engine.begin() as connection:
            run_migration(connection, "upgrade")
        client = fakeredis.FakeRedis(server=fakeredis.FakeServer())
        broker = RedisBroker(client=client, middleware=[], namespace="unit")
        with open_pipeline(settings, Database(settings, engine), JobQueue(broker)) as pipeline:
            # None with Cloud Tasks, where nothing may use Redis.
            if pipeline.app.state.redis is not None:
                pipeline.app.state.redis.close()
                pipeline.app.state.redis = client
            yield pipeline

    return factory


@pytest.fixture
def pipeline(make_pipeline):
    with make_pipeline() as value:
        yield value


@pytest.fixture
def server():
    with run_fake_s3() as value:
        yield value


@pytest.fixture
def make_r2(make_settings, server, monkeypatch):
    # So that boto3's own retries do not slow the tests down.
    monkeypatch.setattr("botocore.endpoint.time.sleep", lambda _: None)
    storages = []

    from tests.unit.test_config import R2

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


def run_migration(connection, direction: str) -> None:
    """Apply the real migration files to a SQLite connection."""
    revisions = list(ScriptDirectory.from_config(Config(ALEMBIC_INI)).walk_revisions())
    if direction == "upgrade":
        revisions.reverse()
    with Operations.context(MigrationContext.configure(connection)):
        for revision in revisions:
            getattr(revision.module, direction)()
