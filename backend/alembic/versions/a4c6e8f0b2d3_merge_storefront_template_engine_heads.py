"""merge current main and premium storefront template engine migration heads

Revision ID: a4c6e8f0b2d3
Revises: 9d1f3b5c7e2a, f2b4d6e8a0c1
"""

from typing import Sequence, Union


revision: str = "a4c6e8f0b2d3"
down_revision: Union[str, Sequence[str], None] = (
    "9d1f3b5c7e2a",
    "f2b4d6e8a0c1",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Merge migration branches; no schema operation is required."""
    pass


def downgrade() -> None:
    """Split the merge point without reversing either parent branch."""
    pass