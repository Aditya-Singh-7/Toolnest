"""Caps on what is stored at one time, which also bound the cost of object storage."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Job, StoredFile
from app.db.session import take_turns
from app.storage.base import StorageFullError

# The results kept for one upload may take this many times its size, plus a fixed amount for small
# files. Without a limit, one upload could fill the storage: every other setting makes a new result.
RESULTS_FACTOR = 2
RESULTS_EXTRA_BYTES = 10 * 1024 * 1024


def stored_bytes(session: Session, provider: str) -> int:
    """Everything not yet deleted, including files that have expired."""
    return session.scalar(
        select(func.coalesce(func.sum(StoredFile.size_bytes), 0)).where(
            StoredFile.storage_provider == provider, StoredFile.deletion_status != "deleted"
        )
    )


def check_room(
    session: Session, settings: Settings, provider: str, size: int, percent: int = 100
) -> None:
    """Raise StorageFullError if size more bytes do not fit into this part of the storage.

    Add the file's record in the same transaction: the check is exact until that ends.
    """
    take_turns(session, "storage")
    if stored_bytes(session, provider) + size > settings.max_stored_bytes * percent // 100:
        raise StorageFullError("The limit for stored files is reached")


def results_fit(session: Session, job_id: UUID, size: int) -> bool:
    """Whether one more result of this size may be kept for the job's upload.

    Jobs of the same upload that finish at the same moment can each pass, so the limit can be
    exceeded by as many results as one file may have unfinished jobs.
    """
    input_id, input_size = session.execute(
        select(StoredFile.id, StoredFile.size_bytes)
        .join(Job, Job.input_file_id == StoredFile.id)
        .where(Job.id == job_id)
    ).one()
    kept = session.scalar(
        select(func.coalesce(func.sum(StoredFile.size_bytes), 0))
        .join(Job, Job.output_file_id == StoredFile.id)
        .where(Job.input_file_id == input_id, StoredFile.deletion_status != "deleted")
    )
    return kept + size <= RESULTS_FACTOR * input_size + RESULTS_EXTRA_BYTES
