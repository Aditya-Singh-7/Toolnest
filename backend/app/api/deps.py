"""Shared route dependencies."""

import hmac
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request, Security
from fastapi.security import APIKeyHeader
from redis import Redis
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import Database
from app.storage.base import Storage
from app.worker.queue import Queue

ACCESS_TOKEN_HEADER = "X-Access-Token"  # noqa: S105  (a header name)

_health_token_header = APIKeyHeader(name="X-Health-Token", auto_error=False)
_access_token_header = APIKeyHeader(name=ACCESS_TOKEN_HEADER, auto_error=False)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_database(request: Request) -> Database:
    return request.app.state.database


def get_redis(request: Request) -> Redis | None:
    return request.app.state.redis


def get_session(database: Annotated[Database, Depends(get_database)]) -> Iterator[Session]:
    yield from database.session()


def require_health_token(
    settings: Annotated[Settings, Depends(get_app_settings)],
    token: Annotated[str | None, Security(_health_token_header)],
) -> None:
    expected = settings.health_token.get_secret_value()
    # Compared as bytes, in constant time; compare_digest rejects non-ASCII strings.
    if not hmac.compare_digest((token or "").encode(), expected.encode()):
        raise AppError(
            401,
            "unauthorized",
            "A valid health token is required",
            headers={"WWW-Authenticate": "APIKey"},
        )


def get_storage(request: Request) -> Storage:
    return request.app.state.storage


def get_queue(request: Request) -> Queue:
    return request.app.state.queue


def get_access_token(token: Annotated[str | None, Security(_access_token_header)]) -> str:
    if not token:
        raise AppError(
            401,
            "unauthorized",
            "An access token is required",
            headers={"WWW-Authenticate": "APIKey"},
        )
    return token


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
DatabaseDep = Annotated[Database, Depends(get_database)]
RedisDep = Annotated[Redis | None, Depends(get_redis)]
SessionDep = Annotated[Session, Depends(get_session)]
StorageDep = Annotated[Storage, Depends(get_storage)]
QueueDep = Annotated[Queue, Depends(get_queue)]
AccessTokenDep = Annotated[str, Depends(get_access_token)]
