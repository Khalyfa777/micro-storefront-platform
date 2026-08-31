"""Add managed-access sign-in code request automation.

Revision ID: e7b9c1d3f5a8
Revises: c5e7a9b1d3f6
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "e7b9c1d3f5a8"
down_revision: str | None = "c5e7a9b1d3f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "managed_access_configs",
        sa.Column(
            "sign_in_code_enabled",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.add_column(
        "managed_access_configs",
        sa.Column(
            "request_cooldown_seconds",
            sa.Integer(),
            server_default="60",
            nullable=False,
        ),
    )
    op.add_column(
        "managed_access_configs",
        sa.Column(
            "request_ttl_seconds",
            sa.Integer(),
            server_default="600",
            nullable=False,
        ),
    )
    op.add_column(
        "managed_access_configs",
        sa.Column(
            "code_ttl_seconds",
            sa.Integer(),
            server_default="600",
            nullable=False,
        ),
    )
    op.add_column(
        "managed_access_configs",
        sa.Column(
            "max_queue_depth",
            sa.Integer(),
            server_default="5",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_managed_access_configs_request_cooldown",
        "managed_access_configs",
        "request_cooldown_seconds BETWEEN 15 AND 3600",
    )
    op.create_check_constraint(
        "ck_managed_access_configs_request_ttl",
        "managed_access_configs",
        "request_ttl_seconds BETWEEN 60 AND 3600",
    )
    op.create_check_constraint(
        "ck_managed_access_configs_code_ttl",
        "managed_access_configs",
        "code_ttl_seconds BETWEEN 60 AND 1800",
    )
    op.create_check_constraint(
        "ck_managed_access_configs_max_queue_depth",
        "managed_access_configs",
        "max_queue_depth BETWEEN 1 AND 20",
    )

    op.create_table(
        "managed_access_sign_in_code_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("config_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assignment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("retrieval_token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "state",
            sa.String(length=24),
            server_default="queued",
            nullable=False,
        ),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("active_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("encrypted_code", sa.Text(), nullable=True),
        sa.Column("code_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("code_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "retrieval_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "completed_manually",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("last_error_code", sa.String(length=80), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "id",
            "store_id",
            name="uq_managed_access_sign_in_requests_id_store_id",
        ),
        sa.ForeignKeyConstraint(
            ["config_id", "store_id"],
            ["managed_access_configs.id", "managed_access_configs.store_id"],
            name="fk_managed_access_sign_in_requests_config_store",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "store_id"],
            ["managed_access_accounts.id", "managed_access_accounts.store_id"],
            name="fk_managed_access_sign_in_requests_account_store",
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id"],
            ["managed_access_assignments.id"],
            name="fk_managed_access_sign_in_requests_assignment",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "store_id"],
            ["orders.id", "orders.store_id"],
            name="fk_managed_access_sign_in_requests_order_store",
        ),
        sa.ForeignKeyConstraint(
            ["order_item_id", "order_id", "store_id"],
            ["order_items.id", "order_items.order_id", "order_items.store_id"],
            name="fk_managed_access_sign_in_requests_order_item_store",
        ),
        sa.CheckConstraint(
            "state IN ('queued', 'awaiting_email', 'ready', 'delivered', "
            "'expired', 'cancelled', 'failed')",
            name="ck_managed_access_sign_in_requests_state",
        ),
        sa.CheckConstraint(
            "retrieval_token_hash ~ '^[0-9a-f]{64}$'",
            name="ck_managed_access_sign_in_requests_token_hash",
        ),
        sa.CheckConstraint(
            "code_fingerprint IS NULL OR code_fingerprint ~ '^[0-9a-f]{64}$'",
            name="ck_managed_access_sign_in_requests_code_fingerprint",
        ),
        sa.CheckConstraint(
            "retrieval_count >= 0",
            name="ck_managed_access_sign_in_requests_retrieval_count",
        ),
    )
    for column in (
        "store_id",
        "config_id",
        "account_id",
        "assignment_id",
        "order_id",
        "order_item_id",
    ):
        op.create_index(
            f"ix_managed_access_sign_in_code_requests_{column}",
            "managed_access_sign_in_code_requests",
            [column],
        )
    op.create_index(
        "uq_managed_access_sign_in_requests_assignment_open",
        "managed_access_sign_in_code_requests",
        ["assignment_id"],
        unique=True,
        postgresql_where=sa.text(
            "state IN ('queued', 'awaiting_email', 'ready', 'delivered')"
        ),
    )
    op.create_index(
        "uq_managed_access_sign_in_requests_account_awaiting",
        "managed_access_sign_in_code_requests",
        ["account_id"],
        unique=True,
        postgresql_where=sa.text("state = 'awaiting_email'"),
    )
    op.create_index(
        "ix_managed_access_sign_in_requests_account_state",
        "managed_access_sign_in_code_requests",
        ["account_id", "state", "created_at"],
    )
    op.create_index(
        "ix_managed_access_sign_in_requests_order",
        "managed_access_sign_in_code_requests",
        ["store_id", "order_id", "order_item_id"],
    )

    op.create_table(
        "managed_access_mailbox_receipts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("mailbox_provider", sa.String(length=40), nullable=False),
        sa.Column(
            "external_message_fingerprint",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column(
            "authenticated_sender_domain",
            sa.String(length=255),
            nullable=True,
        ),
        sa.Column(
            "authentication_passed",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("subject_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["account_id", "store_id"],
            ["managed_access_accounts.id", "managed_access_accounts.store_id"],
            name="fk_managed_access_mailbox_receipts_account_store",
        ),
        sa.ForeignKeyConstraint(
            ["request_id", "store_id"],
            [
                "managed_access_sign_in_code_requests.id",
                "managed_access_sign_in_code_requests.store_id",
            ],
            name="fk_managed_access_mailbox_receipts_request_store",
        ),
        sa.UniqueConstraint(
            "store_id",
            "account_id",
            "external_message_fingerprint",
            name="uq_managed_access_mailbox_receipts_message",
        ),
        sa.CheckConstraint(
            "external_message_fingerprint ~ '^[0-9a-f]{64}$'",
            name="ck_managed_access_mailbox_receipts_message_fingerprint",
        ),
        sa.CheckConstraint(
            "subject_fingerprint IS NULL OR subject_fingerprint ~ '^[0-9a-f]{64}$'",
            name="ck_managed_access_mailbox_receipts_subject_fingerprint",
        ),
        sa.CheckConstraint(
            "status IN ('matched', 'ignored_auth', 'ignored_no_request', "
            "'ignored_no_code', 'ignored_outside_window')",
            name="ck_managed_access_mailbox_receipts_status",
        ),
    )
    for column in ("store_id", "account_id", "request_id"):
        op.create_index(
            f"ix_managed_access_mailbox_receipts_{column}",
            "managed_access_mailbox_receipts",
            [column],
        )
    op.create_index(
        "ix_managed_access_mailbox_receipts_account_received",
        "managed_access_mailbox_receipts",
        ["account_id", "received_at"],
    )

    op.create_table(
        "managed_access_sign_in_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("actor_type", sa.String(length=40), nullable=False),
        sa.Column(
            "event_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["request_id", "store_id"],
            [
                "managed_access_sign_in_code_requests.id",
                "managed_access_sign_in_code_requests.store_id",
            ],
            name="fk_managed_access_sign_in_events_request_store",
        ),
    )
    for column in ("store_id", "request_id", "account_id", "order_id"):
        op.create_index(
            f"ix_managed_access_sign_in_events_{column}",
            "managed_access_sign_in_events",
            [column],
        )
    op.create_index(
        "ix_managed_access_sign_in_events_store_created",
        "managed_access_sign_in_events",
        ["store_id", "created_at"],
    )
    op.create_index(
        "ix_managed_access_sign_in_events_request_created",
        "managed_access_sign_in_events",
        ["request_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_managed_access_sign_in_events_request_created",
        table_name="managed_access_sign_in_events",
    )
    op.drop_index(
        "ix_managed_access_sign_in_events_store_created",
        table_name="managed_access_sign_in_events",
    )
    for column in ("order_id", "account_id", "request_id", "store_id"):
        op.drop_index(
            f"ix_managed_access_sign_in_events_{column}",
            table_name="managed_access_sign_in_events",
        )
    op.drop_table("managed_access_sign_in_events")

    op.drop_index(
        "ix_managed_access_mailbox_receipts_account_received",
        table_name="managed_access_mailbox_receipts",
    )
    for column in ("request_id", "account_id", "store_id"):
        op.drop_index(
            f"ix_managed_access_mailbox_receipts_{column}",
            table_name="managed_access_mailbox_receipts",
        )
    op.drop_table("managed_access_mailbox_receipts")

    op.drop_index(
        "ix_managed_access_sign_in_requests_order",
        table_name="managed_access_sign_in_code_requests",
    )
    op.drop_index(
        "ix_managed_access_sign_in_requests_account_state",
        table_name="managed_access_sign_in_code_requests",
    )
    op.drop_index(
        "uq_managed_access_sign_in_requests_account_awaiting",
        table_name="managed_access_sign_in_code_requests",
    )
    op.drop_index(
        "uq_managed_access_sign_in_requests_assignment_open",
        table_name="managed_access_sign_in_code_requests",
    )
    for column in (
        "order_item_id",
        "order_id",
        "assignment_id",
        "account_id",
        "config_id",
        "store_id",
    ):
        op.drop_index(
            f"ix_managed_access_sign_in_code_requests_{column}",
            table_name="managed_access_sign_in_code_requests",
        )
    op.drop_table("managed_access_sign_in_code_requests")

    for constraint in (
        "ck_managed_access_configs_max_queue_depth",
        "ck_managed_access_configs_code_ttl",
        "ck_managed_access_configs_request_ttl",
        "ck_managed_access_configs_request_cooldown",
    ):
        op.drop_constraint(
            constraint,
            "managed_access_configs",
            type_="check",
        )

    for column in (
        "max_queue_depth",
        "code_ttl_seconds",
        "request_ttl_seconds",
        "request_cooldown_seconds",
        "sign_in_code_enabled",
    ):
        op.drop_column("managed_access_configs", column)
