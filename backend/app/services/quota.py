"""A cap on everything stored at one time, which also bounds the cost of object storage."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import StoredFile
from app.db.session import take_turns
from app.storage.base import StorageFullError


def check_room(session: Session, settings: Settings, provider: str, size: int) -> None:
    """Raise StorageFullError if size more bytes do not fit.

    Add the file's record in the same transaction: the check is exact until that ends.
    """
    take_turns(session, "storage")
    stored = session.scalar(
        select(func.coalesce(func.sum(StoredFile.size_bytes), 0)).where(
            StoredFile.storage_provider == provider, StoredFile.deletion_status != "deleted"
        )
    )
    if stored + size > settings.max_stored_bytes:
        raise StorageFullError("The limit for stored files is reached")
