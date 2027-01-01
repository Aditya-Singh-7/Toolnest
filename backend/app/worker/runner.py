"""Execute one job: load the input, run the tool, store the output, record the result."""

import logging
import shutil
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import describe_exception
from app.db.models import StoredFile, utcnow
from app.db.session import Database
from app.files.validation import FILE_TYPES, safe_name
from app.services import jobs
from app.services.failures import FAILURE_MESSAGES
from app.services.quota import check_room, results_fit
from app.storage.base import CHUNK_SIZE, SETTLE_SECONDS, ObjectMissingError, Storage, new_key
from app.tools.base import ToolError
from app.tools.registry import TOOLS
from app.worker.queue import Queue
from app.worker.sandbox import Cancelled, run_tool

logger = logging.getLogger(__name__)

WORK_PREFIX = "job-"


class _Stopwatch:
    def __init__(self, fields: dict[str, object]) -> None:
        self._fields = fields
        self._last = time.perf_counter()

    def lap(self, name: str) -> None:
        now = time.perf_counter()
        self._fields[name] = self._fields.get(name, 0) + round((now - self._last) * 1000)
        self._last = now


class JobRunner:
    def __init__(
        self, settings: Settings, database: Database, storage: Storage, queue: Queue
    ) -> None:
        self._settings = settings
        self._database = database
        self._storage = storage
        self._queue = queue

    def run(self, job_id: str) -> None:
        """Run a job if it is still queued. Safe to call twice for the same job."""
        with self._database.transaction() as session:
            claimed = jobs.claim_job(session, UUID(job_id))
        if claimed is None:
            logger.info("Job skipped", extra={"fields": {"job_id": job_id}})
            return

        fields: dict[str, object] = {
            "job_id": job_id,
            "tool": claimed.tool,
            "attempt": claimed.attempt + 1,
        }
        logger.info("Job started", extra={"fields": fields | {"waited_ms": claimed.waited_ms}})
        try:
            completed = self._process(claimed, fields)
        except Cancelled:
            logger.info("Job stopped", extra={"fields": fields})
        except ToolError as exc:
            code = exc.code if exc.code in FAILURE_MESSAGES else "processing_failed"
            self._fail(claimed, code, fields, retry=False)
        except ObjectMissingError:
            self._fail(claimed, "input_missing", fields, retry=False)
        except Exception as exc:
            # Storage, database or local disk trouble: the file itself is not to blame.
            self._fail(claimed, "temporary_failure", fields | describe_exception(exc), retry=True)
        else:
            message = "Job completed" if completed else "Job result discarded"
            logger.info(message, extra={"fields": fields})

    def _fail(
        self, claimed: jobs.ClaimedJob, code: str, fields: dict[str, object], *, retry: bool
    ) -> None:
        with self._database.transaction() as session:
            delay = jobs.fail_job(
                session,
                claimed.id,
                claimed.attempt,
                code,
                max_retries=self._settings.job_max_retries if retry else 0,
            )
        logger.warning(
            "Job failed", extra={"fields": fields | {"error_code": code, "retry_in": delay}}
        )
        if delay is not None:
            self._queue.enqueue(claimed.id, delay)

    def _progress(self, claimed: jobs.ClaimedJob, value: int) -> None:
        with self._database.transaction() as session:
            jobs.set_progress(session, claimed, value)

    def _is_unwanted(self, claimed: jobs.ClaimedJob) -> bool:
        """Whether the job was deleted, or taken over by a newer attempt."""
        try:
            with self._database.transaction() as session:
                return not jobs.is_current(session, claimed)
        except SQLAlchemyError:
            # Not known, so the work goes on. Storing the result checks again.
            return False

    def _process(self, claimed: jobs.ClaimedJob, fields: dict[str, object]) -> bool:
        """Adds the time of each step to fields, for the log."""
        tool = TOOLS.get(claimed.tool)
        if tool is None:
            raise ToolError("processing_failed")
        if claimed.input_provider != self._storage.provider:
            raise ToolError("input_missing")

        self._settings.work_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryDirectory(
            prefix=WORK_PREFIX, dir=self._settings.work_dir, ignore_cleanup_errors=True
        ) as name:
            clock = _Stopwatch(fields)
            # The tool works on a copy, so the stored upload is never modified.
            source, target = Path(name, "input"), Path(name, "output")
            stream = self._storage.open(claimed.input_key)
            try:
                with source.open("wb") as copy:
                    shutil.copyfileobj(stream, copy, CHUNK_SIZE)
            finally:
                stream.close()
            fields["input_bytes"] = source.stat().st_size
            self._check_input(source, claimed.input_type)
            clock.lap("load_ms")
            self._progress(claimed, 30)
            clock.lap("database_ms")

            run_tool(
                self._settings,
                claimed.tool,
                claimed.parameters,
                source,
                target,
                cancelled=lambda: self._is_unwanted(claimed),
            )
            self._check_output(target, tool.output_type)
            clock.lap("process_ms")
            self._progress(claimed, 80)
            clock.lap("database_ms")
            completed = self._store_output(claimed, target)
            clock.lap("store_ms")
            return completed

    def _check_input(self, source: Path, input_type: str) -> None:
        """Uploads that went straight to storage were not read by the API in full."""
        signature = FILE_TYPES[input_type].signature
        with source.open("rb") as content:
            if content.read(len(signature)) != signature:
                raise ToolError("invalid_file")

    def _check_output(self, target: Path, output_type: str) -> None:
        signature = FILE_TYPES[output_type].signature
        try:
            size = target.stat().st_size
            with target.open("rb") as output:
                valid = output.read(len(signature)) == signature
        except FileNotFoundError:
            valid = False
        if not valid:
            raise ToolError("processing_failed")
        if size > self._settings.max_output_bytes:
            raise ToolError("output_too_large")

    def _store_output(self, claimed: jobs.ClaimedJob, target: Path) -> bool:
        tool = TOOLS[claimed.tool]
        file_type = FILE_TYPES[tool.output_type]
        name = safe_name(claimed.input_name, file_type.extension, tool.output_suffix)
        now = utcnow()
        settled = now + timedelta(seconds=SETTLE_SECONDS)
        expires_at = jobs.result_expiry(self._settings, claimed.uploaded_at, now)
        output = StoredFile(
            kind="output",
            original_filename=name,
            safe_filename=name,
            mime_type=file_type.mime_type,
            detected_type=file_type.id,
            size_bytes=target.stat().st_size,
            storage_provider=self._storage.provider,
            storage_key=new_key(file_type.extension),
            created_at=now,
            # If the maximum lifetime ends while it is being saved, cleanup must wait for that.
            expires_at=max(expires_at, settled),
        )
        # Recorded before it is saved, so cleanup can always find it.
        with self._database.transaction() as session:
            if not results_fit(session, claimed.id, output.size_bytes):
                raise ToolError("too_many_results")
            check_room(session, self._settings, self._storage.provider, output.size_bytes)
            session.add(output)
        saved = completed = False
        try:
            with target.open("rb") as content:
                self._storage.save(output.storage_key, content, file_type.mime_type)
            saved = True
            with self._database.transaction() as session:
                completed = jobs.complete_job(session, claimed, output.id, expires_at)
                if completed:
                    self._set_expiry(session, output.id, expires_at)
        finally:
            if not completed:
                # Deleted meanwhile, taken over by a newer attempt, or not saved.
                until = now if saved else utcnow() + timedelta(seconds=SETTLE_SECONDS)
                with self._database.transaction() as session:
                    self._set_expiry(session, output.id, until)
        return completed

    def _set_expiry(self, session: Session, file_id: UUID, expires_at: datetime) -> None:
        session.execute(
            update(StoredFile)
            .where(StoredFile.id == file_id)
            # Active again if saving took so long that cleanup has already been here.
            .values(expires_at=expires_at, deletion_status="active", deleted_at=None)
        )
