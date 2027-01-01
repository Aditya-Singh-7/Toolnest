"""Liveness and dependency diagnostics."""

import time
from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import (
    DatabaseDep,
    RedisDep,
    SessionDep,
    SettingsDep,
    StorageDep,
    require_health_token,
)
from app.core.errors import AppError
from app.core.responses import ErrorResponse, SuccessResponse
from app.services.heartbeat import seconds_since_cleanup
from app.services.jobs import count_service_failures, count_waiting
from app.services.quota import stored_bytes

router = APIRouter(prefix="/health", tags=["health"])


class Liveness(BaseModel):
    status: Literal["ok"] = "ok"


class DependencyStatus(Liveness):
    latency_ms: float


class CleanupStatus(Liveness):
    seconds_since_success: int


class QueueStatus(Liveness):
    waiting_jobs: int


class UsageStatus(Liveness):
    stored_bytes: int
    percent: int


class FailureStatus(Liveness):
    failed_jobs: int


_diagnostic_options = {
    "dependencies": [Depends(require_health_token)],
    "responses": {401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
}


def _measure(check: Callable[[], object]) -> SuccessResponse[DependencyStatus]:
    started = time.perf_counter()
    check()
    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    return SuccessResponse(data=DependencyStatus(latency_ms=latency_ms))


@router.get("")
async def liveness() -> SuccessResponse[Liveness]:
    """Report that the process is serving requests. Checks no dependencies."""
    return SuccessResponse(data=Liveness())


# Plain functions: FastAPI runs these blocking checks in its thread pool. Connection errors
# become 503 responses in the central exception handlers.
@router.get("/database", **_diagnostic_options)
def database_health(database: DatabaseDep) -> SuccessResponse[DependencyStatus]:
    return _measure(database.ping)


@router.get("/redis", **_diagnostic_options)
def redis_health(redis: RedisDep) -> SuccessResponse[DependencyStatus]:
    if redis is None:
        raise AppError(404, "not_used", "This installation does not use Redis")
    return _measure(redis.ping)


@router.get("/storage", **_diagnostic_options)
def storage_health(storage: StorageDep) -> SuccessResponse[DependencyStatus]:
    """Whether stored files can be reached: the disk, or the R2 bucket and its credentials."""
    return _measure(storage.check)


@router.get("/cleanup", **_diagnostic_options)
def cleanup_health(
    redis: RedisDep, database: DatabaseDep, settings: SettingsDep
) -> SuccessResponse[CleanupStatus]:
    """Fails if expired files are not being deleted. Meant for monitoring."""
    age = seconds_since_cleanup(database if redis is None else redis)
    if age is None or age > settings.cleanup_max_age_seconds:
        raise AppError(503, "cleanup_overdue", "Cleanup has not succeeded recently")
    return SuccessResponse(data=CleanupStatus(seconds_since_success=age))


@router.get("/queue", **_diagnostic_options)
def queue_health(session: SessionDep, settings: SettingsDep) -> SuccessResponse[QueueStatus]:
    """Fails if jobs wait too long: the worker has stopped, hangs or cannot keep up."""
    if count_waiting(session, settings.queue_max_wait_seconds):
        raise AppError(503, "queue_overdue", "Jobs are waiting too long for a worker")
    return SuccessResponse(data=QueueStatus(waiting_jobs=count_waiting(session)))


@router.get("/usage", **_diagnostic_options)
def usage_health(
    session: SessionDep, storage: StorageDep, settings: SettingsDep
) -> SuccessResponse[UsageStatus]:
    """Fails while the stored files take much of the allowed room, before uploads are refused."""
    stored = stored_bytes(session, storage.provider)
    percent = stored * 100 // settings.max_stored_bytes
    if percent >= settings.storage_alert_percent:
        raise AppError(503, "storage_filling_up", f"Stored files take {percent}% of the limit")
    return SuccessResponse(data=UsageStatus(stored_bytes=stored, percent=percent))


@router.get("/failures", **_diagnostic_options)
def failures_health(session: SessionDep, settings: SettingsDep) -> SuccessResponse[FailureStatus]:
    """Fails if many jobs failed within an hour because of the service, not their files."""
    failed = count_service_failures(session, 3600)
    if failed >= settings.failed_jobs_alert:
        raise AppError(503, "jobs_failing", f"{failed} jobs failed within an hour")
    return SuccessResponse(data=FailureStatus(failed_jobs=failed))
