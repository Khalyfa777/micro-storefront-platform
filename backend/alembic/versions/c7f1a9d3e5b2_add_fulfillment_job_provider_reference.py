# Add nullable provider reference to fulfillment jobs.
# Revision ID: c7f1a9d3e5b2
# Revises: f7b9d1e3a5c7
# Phase 56 persistence foundation only. No backfill and no provider behavior change.

from alembic import op
import sqlalchemy as sa


revision = "c7f1a9d3e5b2"
down_revision = "f7b9d1e3a5c7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "fulfillment_jobs",
        sa.Column("provider_reference", sa.String(length=255), nullable=True),
    )
    op.create_index(
        "ix_fulfillment_jobs_provider_reference",
        "fulfillment_jobs",
        ["provider_reference"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_fulfillment_jobs_provider_reference",
        table_name="fulfillment_jobs",
    )
    op.drop_column("fulfillment_jobs", "provider_reference")
