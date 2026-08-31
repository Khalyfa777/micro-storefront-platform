"""expand store category length to 255 in production

Revision ID: f1c3e5a7b9d2
Revises: d5f7a9b1c3e6
Create Date: 2026-08-19
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f1c3e5a7b9d2"
down_revision: Union[str, Sequence[str], None] = "d5f7a9b1c3e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "stores",
        "category",
        existing_type=sa.String(length=50),
        type_=sa.String(length=255),
        existing_nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        "stores",
        "category",
        existing_type=sa.String(length=255),
        type_=sa.String(length=50),
        existing_nullable=True,
    )