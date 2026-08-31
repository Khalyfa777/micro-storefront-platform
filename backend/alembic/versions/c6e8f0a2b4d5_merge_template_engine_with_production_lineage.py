"""merge template engine with production migration lineage

Revision ID: c6e8f0a2b4d5
Revises: a4c6e8f0b2d3, d1e3f5a7b9c2
Create Date: 2026-08-31
"""

from typing import Sequence, Union


revision: str = "c6e8f0a2b4d5"
down_revision: Union[str, Sequence[str], None] = (
    "a4c6e8f0b2d3",
    "d1e3f5a7b9c2",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
