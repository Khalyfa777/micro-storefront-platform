"""Add encrypted shared payload support to unique inventory pools.

Revision ID: b3d5f7a9c1e4
Revises: 9d1f3b5c7e2a
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b3d5f7a9c1e4"
down_revision: str | None = "9d1f3b5c7e2a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "inventory_pools",
        sa.Column("encrypted_shared_payload", sa.Text(), nullable=True),
    )
    op.add_column(
        "inventory_pools",
        sa.Column("shared_payload_fingerprint", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "inventory_pools",
        sa.Column("shared_payload_key_version", sa.Integer(), nullable=True),
    )
    op.add_column(
        "inventory_pools",
        sa.Column(
            "shared_payload_keys",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_inventory_pools_shared_payload_fingerprint_format",
        "inventory_pools",
        "shared_payload_fingerprint IS NULL OR "
        "shared_payload_fingerprint ~ '^[0-9a-f]{64}$'",
    )
    op.create_check_constraint(
        "ck_inventory_pools_shared_payload_key_version_positive",
        "inventory_pools",
        "shared_payload_key_version IS NULL OR shared_payload_key_version > 0",
    )
    op.create_check_constraint(
        "ck_inventory_pools_shared_payload_keys_array",
        "inventory_pools",
        "jsonb_typeof(shared_payload_keys) = 'array'",
    )
    op.create_check_constraint(
        "ck_inventory_pools_shared_payload_shape",
        "inventory_pools",
        "(encrypted_shared_payload IS NULL "
        "AND shared_payload_fingerprint IS NULL "
        "AND shared_payload_key_version IS NULL "
        "AND shared_payload_keys = '[]'::jsonb) OR "
        "(encrypted_shared_payload IS NOT NULL "
        "AND shared_payload_fingerprint IS NOT NULL "
        "AND shared_payload_key_version IS NOT NULL "
        "AND jsonb_array_length(shared_payload_keys) > 0)",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_inventory_pools_shared_payload_shape",
        "inventory_pools",
        type_="check",
    )
    op.drop_constraint(
        "ck_inventory_pools_shared_payload_keys_array",
        "inventory_pools",
        type_="check",
    )
    op.drop_constraint(
        "ck_inventory_pools_shared_payload_key_version_positive",
        "inventory_pools",
        type_="check",
    )
    op.drop_constraint(
        "ck_inventory_pools_shared_payload_fingerprint_format",
        "inventory_pools",
        type_="check",
    )
    op.drop_column("inventory_pools", "shared_payload_keys")
    op.drop_column("inventory_pools", "shared_payload_key_version")
    op.drop_column("inventory_pools", "shared_payload_fingerprint")
    op.drop_column("inventory_pools", "encrypted_shared_payload")
