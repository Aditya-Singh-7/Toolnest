"""Create files and jobs

Revision ID: 0001
Revises:
Create Date: 2026-12-29
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "files",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("safe_filename", sa.String(length=150), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=False),
        sa.Column("detected_type", sa.String(length=20), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("storage_provider", sa.String(length=20), nullable=False),
        sa.Column("storage_key", sa.String(length=200), nullable=False),
        sa.Column("access_token_hash", sa.String(length=64), nullable=True),
        sa.Column("deletion_status", sa.String(length=10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "deletion_status IN ('active', 'deleting', 'deleted')",
            name=op.f("ck_files_deletion_status"),
        ),
        sa.CheckConstraint(
            "kind <> 'input' OR access_token_hash IS NOT NULL", name=op.f("ck_files_input_token")
        ),
        sa.CheckConstraint("kind IN ('input', 'output')", name=op.f("ck_files_kind")),
        sa.CheckConstraint("size_bytes >= 0", name=op.f("ck_files_size")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_files")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_files_storage_key")),
    )
    op.create_index(
        "ix_files_deletion_status_expires_at",
        "files",
        ["deletion_status", "expires_at"],
        unique=False,
    )
    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tool", sa.String(length=50), nullable=False),
        sa.Column(
            "parameters",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column("dedupe_key", sa.String(length=64), nullable=False),
        sa.Column("input_file_id", sa.Uuid(), nullable=False),
        sa.Column("output_file_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.String(length=50), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("queued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status <> 'completed' OR output_file_id IS NOT NULL",
            name=op.f("ck_jobs_completed_has_output"),
        ),
        sa.CheckConstraint(
            "status <> 'failed' OR error_code IS NOT NULL", name=op.f("ck_jobs_failed_has_error")
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'processing', 'completed', 'failed')", name=op.f("ck_jobs_status")
        ),
        sa.CheckConstraint("progress BETWEEN 0 AND 100", name=op.f("ck_jobs_progress")),
        sa.CheckConstraint("retry_count >= 0", name=op.f("ck_jobs_retry_count")),
        sa.ForeignKeyConstraint(
            ["input_file_id"], ["files.id"], name=op.f("fk_jobs_input_file_id_files")
        ),
        sa.ForeignKeyConstraint(
            ["output_file_id"], ["files.id"], name=op.f("fk_jobs_output_file_id_files")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jobs")),
    )
    op.create_index(op.f("ix_jobs_input_file_id"), "jobs", ["input_file_id"], unique=False)
    op.create_index(op.f("ix_jobs_output_file_id"), "jobs", ["output_file_id"], unique=False)
    op.create_index("ix_jobs_status_queued_at", "jobs", ["status", "queued_at"], unique=False)
    op.create_index(
        "uq_jobs_live_dedupe_key",
        "jobs",
        ["dedupe_key"],
        unique=True,
        postgresql_where=sa.text("status <> 'failed' AND deleted_at IS NULL"),
        sqlite_where=sa.text("status <> 'failed' AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_jobs_live_dedupe_key",
        table_name="jobs",
        postgresql_where=sa.text("status <> 'failed' AND deleted_at IS NULL"),
        sqlite_where=sa.text("status <> 'failed' AND deleted_at IS NULL"),
    )
    op.drop_index("ix_jobs_status_queued_at", table_name="jobs")
    op.drop_index(op.f("ix_jobs_output_file_id"), table_name="jobs")
    op.drop_index(op.f("ix_jobs_input_file_id"), table_name="jobs")
    op.drop_table("jobs")
    op.drop_index("ix_files_deletion_status_expires_at", table_name="files")
    op.drop_table("files")
