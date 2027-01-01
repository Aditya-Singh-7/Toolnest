"""Recover interrupted jobs and delete expired files. Safe to repeat or run twice at once."""

import logging
import shutil
import time
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, delete, exists, func, or_, select, update

from app.core.config import Settings
from app.core.logging import describe_exception
from app.db.models import Job, StoredFile, utcnow
from app.db.session import Database
from app.services import jobs
from app.services.limits import purge_counters
from app.storage.base import SETTLE_SECONDS, Storage
from app.worker.queue import Queue
from app.worker.runner import WORK_PREFIX

logger = logging.getLogger(__name__)

BATCH = 500
# Time beyond the processing limit for loading the input and storing the output.
STORAGE_ALLOWANCE_SECONDS = 180
# Longest time for deleting files in one run. While storage hangs, a single deletion can take 90
# seconds, and jobs must still be recovered.
DELETION_SECONDS = 120
# How long a job may wait before its message is presumed lost and sent again.
REQUEUE_AFTER_SECONDS = 300


@dataclass
class CleanupResult:
    jobs_recovered: int = 0
    jobs_requeued: int = 0
    jobs_expired: int = 0
    files_deleted: int = 0
    files_failed: int = 0
    files_unreachable: int = 0
    records_purged: int = 0
    steps_failed: int = 0

    @property
    def succeeded(self) -> bool:
        return not (self.steps_failed or self.files_failed or self.files_unreachable)


