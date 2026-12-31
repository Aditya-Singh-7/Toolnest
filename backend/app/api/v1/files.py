"""File uploads."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, UploadFile
from pydantic import BaseModel

from app.api.deps import SessionDep, SettingsDep, StorageDep
from app.core.responses import ErrorResponse, SuccessResponse
from app.services.files import store_upload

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
