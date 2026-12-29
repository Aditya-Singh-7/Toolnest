"""Liveness and dependency diagnostics."""

import time
from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import DatabaseDep, RedisDep, require_health_token
from app.core.responses import ErrorResponse, SuccessResponse

router = APIRouter(prefix="/health", tags=["health"])


class Liveness(BaseModel):
    status: Literal["ok"] = "ok"


class DependencyStatus(Liveness):
    latency_ms: float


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
    return _measure(redis.ping)
