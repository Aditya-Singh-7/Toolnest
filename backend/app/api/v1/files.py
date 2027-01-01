"""File uploads."""

from datetime import datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import SessionDep, SettingsDep, StorageDep
from app.core.errors import AppError
from app.core.responses import ErrorResponse, SuccessResponse
from app.middleware.rate_limit import limit_store
from app.services.files import start_upload, store_upload
from app.services.limits import Limits, Refusal

router = APIRouter(prefix="/files", tags=["files"])


class UploadedFile(BaseModel):
    file_id: UUID
    filename: str
    file_type: str
    size_bytes: int
    expires_at: datetime
    # Shown only once. Required to use the file and its jobs.
    access_token: str


@router.post(
    "/upload",
    status_code=201,
    responses={code: {"model": ErrorResponse} for code in (400, 413, 415, 422, 429, 503)},
)
def upload_file(
    file: UploadFile, session: SessionDep, storage: StorageDep, settings: SettingsDep
) -> SuccessResponse[UploadedFile]:
    """Upload one file. Send the returned access token with every later request."""
    if settings.transfer_mode != "direct":
        raise AppError(404, "not_available", "Uploads start at /api/v1/files/uploads")
    stored, token = store_upload(
        session,
        storage,
        settings,
        filename=file.filename,
        content_type=file.content_type,
        content=file.file,
    )
    return SuccessResponse(
        data=UploadedFile(
            file_id=stored.id,
            filename=stored.safe_filename,
            file_type=stored.detected_type,
            size_bytes=stored.size_bytes,
            expires_at=stored.expires_at,
            access_token=token,
        )
    )


class UploadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(max_length=255, examples=["document.pdf"])
    content_type: str = Field(default="application/pdf", max_length=100)
    size_bytes: int = Field(ge=0, le=2**40)


class StartedUpload(UploadedFile):
    # Send the file there with PUT and exactly these headers, before the time given.
    upload_url: str
    upload_headers: dict[str, str]
    upload_expires_at: datetime


@router.post(
    "/uploads",
    status_code=201,
    responses={code: {"model": ErrorResponse} for code in (404, 413, 415, 422, 429, 503)},
)
def begin_upload(
    body: UploadRequest,
    request: Request,
    session: SessionDep,
    storage: StorageDep,
    settings: SettingsDep,
) -> SuccessResponse[StartedUpload]:
    """Get a link for sending one file straight to storage. It is checked with its first job."""
    if settings.transfer_mode != "presigned":
        raise AppError(404, "not_available", "Uploads are sent to /api/v1/files/upload")
    file_id = uuid4()
    limits, store = Limits(settings), limit_store(request.app.state)
    # The bytes stay counted even if the file never arrives: that is not known here.
    place = limits.begin_upload(store, request.state.visitor, body.size_bytes, file_id.hex)
    if isinstance(place, Refusal):
        raise AppError(place.status, place.code, place.message, {"Retry-After": str(place.wait)})
    try:
        stored, token, link = start_upload(
            session,
            storage,
            settings,
            file_id=file_id,
            filename=body.filename,
            content_type=body.content_type,
            size=body.size_bytes,
        )
    except Exception:
        store.end(place, 0)
        raise
    return SuccessResponse(
        data=StartedUpload(
            file_id=stored.id,
            filename=stored.safe_filename,
            file_type=stored.detected_type,
            size_bytes=stored.size_bytes,
            expires_at=stored.expires_at,
            access_token=token,
            upload_url=link.url,
            upload_headers=link.headers,
            upload_expires_at=stored.upload_link_expires_at,
        )
    )
