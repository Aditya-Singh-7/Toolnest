"""Store validated uploads."""

import logging
from datetime import timedelta
from typing import BinaryIO
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import describe_exception
from app.db.models import StoredFile, utcnow
from app.files.validation import (
    ENDING_BYTES,
    FILE_TYPES,
    FileType,
    check_ending,
    check_size,
    display_name,
    identify,
    safe_name,
    validate_upload,
)
from app.services.access import new_token, token_matches
from app.services.quota import check_room
from app.storage.base import (
    SETTLE_SECONDS,
    DirectStorage,
    Link,
    ObjectMissingError,
    Storage,
    StorageError,
    new_key,
)

logger = logging.getLogger(__name__)


def _new_upload(
    settings: Settings, provider: str, filename: str | None, file_type: FileType, size: int
) -> tuple[StoredFile, str]:
    """The record of an upload, and its access token."""
    token, token_hash = new_token()
    now = utcnow()
    stored = StoredFile(
        kind="input",
        original_filename=display_name(filename or ""),
        safe_filename=safe_name(filename or "", file_type.extension),
        mime_type=file_type.mime_type,
        detected_type=file_type.id,
        size_bytes=size,
        storage_provider=provider,
        storage_key=new_key(file_type.extension),
        access_token_hash=token_hash,
        created_at=now,
        # Short, because most uploads are used at once. The first job extends it.
        expires_at=now
        + timedelta(seconds=min(settings.unused_upload_seconds, settings.file_retention_seconds)),
    )
    return stored, token


def start_upload(
    session: Session,
    storage: DirectStorage,
    settings: Settings,
    *,
    file_id: UUID,
    filename: str | None,
    content_type: str | None,
    size: int,
) -> tuple[StoredFile, str, Link]:
    """Let a browser send a file straight to storage. It is checked when a job wants to use it."""
    file_type = identify(filename, content_type)
    check_size(size, settings.max_upload_bytes)
    stored, token = _new_upload(settings, storage.provider, filename, file_type, size)
    stored.id = file_id
    stored.pending_upload = True
    stored.upload_link_expires_at = stored.created_at + timedelta(
        seconds=settings.transfer_link_seconds
    )
    check_room(session, settings, storage.provider, size, settings.upload_storage_percent)
    session.add(stored)
    session.commit()
    link = storage.upload_link(
        stored.storage_key, file_type.mime_type, size, settings.transfer_link_seconds
    )
    return stored, token, link


def finish_upload(session: Session, storage: DirectStorage, file_id: UUID, token: str) -> bool:
    """Check a file that a browser has sent to storage. Returns False if that was done before."""
    stored = session.get(StoredFile, file_id)
    if (
        stored is None
        or not stored.pending_upload
        or stored.deletion_status != "active"
        or not token_matches(token, stored.access_token_hash)
    ):
        # Creating the job gives the right answer to all of these.
        return False
    # Give the connection back: storage may take a while to answer.
    session.commit()
    try:
        size, ending = storage.read_ending(stored.storage_key, ENDING_BYTES)
    except ObjectMissingError:
        raise AppError(409, "upload_incomplete", "The file has not been uploaded yet") from None
    try:
        if size != stored.size_bytes:
            raise AppError(422, "damaged_file", "The file is damaged or incomplete")
        check_ending(FILE_TYPES[stored.detected_type], ending)
    except AppError:
        stored.expires_at = utcnow()
        session.commit()
        raise
    stored.pending_upload = False
    session.commit()
    return True


def store_upload(
    session: Session,
    storage: Storage,
    settings: Settings,
    *,
    filename: str | None,
    content_type: str | None,
    content: BinaryIO,
) -> tuple[StoredFile, str]:
    """Validate and store an upload. Returns the file and its access token."""
    file_type, size = validate_upload(filename, content_type, content, settings.max_upload_bytes)
    stored, token = _new_upload(settings, storage.provider, filename, file_type, size)
    # The record comes first: if we crash while saving, cleanup still knows what to delete.
    check_room(session, settings, storage.provider, size, settings.upload_storage_percent)
    session.add(stored)
    session.commit()
    try:
        storage.save(stored.storage_key, content, file_type.mime_type)
    except StorageError as exc:
        logger.error("Could not store an upload", extra={"fields": describe_exception(exc)})
        # Nobody has the token, so the wait gives no access.
        stored.expires_at = utcnow() + timedelta(seconds=SETTLE_SECONDS)
        session.commit()
        raise
    session.refresh(stored, with_for_update=True)
    if stored.deletion_status != "active":
        # Saving took so long that cleanup has already been here, and knew nothing of the object.
        stored.deletion_status, stored.deleted_at = "active", None
        stored.expires_at = utcnow()
        session.commit()
        raise StorageError("Saving took longer than the upload may be kept")
    session.commit()
    return stored, token
