"""PostgreSQL engine and session management."""

from collections.abc import Iterator
from contextlib import AbstractContextManager

from sqlalchemy import Engine, create_engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings

# Arbitrary numbers that identify the locks.
_LOCKS = {"jobs": 7_401_001, "storage": 7_401_002, "uploads": 7_401_003}


def take_turns(session: Session, name: str) -> None:
    """Let one transaction at a time past this point, until it ends.

    Needed before checking a total that other requests are adding to.
    """
    if session.get_bind().dialect.name == "postgresql":
        session.execute(select(func.pg_advisory_xact_lock(_LOCKS[name])))


class Database:
    """Owns the connection pool. Connections open on first use, so startup needs no database."""

    def __init__(self, settings: Settings, engine: Engine | None = None) -> None:
        self.engine = engine or create_engine(
            settings.database_url.get_secret_value(),
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout_seconds,
            pool_pre_ping=True,
            pool_recycle=1800,
            hide_parameters=True,
            connect_args={
                "connect_timeout": settings.db_connect_timeout_seconds,
                "options": f"-c statement_timeout={settings.db_statement_timeout_ms}",
                "application_name": "toolnest-api",
            },
        )
        self._session_factory = sessionmaker(self.engine, expire_on_commit=False)

    def session(self) -> Iterator[Session]:
        """Yield a session; roll back on error. Callers commit explicitly."""
        with self._session_factory() as session:
            try:
                yield session
            except BaseException:
                session.rollback()
                raise

    def transaction(self) -> AbstractContextManager[Session]:
        """A short transaction for workers: commits on success, rolls back on error."""
        return self._session_factory.begin()

    def ping(self) -> None:
        """Run a trivial query. Raises a SQLAlchemy error if the database is unavailable."""
        with self.engine.connect() as connection:
            connection.execute(text("SELECT 1"))

    def close(self) -> None:
        self.engine.dispose()
