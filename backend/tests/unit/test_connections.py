"""Client construction and lifecycle. Nothing here opens a network connection."""

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.db.session import Database
from app.redis.client import create_redis_client


def test_database_applies_settings(make_settings, monkeypatch):
    create_engine = MagicMock()
    monkeypatch.setattr("app.db.session.create_engine", create_engine)
    Database(make_settings(db_pool_size=7, db_statement_timeout_ms=1234))
    options = create_engine.call_args.kwargs
    assert options["pool_size"] == 7
    assert options["pool_pre_ping"] is True and options["hide_parameters"] is True
    assert options["connect_args"]["connect_timeout"] == 3
    assert "statement_timeout=1234" in options["connect_args"]["options"]


def test_session_rolls_back_and_closes_on_error(make_settings):
    database = Database(make_settings())
    session = MagicMock()
    session.__enter__.return_value = session
    session.__exit__.return_value = False
    database._session_factory = MagicMock(return_value=session)

    generator = database.session()
    assert next(generator) is session
    with pytest.raises(RuntimeError):
        generator.throw(RuntimeError())
    session.rollback.assert_called_once()
    session.__exit__.assert_called_once()
    database.close()


def test_redis_applies_timeouts(make_settings):
    client = create_redis_client(make_settings(redis_timeout_seconds=1.5))
    options = client.connection_pool.connection_kwargs
    assert options["socket_timeout"] == options["socket_connect_timeout"] == 1.5
    client.close()


def test_shutdown_closes_both_clients_even_if_one_fails(app):
    app.state.database.close.side_effect = RuntimeError
    with TestClient(app):
        pass
    app.state.database.close.assert_called_once()
    app.state.redis.close.assert_called_once()