class Cleaner:
    def __init__(
        self, settings: Settings, database: Database, storage: Storage, queue: Queue
    ) -> None:
        self._settings = settings
        self._database = database
        self._storage = storage
        self._queue = queue

    def run(self) -> CleanupResult:
        result = CleanupResult()
        # Independent, so that trouble in one does not keep files from being deleted.
        for step in (
            self._recover_interrupted,
            self._expire_waiting,
            self._requeue_waiting,
            self._delete_files,
            self._report_unreachable,
            self._purge_records,
            self._purge_counters,
            self._remove_work_directories,
        ):
            try:
                step(result)
            except Exception as exc:
                result.steps_failed += 1
                logger.error(
                    "A cleanup step failed",
                    extra={"fields": {"step": step.__name__, **describe_exception(exc)}},
                )
        logger.info("Cleanup finished", extra={"fields": vars(result)})
        return result

    def _recover_interrupted(self, result: CleanupResult) -> None:
        """Retry jobs whose worker died."""
        limit = self._settings.job_timeout_seconds + STORAGE_ALLOWANCE_SECONDS
        result.jobs_recovered += self._recover(limit)

    def recover(self, job_id: UUID, limit: int) -> bool:
        """Retry this job if its worker must have died. Returns False if it may still run."""
        return self._recover(limit, Job.id == job_id) == 1

    def _recover(self, limit: int, *conditions: ColumnElement[bool]) -> int:
        with self._database.transaction() as session:
            interrupted = session.execute(
                select(Job.id, Job.retry_count)
                .where(
                    Job.status == "processing",
                    Job.started_at < utcnow() - timedelta(seconds=limit),
                    *conditions,
                )
                .limit(BATCH)
            ).all()
        for job_id, attempt in interrupted:
            with self._database.transaction() as session:
                delay = jobs.fail_job(
                    session,
                    job_id,
                    attempt,
                    "worker_lost",
                    max_retries=self._settings.job_max_retries,
                )
            if delay is not None:
                self._queue.enqueue(job_id, delay)
        return len(interrupted)

    def _expire_waiting(self, result: CleanupResult) -> None:
        now = utcnow()
        with self._database.transaction() as session:
            for job_id in session.scalars(
                select(Job.id).where(Job.status == "queued", Job.expires_at <= now).limit(BATCH)
            ).all():
                result.jobs_expired += jobs.transition(
                    session, job_id, "queued", "failed", error_code="expired", completed_at=now
                )

    def _requeue_waiting(self, result: CleanupResult) -> None:
        """Send jobs again whose message never reached Redis or was lost with it."""
        now = utcnow()
        cutoff = now - timedelta(seconds=REQUEUE_AFTER_SECONDS)
        overdue = (Job.status == "queued", Job.queued_at < cutoff)
        with self._database.transaction() as session:
            waiting = session.scalars(select(Job.id).where(*overdue).limit(BATCH)).all()
        for job_id in waiting:
            # A second message is harmless, because only one worker can claim the job.
            if not self._queue.enqueue(job_id):
                break
            with self._database.transaction() as session:
                session.execute(update(Job).where(Job.id == job_id, *overdue).values(queued_at=now))
            result.jobs_requeued += 1

    def _delete_files(self, result: CleanupResult) -> None:
        in_use = exists().where(
            Job.status.in_(jobs.ACTIVE),
            or_(Job.input_file_id == StoredFile.id, Job.output_file_id == StoredFile.id),
        )
        expired = (
            StoredFile.deletion_status == "active",
            StoredFile.expires_at <= utcnow(),
            StoredFile.storage_provider == self._storage.provider,
            # While its link works, the browser could write the object again after it was deleted.
            or_(
                StoredFile.upload_link_expires_at.is_(None),
                StoredFile.upload_link_expires_at <= utcnow() - timedelta(seconds=SETTLE_SECONDS),
            ),
            ~in_use,
        )
        with self._database.transaction() as session:
            # Locked before they are checked again below, so that a job created at the last moment
            # is noticed. Files that a request holds right now are left for the next run.
            chosen = (
                select(StoredFile.id)
                .where(*expired)
                .limit(BATCH)
                .with_for_update(of=StoredFile, skip_locked=True)
            )
            ids = session.scalars(chosen).all()
            # Marked first: from here on no new job can use the file, and a crash is resumed.
            session.execute(
                update(StoredFile)
                .where(StoredFile.id.in_(ids), *expired)
                .values(deletion_status="deleting")
                .execution_options(synchronize_session=False)
            )
        with self._database.transaction() as session:
            pending = session.execute(
                select(StoredFile.id, StoredFile.storage_key)
                .where(
                    StoredFile.deletion_status == "deleting",
                    StoredFile.storage_provider == self._storage.provider,
                )
                .limit(BATCH)
            ).all()
        deadline = time.monotonic() + DELETION_SECONDS
        for file_id, key in pending:
            if time.monotonic() > deadline:
                logger.warning("Deleting files takes long; the rest follows in the next run")
                break
            try:
                self._storage.delete(key)
            except Exception as exc:
                # Whatever it is, the other files must still go.
                result.files_failed += 1
                logger.error(
                    "Could not delete a file; it will be tried again",
                    extra={"fields": {"file_id": str(file_id), **describe_exception(exc)}},
                )
                continue
            with self._database.transaction() as session:
                session.execute(
                    update(StoredFile)
                    # Unless a slow worker has just saved the object after all.
                    .where(StoredFile.id == file_id, StoredFile.deletion_status == "deleting")
                    .values(
                        deletion_status="deleted",
                        deleted_at=utcnow(),
                        # Names can be personal, so they go with the file.
                        original_filename="",
                        safe_filename="",
                    )
                )
            result.files_deleted += 1

    def _report_unreachable(self, result: CleanupResult) -> None:
        """Notice files that outlive their expiry because STORAGE_PROVIDER was changed."""
        with self._database.transaction() as session:
            result.files_unreachable = session.scalar(
                select(func.count())
                .select_from(StoredFile)
                .where(
                    StoredFile.deletion_status != "deleted",
                    StoredFile.expires_at <= utcnow(),
                    StoredFile.storage_provider != self._storage.provider,
                )
            )
        if result.files_unreachable:
            logger.error(
                "Expired files are in storage that is no longer configured",
                extra={"fields": {"files": result.files_unreachable}},
            )

    def _purge_records(self, result: CleanupResult) -> None:
        cutoff = utcnow() - timedelta(seconds=self._settings.metadata_retention_seconds)
        with self._database.transaction() as session:
            result.records_purged += session.execute(
                delete(Job)
                .where(Job.expires_at < cutoff, Job.status.not_in(jobs.ACTIVE))
                .execution_options(synchronize_session=False)
            ).rowcount
            referenced = exists().where(
                or_(Job.input_file_id == StoredFile.id, Job.output_file_id == StoredFile.id)
            )
            result.records_purged += session.execute(
                delete(StoredFile)
                .where(
                    StoredFile.deletion_status == "deleted",
                    StoredFile.deleted_at < cutoff,
                    ~referenced,
                )
                .execution_options(synchronize_session=False)
            ).rowcount

    def _purge_counters(self, _: CleanupResult) -> None:
        with self._database.transaction() as session:
            purge_counters(session)

    def _remove_work_directories(self, _: CleanupResult) -> None:
        """Remove scratch directories left by workers that were killed."""
        oldest = time.time() - 2 * (self._settings.job_timeout_seconds + STORAGE_ALLOWANCE_SECONDS)
        for path in self._settings.work_dir.glob(f"{WORK_PREFIX}*"):
            try:
                if path.is_dir() and path.stat().st_mtime < oldest:
                    shutil.rmtree(path)
            except OSError as exc:
                logger.warning(
                    "Could not remove a work directory", extra={"fields": describe_exception(exc)}
                )
