"""Store validated uploads."""

import logging
from datetime import timedelta
from typing import BinaryIO

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import describe_exception
from app.db.models import StoredFile, utcnow
from app.files.validation import display_name, safe_name, validate_upload
from app.services.access import new_token
from app.services.quota import check_room
from app.storage.base import SETTLE_SECONDS, Storage, StorageError, new_key

logger = logging.getLogger(__name__)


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
    token, token_hash = new_token()
    now = utcnow()
    stored = StoredFile(
        kind="input",
        original_filename=display_name(filename or ""),
        safe_filename=safe_name(filename or "", file_type.extension),
        mime_type=file_type.mime_type,
        detected_type=file_type.id,
        size_bytes=size,
        storage_provider=storage.provider,
        storage_key=new_key(file_type.extension),
        access_token_hash=token_hash,
        created_at=now,
        # Short, because most uploads are used at once. The first job extends it.
        expires_at=now
        + timedelta(seconds=min(settings.unused_upload_seconds, settings.file_retention_seconds)),
    )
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
