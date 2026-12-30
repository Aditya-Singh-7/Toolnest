"""Add jobs.ready_at, so that a job that is sent again still shows how long it has waited

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-31
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Without a value for existing jobs: queued_at is used for them.
    op.add_column("jobs", sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "ready_at")
