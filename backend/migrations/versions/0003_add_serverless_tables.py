"""Uploads straight to storage, and limits without Redis

Only adds: the VPS version works with this database too.

Revision ID: 0003
Revises: 0002
Create Date: 2027-01-01
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "files",
        sa.Column("pending_upload", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "files", sa.Column("upload_link_expires_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_table(
        "counters",
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("value", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_counters")),
    )
    op.create_index(op.f("ix_counters_expires_at"), "counters", ["expires_at"])
    op.create_table(
        "upload_places",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("visitor", sa.String(length=32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_upload_places")),
    )
    op.create_index(op.f("ix_upload_places_expires_at"), "upload_places", ["expires_at"])
    op.create_index(op.f("ix_upload_places_visitor"), "upload_places", ["visitor"])


def downgrade() -> None:
    op.drop_table("upload_places")
    op.drop_table("counters")
    op.drop_column("files", "upload_link_expires_at")
    op.drop_column("files", "pending_upload")
