"""Application errors and the central exception handlers."""

import logging
from http import HTTPStatus

import redis.exceptions
import sqlalchemy.exc
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.logging import describe_exception
from app.core.responses import ErrorDetail, error_response
from app.storage.base import StorageError, StorageFullError

logger = logging.getLogger(__name__)

# Python 3.13 renamed these HTTPStatus members; clients need the same code on every version.
_STABLE_CODES = {413: "content_too_large", 422: "unprocessable_content"}

# A field's name can come from the request. Without limits, a small request with many or long names
# would get an answer several times its size.
_MAX_DETAILS = 20
_MAX_FIELD_LENGTH = 64


class AppError(Exception):
    """An expected failure whose code and message are safe to show to clients."""

    def __init__(
        self, status_code: int, code: str, message: str, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers


def _app_error(_: Request, exc: AppError) -> JSONResponse:
    return error_response(exc.status_code, exc.code, exc.message, headers=exc.headers)


def _http_error(_: Request, exc: HTTPException) -> JSONResponse:
    try:
        status = HTTPStatus(exc.status_code)
        code = _STABLE_CODES.get(exc.status_code, status.name.lower())
        phrase = status.phrase
    except ValueError:
        code, phrase = "http_error", "Request failed"
    # Server-side details stay private; client errors may explain themselves.
    message = exc.detail if exc.status_code < 500 and isinstance(exc.detail, str) else phrase
    headers = dict(exc.headers) if exc.headers else None
    return error_response(exc.status_code, code, message, headers=headers)


def _field_name(location: tuple[int | str, ...]) -> str:
    name = ".".join(str(part) for part in location)
    return name if len(name) <= _MAX_FIELD_LENGTH else name[: _MAX_FIELD_LENGTH - 3] + "..."


def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    # Rejected input is deliberately not echoed back.
    details = [
        ErrorDetail(field=_field_name(error["loc"]), message=error["msg"])
        for error in exc.errors()[:_MAX_DETAILS]
    ]
    return error_response(422, "validation_error", "Request validation failed", details=details)


def _database_unavailable(_: Request, exc: Exception) -> JSONResponse:
    logger.error("Database unavailable", extra={"fields": describe_exception(exc)})
    return error_response(503, "database_unavailable", "The database is temporarily unavailable")


def _redis_unavailable(_: Request, exc: Exception) -> JSONResponse:
    logger.error("Redis unavailable", extra={"fields": describe_exception(exc)})
    return error_response(503, "redis_unavailable", "Redis is temporarily unavailable")


def _storage_unavailable(_: Request, exc: Exception) -> JSONResponse:
    logger.error("Storage unavailable", extra={"fields": describe_exception(exc)})
    return error_response(503, "storage_unavailable", "File storage is temporarily unavailable")


def _storage_full(_: Request, exc: Exception) -> JSONResponse:
    logger.error("Storage full", extra={"fields": describe_exception(exc)})
    return error_response(
        503,
        "storage_full",
        "The service is storing too many files right now. Please try again in a few minutes",
        headers={"Retry-After": "300"},
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Handle expected errors. Anything else is caught by ErrorBoundaryMiddleware."""
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StorageFullError, _storage_full)
    app.add_exception_handler(StorageError, _storage_unavailable)
    for database_error in (
        sqlalchemy.exc.OperationalError,
        sqlalchemy.exc.InterfaceError,
        sqlalchemy.exc.TimeoutError,
    ):
        app.add_exception_handler(database_error, _database_unavailable)
    for redis_error in (redis.exceptions.ConnectionError, redis.exceptions.TimeoutError):
        app.add_exception_handler(redis_error, _redis_unavailable)
