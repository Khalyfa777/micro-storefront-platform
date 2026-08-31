"""expand store category length

Revision ID: e2a4c6f8b0d1
Revises: 0b2c4d6e8f1a
Create Date: 2026-08-19

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e2a4c6f8b0d1"
down_revision: Union[str, Sequence[str], None] = "0b2c4d6e8f1a"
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