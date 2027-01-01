"""Job creation, access and state changes.

Every state change is a conditional UPDATE, so when two processes compete only one succeeds.
retry_count identifies the attempt: a worker that lost its job cannot overwrite a newer attempt.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings
from app.core.errors import AppError
from app.db.models import Job, StoredFile, utcnow
from app.db.session import take_turns
from app.services.access import token_matches
from app.tools.base import Tool, ToolParameters

TRANSITIONS = {
    ("queued", "processing"),
    ("queued", "failed"),  # Expired or deleted before a worker took it.
    ("processing", "completed"),
    ("processing", "failed"),
    ("failed", "queued"),
}
ACTIVE = ("queued", "processing")
# Reasons to look at the service. The others can come from an unusual or hostile file.
SERVICE_FAILURES = ("temporary_failure", "worker_lost", "expired", "input_missing")
RETRY_DELAYS_SECONDS = (10, 30, 90)


@dataclass(frozen=True)
class ClaimedJob:
    """What a worker needs, detached from the database session."""

    id: UUID
    attempt: int
    tool: str
    parameters: dict[str, Any]
    input_key: str
    input_provider: str
    input_name: str
    input_type: str
    uploaded_at: datetime
    # How long the job had been ready before it was taken.
    waited_ms: int = 0


def _not_found(what: str) -> AppError:
    # The same answer for a wrong token and a missing record, so IDs cannot be probed.
    return AppError(404, "not_found", f"{what} not found")


def result_expiry(settings: Settings, uploaded_at: datetime, now: datetime) -> datetime:
    """The usual retention from now, but never past the maximum lifetime of the upload."""
    return min(
        now + timedelta(seconds=settings.file_retention_seconds),
        uploaded_at + timedelta(seconds=settings.file_max_lifetime_seconds),
    )


def create_job(
    session: Session,
    settings: Settings,
    *,
    file_id: UUID,
    token: str,
    tool: Tool,
    parameters: ToolParameters,
) -> tuple[Job, bool]:
    """Create a job, or return the identical live one. The flag is True for a new job."""
    now = utcnow()
    # The row lock serializes requests for one file and keeps cleanup away from it.
    stored = session.scalar(
        select(StoredFile)
        .where(
            StoredFile.id == file_id,
            StoredFile.kind == "input",
            StoredFile.deletion_status == "active",
            StoredFile.expires_at > now,
            StoredFile.pending_upload.is_(False),
        )
        .with_for_update()
    )
    if stored is None or not token_matches(token, stored.access_token_hash):
        raise _not_found("File")
    if stored.detected_type not in tool.input_types:
        raise AppError(422, "unsupported_file_type", "This tool does not accept this file type")

    values = parameters.model_dump(mode="json")
    fingerprint = json.dumps([str(file_id), tool.id, values], sort_keys=True)
    dedupe_key = hashlib.sha256(fingerprint.encode()).hexdigest()
    existing = session.scalar(
        select(Job).where(
            Job.dedupe_key == dedupe_key,
            Job.status != "failed",
            Job.deleted_at.is_(None),
            Job.expires_at > now,
        )
    )
    if existing:
        session.commit()
        return existing, False

    count_active = select(func.count()).select_from(Job).where(Job.status.in_(ACTIVE))
    # Exact even for simultaneous requests, because of the row lock above.
    if (
        session.scalar(count_active.where(Job.input_file_id == file_id))
        >= settings.max_active_jobs_per_file
    ):
        raise AppError(
            429,
            "too_many_active_jobs",
            "This file already has the maximum number of unfinished jobs",
            {"Retry-After": "10"},
        )
    take_turns(session, "jobs")
    active = session.scalar(count_active)
    if active >= settings.max_active_jobs:
        raise AppError(
            503, "queue_full", "The service is busy. Please try again", {"Retry-After": "30"}
        )

    # An expired job that cleanup has not reached yet would still hold the unique key.
    session.execute(
        update(Job)
        .where(Job.dedupe_key == dedupe_key, Job.status != "failed", Job.deleted_at.is_(None))
        .values(deleted_at=now)
    )
    job = Job(
        tool=tool.id,
        parameters=values,
        dedupe_key=dedupe_key,
        input_file_id=stored.id,
        created_at=now,
        queued_at=now,
        ready_at=now,
        # Cleanup spares the upload while a job still needs it, even past its own expiry.
        expires_at=result_expiry(settings, stored.created_at, now),
    )
    session.add(job)
    # Now that it is used, the upload is kept for the usual time, counted from the upload.
    stored.expires_at = max(
        stored.expires_at, stored.created_at + timedelta(seconds=settings.file_retention_seconds)
    )
    session.commit()
    return job, True


def get_job(session: Session, job_id: UUID, token: str) -> Job:
    job = session.scalar(
        select(Job)
        .where(
            Job.id == job_id,
            Job.deleted_at.is_(None),
            # A running job outlives its expiry so that its result can still be collected.
            or_(Job.expires_at > utcnow(), Job.status == "processing"),
        )
        .options(joinedload(Job.input_file), joinedload(Job.output_file))
    )
    if job is None or not token_matches(token, job.input_file.access_token_hash):
        raise _not_found("Job")
    return job


def delete_job(session: Session, job: Job) -> None:
    """Hide the job at once and expire its files, so that cleanup deletes them."""
    now = utcnow()
    session.execute(
        update(Job).where(Job.id == job.id, Job.deleted_at.is_(None)).values(deleted_at=now)
    )
    # A worker that is still running finds its job failed, stops and discards any result.
    for source in ACTIVE:
        transition(session, job.id, source, "failed", error_code="deleted", completed_at=now)
    # Read again, now that the job is locked: a worker may have completed it since it was loaded.
    output_id = session.scalar(select(Job.output_file_id).where(Job.id == job.id))
    file_ids = [output_id] if output_id else []
    shared = session.scalar(
        select(Job.id)
        .where(Job.input_file_id == job.input_file_id, Job.id != job.id, Job.deleted_at.is_(None))
        .limit(1)
    )
    if shared is None:
        file_ids.append(job.input_file_id)
    session.execute(update(StoredFile).where(StoredFile.id.in_(file_ids)).values(expires_at=now))
    session.commit()


def transition(
    session: Session,
    job_id: UUID,
    source: str,
    target: str,
    *conditions: Any,
    **values: Any,
) -> bool:
    """Move a job between states. Returns False if it was no longer in the source state."""
    if (source, target) not in TRANSITIONS:
        raise ValueError(f"Invalid job transition: {source} to {target}")
    result = session.execute(
        update(Job)
        .where(Job.id == job_id, Job.status == source, *conditions)
        .values(status=target, **values)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount == 1


def claim_job(session: Session, job_id: UUID) -> ClaimedJob | None:
    """Take a queued job. Returns None for a duplicate delivery or an expired job."""
    now = utcnow()
    if not transition(
        session,
        job_id,
        "queued",
        "processing",
        Job.expires_at > now,
        Job.deleted_at.is_(None),
        started_at=now,
        progress=10,
        error_code=None,
    ):
        return None
    job = session.get_one(Job, job_id, options=[joinedload(Job.input_file)], populate_existing=True)
    return ClaimedJob(
        id=job.id,
        attempt=job.retry_count,
        tool=job.tool,
        parameters=job.parameters,
        input_key=job.input_file.storage_key,
        input_provider=job.input_file.storage_provider,
        input_name=job.input_file.original_filename,
        input_type=job.input_file.detected_type,
        uploaded_at=job.input_file.created_at,
        waited_ms=int((now - (job.ready_at or job.queued_at)).total_seconds() * 1000),
    )


def count_waiting(session: Session, longer_than_seconds: int = 0) -> int:
    """Jobs that no worker has taken, although they have been ready for this long."""
    ready_before = utcnow() - timedelta(seconds=longer_than_seconds)
    return session.scalar(
        select(func.count())
        .select_from(Job)
        .where(
            Job.status == "queued",
            # Not queued_at alone: cleanup renews it when it sends a job again, which would hide a
            # worker that has stopped. Only jobs from before ready_at existed need it.
            func.coalesce(Job.ready_at, Job.queued_at) <= ready_before,
        )
    )


def count_service_failures(session: Session, within_seconds: int) -> int:
    """Jobs that failed for good although nothing suggests that their file was to blame."""
    return session.scalar(
        select(func.count())
        .select_from(Job)
        .where(
            Job.status == "failed",
            Job.error_code.in_(SERVICE_FAILURES),
            Job.completed_at > utcnow() - timedelta(seconds=within_seconds),
        )
    )


def is_current(session: Session, claimed: ClaimedJob) -> bool:
    """Whether this attempt may still deliver a result."""
    found = select(Job.id).where(
        Job.id == claimed.id, Job.status == "processing", Job.retry_count == claimed.attempt
    )
    return session.scalar(found) is not None


def processing_attempt(session: Session, job_id: UUID) -> int | None:
    """The attempt that is being processed, if there is one."""
    found = select(Job.retry_count).where(Job.id == job_id, Job.status == "processing")
    return session.scalar(found)


def set_progress(session: Session, claimed: ClaimedJob, progress: int) -> None:
    session.execute(
        update(Job)
        .where(
            Job.id == claimed.id,
            Job.status == "processing",
            Job.retry_count == claimed.attempt,
        )
        .values(progress=progress)
    )


def complete_job(
    session: Session, claimed: ClaimedJob, output_id: UUID, expires_at: datetime
) -> bool:
    """Record the result. The job stays available for as long as its output does."""
    return transition(
        session,
        claimed.id,
        "processing",
        "completed",
        Job.retry_count == claimed.attempt,
        output_file_id=output_id,
        expires_at=expires_at,
        progress=100,
        completed_at=utcnow(),
    )


def fail_job(
    session: Session, job_id: UUID, attempt: int, error_code: str, *, max_retries: int = 0
) -> int | None:
    """Fail an attempt, and queue another if any remain.

    Returns the delay in seconds before the next attempt, or None if there is none.
    """
    now = utcnow()
    failed = transition(
        session,
        job_id,
        "processing",
        "failed",
        Job.retry_count == attempt,
        error_code=error_code,
        completed_at=now,
    )
    if not failed or attempt >= max_retries:
        return None
    delay = RETRY_DELAYS_SECONDS[min(attempt, len(RETRY_DELAYS_SECONDS) - 1)]
    due = now + timedelta(seconds=delay)
    transition(
        session,
        job_id,
        "failed",
        "queued",
        retry_count=attempt + 1,
        progress=0,
        started_at=None,
        completed_at=None,
        queued_at=due,
        ready_at=due,
    )
    return delay
