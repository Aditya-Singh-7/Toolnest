"""File and job metadata. File contents live in storage, never in the database."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class StoredFile(Base):
    __tablename__ = "files"
    __table_args__ = (
        CheckConstraint("kind IN ('input', 'output')", name="kind"),
        CheckConstraint("size_bytes >= 0", name="size"),
        CheckConstraint(
            "deletion_status IN ('active', 'deleting', 'deleted')", name="deletion_status"
        ),
        # Input files are reached with a token, so they must have one.
        CheckConstraint("kind <> 'input' OR access_token_hash IS NOT NULL", name="input_token"),
        Index("ix_files_deletion_status_expires_at", "deletion_status", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(String(10))
    # Display only. Never used to build a path or storage key.
    original_filename: Mapped[str] = mapped_column(String(255))
    safe_filename: Mapped[str] = mapped_column(String(150))
    mime_type: Mapped[str] = mapped_column(String(100))
    detected_type: Mapped[str] = mapped_column(String(20))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    storage_provider: Mapped[str] = mapped_column(String(20))
    storage_key: Mapped[str] = mapped_column(String(200), unique=True)
    # SHA-256 of the access token. The token itself is returned once and never stored.
    access_token_hash: Mapped[str | None] = mapped_column(String(64))
    # The browser still has to send the content to storage, so nothing may use the file yet.
    pending_upload: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Until then the browser's link can write the object, so its record must not go before.
    upload_link_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deletion_status: Mapped[str] = mapped_column(String(10), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


_LIVE_JOB = text("status <> 'failed' AND deleted_at IS NULL")


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'processing', 'completed', 'failed')", name="status"),
        CheckConstraint("progress BETWEEN 0 AND 100", name="progress"),
        CheckConstraint("retry_count >= 0", name="retry_count"),
        CheckConstraint(
            "status <> 'completed' OR output_file_id IS NOT NULL", name="completed_has_output"
        ),
        CheckConstraint("status <> 'failed' OR error_code IS NOT NULL", name="failed_has_error"),
        Index("ix_jobs_status_queued_at", "status", "queued_at"),
        # One live job per file, tool and parameters.
        Index(
            "uq_jobs_live_dedupe_key",
            "dedupe_key",
            unique=True,
            postgresql_where=_LIVE_JOB,
            sqlite_where=_LIVE_JOB,
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tool: Mapped[str] = mapped_column(String(50))
    parameters: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    dedupe_key: Mapped[str] = mapped_column(String(64))
    input_file_id: Mapped[UUID] = mapped_column(ForeignKey("files.id"), index=True)
    output_file_id: Mapped[UUID | None] = mapped_column(ForeignKey("files.id"), index=True)
    status: Mapped[str] = mapped_column(String(10), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    # A safe code, never an exception message.
    error_code: Mapped[str | None] = mapped_column(String(50))
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # When the job was last sent to the queue, or is due to be retried.
    queued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # When this attempt could first start. Unlike queued_at, it stays when the job is sent again.
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    input_file: Mapped[StoredFile] = relationship(foreign_keys=[input_file_id])
    output_file: Mapped[StoredFile | None] = relationship(foreign_keys=[output_file_id])


class Counter(Base):
    """Short-lived numbers shared by all API instances, where there is no Redis."""

    __tablename__ = "counters"

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class UploadPlace(Base):
    """One upload in progress, where there is no Redis."""

    __tablename__ = "upload_places"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    # A keyed hash of the visitor's address, never the address.
    visitor: Mapped[str] = mapped_column(String(32), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
