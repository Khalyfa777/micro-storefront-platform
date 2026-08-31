"""add product delivery estimate

Revision ID: d1e3f5a7b9c2
Revises: c7f1a9d3e5b2
Create Date: 2026-08-30

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "d1e3f5a7b9c2"
down_revision: str | None = "c7f1a9d3e5b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "products",
        sa.Column(
            "delivery_estimate",
            sa.String(length=100),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column(
        "products",
        "delivery_estimate",
    )
