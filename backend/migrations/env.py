"""Alembic environment. Uses the same validated settings as the API."""

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db import models  # noqa: F401  (registers the tables on Base.metadata)
from app.db.base import Base

target_metadata = Base.metadata

settings = get_settings()
configure_logging(settings)
database_url = settings.database_url.get_secret_value()


def run_offline() -> None:
    """Print SQL instead of running it (alembic upgrade head --sql)."""
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    # No statement timeout: migrations may legitimately run longer than API queries.
    engine = create_engine(
        database_url,
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={
            "connect_timeout": settings.db_connect_timeout_seconds,
            "application_name": "toolnest-migrations",
        },
    )
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
