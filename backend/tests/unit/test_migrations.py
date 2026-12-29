import io

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from app.core.config import ENV_FILE
from app.db.base import Base
from tests.unit.conftest import run_migration

ALEMBIC_INI = ENV_FILE.with_name("alembic.ini")


def test_migration_history_has_at_most_one_head():
    assert len(ScriptDirectory.from_config(Config(ALEMBIC_INI)).get_heads()) <= 1


def test_environment_runs_offline(monkeypatch: pytest.MonkeyPatch, make_settings):
    """Runs migrations/env.py without a database, printing SQL instead."""
    monkeypatch.setattr("app.core.config.get_settings", make_settings)
    output = io.StringIO()
    command.upgrade(Config(ALEMBIC_INI, output_buffer=output), "head", sql=True)
    sql = output.getvalue()
    assert "CREATE TABLE files" in sql and "CREATE TABLE jobs" in sql and "JSONB" in sql
    assert "sentinel" not in sql


def test_migrations_match_models_and_can_be_undone():
    """Uses SQLite, so PostgreSQL-only differences are left to the integration tests."""
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        run_migration(connection, "upgrade")
        context = MigrationContext.configure(connection)
        assert compare_metadata(context, Base.metadata) == []
        run_migration(connection, "downgrade")
        assert inspect(connection).get_table_names() == []
    engine.dispose()
