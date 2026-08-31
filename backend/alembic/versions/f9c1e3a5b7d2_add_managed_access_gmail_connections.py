"""add managed access gmail connections

Revision ID: f9c1e3a5b7d2
Revises: e7b9c1d3f5a8
Create Date: 2026-08-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "f9c1e3a5b7d2"
down_revision: Union[str, None] = "e7b9c1d3f5a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "managed_access_gmail_connections",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'disconnected'"), nullable=False),
        sa.Column("mailbox_email_hint", sa.String(length=320), nullable=True),
        sa.Column("encrypted_refresh_token", sa.Text(), nullable=True),
        sa.Column("refresh_token_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("encrypted_pkce_verifier", sa.Text(), nullable=True),
        sa.Column("oauth_state_hash", sa.String(length=64), nullable=True),
        sa.Column("oauth_state_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("encryption_key_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("connected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(length=80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'connected', 'error', 'disconnected')",
            name="ck_managed_access_gmail_connections_status",
        ),
        sa.CheckConstraint(
            "refresh_token_fingerprint IS NULL OR refresh_token_fingerprint ~ '^[0-9a-f]{64}$'",
            name="ck_managed_access_gmail_connections_refresh_fingerprint",
        ),
        sa.CheckConstraint(
            "oauth_state_hash IS NULL OR oauth_state_hash ~ '^[0-9a-f]{64}$'",
            name="ck_managed_access_gmail_connections_state_hash",
        ),
        sa.CheckConstraint(
            "encryption_key_version > 0",
            name="ck_managed_access_gmail_connections_key_version_positive",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "store_id"],
            ["managed_access_accounts.id", "managed_access_accounts.store_id"],
            name="fk_managed_access_gmail_connections_account_store",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "store_id",
            "account_id",
            name="uq_managed_access_gmail_connections_store_account",
        ),
        sa.UniqueConstraint(
            "oauth_state_hash",
            name="uq_managed_access_gmail_connections_oauth_state_hash",
        ),
    )
    op.create_index(
        "ix_managed_access_gmail_connections_store_id",
        "managed_access_gmail_connections",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_managed_access_gmail_connections_account_id",
        "managed_access_gmail_connections",
        ["account_id"],
        unique=False,
    )
    op.create_index(
        "ix_managed_access_gmail_connections_status",
        "managed_access_gmail_connections",
        ["store_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_managed_access_gmail_connections_state",
        "managed_access_gmail_connections",
        ["oauth_state_hash"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_managed_access_gmail_connections_state", table_name="managed_access_gmail_connections")
    op.drop_index("ix_managed_access_gmail_connections_status", table_name="managed_access_gmail_connections")
    op.drop_index("ix_managed_access_gmail_connections_account_id", table_name="managed_access_gmail_connections")
    op.drop_index("ix_managed_access_gmail_connections_store_id", table_name="managed_access_gmail_connections")
    op.drop_table("managed_access_gmail_connections")
