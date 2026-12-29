"""Application entry point: ``uvicorn app.main:create_app --factory``."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.deps import ACCESS_TOKEN_HEADER
from app.api.v1.router import router as v1_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.db.session import Database
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.request_context import REQUEST_ID_HEADER, RequestContextMiddleware
from app.middleware.safeguards import (
    BodySizeLimitMiddleware,
    ConcurrencyLimitMiddleware,
    ErrorBoundaryMiddleware,
)
from app.redis.client import create_redis_client
from app.storage.factory import create_storage
from app.worker.queue import JobQueue, create_broker

logger = logging.getLogger(__name__)

UPLOAD_PATH = "/api/v1/files/upload"
JOBS_PATH = "/api/v1/jobs"
LIVENESS_PATH = "/api/v1/health"
# Room for the multipart headers around the file. The file itself is measured separately.
MULTIPART_OVERHEAD_BYTES = 65_536


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    logger.info(
        "Application started", extra={"fields": {"environment": app.state.settings.environment}}
    )
    try:
        yield
    finally:
        for name in ("database", "redis", "queue"):
            try:
                getattr(app.state, name).close()
            except Exception as exc:
                logger.error("Failed to close %s", name, exc_info=exc)
        logger.info("Application stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)
    show_docs = not settings.is_production

    app = FastAPI(
        title="ToolNest API",
        version="0.1.0",
        lifespan=_lifespan,
        docs_url="/docs" if show_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if show_docs else None,
        redirect_slashes=False,
        form_limits={"max_files": 1, "max_fields": 5},
        # FastAPI can otherwise export stack traces when OpenTelemetry variables are set.
        telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False},
    )
    app.state.settings = settings
    app.state.database = Database(settings)
    app.state.redis = create_redis_client(settings)
    app.state.queue = JobQueue(create_broker(settings))
    app.state.storage = create_storage(settings)

    # The last middleware added runs first. CORS sits outside the safeguards so that browsers
    # can read their error responses too.
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_bytes=settings.max_request_body_bytes,
        path_limits={UPLOAD_PATH: settings.max_upload_bytes + MULTIPART_OVERHEAD_BYTES},
    )
    app.add_middleware(
        ConcurrencyLimitMiddleware, path=UPLOAD_PATH, max_concurrent=settings.max_concurrent_uploads
    )
    app.add_middleware(
        RateLimitMiddleware,
        settings=settings,
        upload_path=UPLOAD_PATH,
        jobs_path=JOBS_PATH,
        exempt=LIVENESS_PATH,
    )
    app.add_middleware(
        ErrorBoundaryMiddleware,
        timeout_seconds=settings.request_timeout_seconds,
        response_timeout_seconds=settings.download_timeout_seconds,
        path_timeouts={UPLOAD_PATH: settings.upload_timeout_seconds},
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type", REQUEST_ID_HEADER, ACCESS_TOKEN_HEADER],
        allow_credentials=False,
        expose_headers=[REQUEST_ID_HEADER, "Content-Disposition", "Retry-After"],
    )
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)
    app.include_router(v1_router)
    return app
