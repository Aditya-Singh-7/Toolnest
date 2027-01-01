"""The worker as a private web service: ``uvicorn app.worker.http:create_app --factory``.

Cloud Tasks asks it to run one job per request, and Cloud Scheduler to clean up. The jobs run with
the same code as in the worker of the VPS version.

Any answer but 2xx makes Cloud Tasks ask again later. A failed job is not such a case: its retries
are kept with its database record.
"""

import logging
import os
import signal
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, Request
from pydantic import BaseModel, ConfigDict

from app.core.config import ConfigurationError, Settings, get_settings
from app.core.errors import AppError, register_exception_handlers
from app.core.logging import configure_logging
from app.db.session import Database
from app.middleware.request_context import RequestContextMiddleware
from app.middleware.safeguards import BodySizeLimitMiddleware, ErrorBoundaryMiddleware
from app.services import jobs
from app.services.cleanup import STORAGE_ALLOWANCE_SECONDS, Cleaner
from app.services.heartbeat import record_cleanup
from app.storage.factory import create_storage
from app.worker import sandbox
from app.worker.__main__ import check_isolation
from app.worker.auth import CallerCheck
from app.worker.cloud_tasks import DISPATCH_SECONDS, RUN_JOB_PATH
from app.worker.queue import create_queue
from app.worker.runner import JobRunner

logger = logging.getLogger("app.worker")


class RunJob(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: UUID


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    for name in ("queue", "database"):
        getattr(app.state, name).close()


def _replace_instance() -> None:
    logger.warning("A sandbox was stopped by force, so this instance is replaced")
    os.kill(os.getpid(), signal.SIGTERM)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)
    if settings.queue_provider != "cloud_tasks":
        raise ConfigurationError("This service needs QUEUE_PROVIDER=cloud_tasks")
    check_isolation(settings)
    app = FastAPI(
        title="ToolNest worker",
        lifespan=_lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False},
    )
    app.state.database = database = Database(settings)
    app.state.queue = queue = create_queue(settings)
    app.state.storage = storage = create_storage(settings)
    runner = JobRunner(settings, database, storage, queue)
    cleaner = Cleaner(settings, database, storage, queue)
    app.state.check_caller = CallerCheck(
        settings.worker_url, behind_cloud_run="K_SERVICE" in os.environ
    )
    # Cloud Run sends no more than this either. Here it also protects files: a Cloud Run sandbox can
    # read those of another job.
    places = threading.BoundedSemaphore(settings.worker_threads)
    interrupted_after = settings.job_timeout_seconds + STORAGE_ALLOWANCE_SECONDS

    app.add_middleware(BodySizeLimitMiddleware, max_bytes=10_000)
    app.add_middleware(
        ErrorBoundaryMiddleware,
        timeout_seconds=DISPATCH_SECONDS - 5,
        response_timeout_seconds=10,
    )
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post(RUN_JOB_PATH, status_code=204)
    def run_job(body: RunJob, request: Request) -> None:
        app.state.check_caller(request, settings.tasks_service_account)
        if not places.acquire(blocking=False):
            raise AppError(503, "worker_busy", "Another job is running", {"Retry-After": "5"})
        try:
            runner.run(str(body.job_id))
        finally:
            if sandbox.must_replace_process.is_set():
                # Keeps its place, so no other job starts here. This request is still answered.
                _replace_instance()
            else:
                places.release()
        # Sent again although it is being processed: its worker may have died. Cloud Tasks asks
        # until the job has ended, or has taken so long that it can be given to this worker.
        with database.transaction() as session:
            attempt = jobs.processing_attempt(session, body.job_id)
        if attempt is not None:
            if not cleaner.recover(body.job_id, interrupted_after):
                raise AppError(503, "job_running", "The job is being processed")

    @app.post("/internal/cleanup")
    def clean_up(request: Request) -> dict[str, int]:
        app.state.check_caller(request, settings.scheduler_service_account)
        result = cleaner.run()
        if not result.succeeded:
            raise AppError(500, "cleanup_failed", "Not everything could be cleaned up")
        record_cleanup(database)
        return vars(result)

    return app
