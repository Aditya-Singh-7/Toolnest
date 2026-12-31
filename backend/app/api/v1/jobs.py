"""Processing jobs."""

from collections.abc import Iterator
from datetime import datetime
from typing import Any, BinaryIO, Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.api.deps import AccessTokenDep, QueueDep, SessionDep, SettingsDep, StorageDep
from app.core.errors import AppError
from app.core.responses import ErrorResponse, SuccessResponse
from app.db.models import Job
from app.services import jobs
from app.services.failures import FAILURE_MESSAGES
from app.storage.base import CHUNK_SIZE, ObjectMissingError
from app.tools.registry import TOOLS

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": ErrorResponse} for code in codes}


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_id: UUID
    tool: str = Field(max_length=50, examples=["rotate-pdf"])
    parameters: dict[str, Any] = Field(default={}, examples=[{"angle": 90, "pages": "1-3, 5"}])


class JobError(BaseModel):
    code: str
    message: str


class JobStatus(BaseModel):
    job_id: UUID
    tool: str
    status: Literal["queued", "processing", "completed", "failed"]
    progress: int
    input_size_bytes: int
    # Known once the job has completed.
    output_size_bytes: int | None
    created_at: datetime
    completed_at: datetime | None
    expires_at: datetime
    error: JobError | None


def _describe(job: Job) -> SuccessResponse[JobStatus]:
    error = None
    if job.status == "failed":
        message = FAILURE_MESSAGES.get(job.error_code, FAILURE_MESSAGES["processing_failed"])
        error = JobError(code=job.error_code, message=message)
    return SuccessResponse(
        data=JobStatus(
            job_id=job.id,
            tool=job.tool,
            status=job.status,
            progress=job.progress,
            input_size_bytes=job.input_file.size_bytes,
            output_size_bytes=job.output_file.size_bytes if job.output_file else None,
            created_at=job.created_at,
            completed_at=job.completed_at,
            expires_at=job.expires_at,
            error=error,
        )
    )


@router.post(
    "",
    status_code=202,
    responses={
        200: {"model": SuccessResponse[JobStatus], "description": "The job already exists"},
        **_errors(400, 401, 404, 413, 422, 429, 503),
    },
)
def create_job(
    request: JobRequest,
    response: Response,
    token: AccessTokenDep,
    session: SessionDep,
    settings: SettingsDep,
    queue: QueueDep,
) -> SuccessResponse[JobStatus]:
    """Queue a job. Repeating a request returns the existing job with status 200."""
    tool = TOOLS.get(request.tool)
    if tool is None:
        raise AppError(422, "unsupported_tool", "This tool is not available")
    try:
        parameters = tool.parameters.model_validate(request.parameters)
    except ValidationError as exc:
        raise RequestValidationError(
            [error | {"loc": ("body", "parameters", *error["loc"])} for error in exc.errors()]
        ) from None
    job, created = jobs.create_job(
        session, settings, file_id=request.file_id, token=token, tool=tool, parameters=parameters
    )
    if created:
        # If Redis is down the job stays queued, and cleanup sends it later.
        queue.enqueue(job.id)
    else:
        response.status_code = 200
    return _describe(job)


@router.get("/{job_id}", responses=_errors(401, 404, 422, 429))
def get_job(job_id: UUID, token: AccessTokenDep, session: SessionDep) -> SuccessResponse[JobStatus]:
    return _describe(jobs.get_job(session, job_id, token))


def _stream(content: BinaryIO) -> Iterator[bytes]:
    try:
        while chunk := content.read(CHUNK_SIZE):
            yield chunk
    finally:
        content.close()


@router.get(
    "/{job_id}/download",
    response_class=StreamingResponse,
    responses={
        200: {"content": {"application/pdf": {}}},
        **_errors(401, 404, 409, 410, 422, 429, 503),
    },
)
def download_output(
    job_id: UUID, token: AccessTokenDep, session: SessionDep, storage: StorageDep
) -> StreamingResponse:
    job = jobs.get_job(session, job_id, token)
    if job.status != "completed":
        raise AppError(409, "job_not_completed", "This job has no result to download")
    output = job.output_file
    gone = AppError(410, "output_unavailable", "The result is no longer available")
    if output.deletion_status != "active" or output.storage_provider != storage.provider:
        raise gone
    # Return the connection to the pool: a slow download must not hold it.
    session.close()
    try:
        content = storage.open(output.storage_key)
    except ObjectMissingError:
        raise gone from None
    fallback = output.safe_filename.encode("ascii", "replace").decode().replace("?", "_")
    return StreamingResponse(
        _stream(content),
        media_type=output.mime_type,
        headers={
            "Content-Length": str(output.size_bytes),
            # Always saved, never displayed: the content came from a user.
            "Content-Disposition": f'attachment; filename="{fallback}"; '
            f"filename*=UTF-8''{quote(output.safe_filename, safe='')}",
        },
    )


@router.delete("/{job_id}", status_code=204, responses=_errors(401, 404, 422, 429))
def delete_job(job_id: UUID, token: AccessTokenDep, session: SessionDep) -> None:
    """Remove access to the job immediately. The next cleanup run deletes its files."""
    jobs.delete_job(session, jobs.get_job(session, job_id, token))
