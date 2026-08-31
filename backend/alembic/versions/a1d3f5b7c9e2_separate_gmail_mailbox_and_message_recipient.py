"""separate gmail mailbox identity from message recipient routing

Revision ID: a1d3f5b7c9e2
Revises: f9c1e3a5b7d2
Create Date: 2026-08-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1d3f5b7c9e2"
down_revision: Union[str, None] = "f9c1e3a5b7d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "managed_access_gmail_connections",
        sa.Column("encrypted_mailbox_email", sa.Text(), nullable=True),
    )
    op.add_column(
        "managed_access_gmail_connections",
        sa.Column("mailbox_email_fingerprint", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "managed_access_gmail_connections",
        sa.Column("message_recipient_email_hint", sa.String(length=320), nullable=True),
    )
    op.add_column(
        "managed_access_gmail_connections",
        sa.Column("encrypted_message_recipient_email", sa.Text(), nullable=True),
    )
    op.add_column(
        "managed_access_gmail_connections",
        sa.Column("message_recipient_email_fingerprint", sa.String(length=64), nullable=True),
    )

    op.create_check_constraint(
        "ck_managed_access_gmail_connections_mailbox_fingerprint",
        "managed_access_gmail_connections",
        "mailbox_email_fingerprint IS NULL OR mailbox_email_fingerprint ~ '^[0-9a-f]{64}$'",
    )
    op.create_check_constraint(
        "ck_managed_access_gmail_connections_recipient_fingerprint",
        "managed_access_gmail_connections",
        "message_recipient_email_fingerprint IS NULL OR "
        "message_recipient_email_fingerprint ~ '^[0-9a-f]{64}$'",
    )
    op.create_unique_constraint(
        "uq_managed_access_gmail_connections_store_mailbox_route",
        "managed_access_gmail_connections",
        [
            "store_id",
            "mailbox_email_fingerprint",
            "message_recipient_email_fingerprint",
        ],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_managed_access_gmail_connections_store_mailbox_route",
        "managed_access_gmail_connections",
        type_="unique",
    )
    op.drop_constraint(
        "ck_managed_access_gmail_connections_recipient_fingerprint",
        "managed_access_gmail_connections",
        type_="check",
    )
    op.drop_constraint(
        "ck_managed_access_gmail_connections_mailbox_fingerprint",
        "managed_access_gmail_connections",
        type_="check",
    )
    op.drop_column(
        "managed_access_gmail_connections",
        "message_recipient_email_fingerprint",
    )
    op.drop_column(
        "managed_access_gmail_connections",
        "encrypted_message_recipient_email",
    )
    op.drop_column(
        "managed_access_gmail_connections",
        "message_recipient_email_hint",
    )
    op.drop_column(
        "managed_access_gmail_connections",
        "mailbox_email_fingerprint",
    )
    op.drop_column(
        "managed_access_gmail_connections",
        "encrypted_mailbox_email",
    )
