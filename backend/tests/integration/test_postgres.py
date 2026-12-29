import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.core.config import ENV_FILE
from app.db.session import Database

pytestmark = pytest.mark.integration


@pytest.fixture
def database(make_settings, database_url):
    database = Database(make_settings(database_url=database_url, db_statement_timeout_ms=200))
    yield database
    database.close()


def test_diagnostic_endpoint(run_app, database_url, make_settings):
    client = run_app(database_url=database_url)
    token = make_settings().health_token.get_secret_value()
    response = client.get("/api/v1/health/database", headers={"X-Health-Token": token})
    assert response.status_code == 200, response.text


def test_session_rolls_back_uncommitted_work(database):
    sessions = database.session()
    session = next(sessions)
    # Temporary tables vanish with the connection, so nothing is left behind.
    session.execute(text("CREATE TEMPORARY TABLE scratch (id int)"))
    session.commit()
    session.execute(text("INSERT INTO scratch VALUES (1)"))
    with pytest.raises(RuntimeError):
        sessions.throw(RuntimeError())
    with database.engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM scratch")) == 0


def test_statement_timeout_is_enforced(database):
    with database.engine.connect() as connection, pytest.raises(OperationalError):
        connection.execute(text("SELECT pg_sleep(5)"))


def test_migrations_apply_and_match_models(monkeypatch, make_settings, database_url):
    monkeypatch.setattr(
        "app.core.config.get_settings", lambda: make_settings(database_url=database_url)
    )
    config = Config(ENV_FILE.with_name("alembic.ini"))
    command.upgrade(config, "head")
    command.check(config)
