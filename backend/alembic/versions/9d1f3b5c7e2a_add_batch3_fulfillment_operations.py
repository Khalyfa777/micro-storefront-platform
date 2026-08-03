"""Add Batch 3 fulfillment operations and notification outbox.

Revision ID: 9d1f3b5c7e2a
Revises: 7c9e2a4d6f8b
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "9d1f3b5c7e2a"
down_revision: str | None = "7c9e2a4d6f8b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "product_order_fields",
        sa.Column(
            "collection_phase",
            sa.String(length=20),
            server_default="checkout",
            nullable=False,
        ),
    )
    op.add_column(
        "product_order_fields",
        sa.Column(
            "customer_visible",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
    )
    op.add_column(
        "product_order_fields",
        sa.Column(
            "seller_visible",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_product_order_fields_collection_phase_valid",
        "product_order_fields",
        "collection_phase IN ('checkout', 'fulfillment')",
    )
    op.create_check_constraint(
        "ck_product_order_fields_visibility_valid",
        "product_order_fields",
        "customer_visible OR seller_visible",
    )

    op.add_column(
        "fulfillment_jobs",
        sa.Column("action_due_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "fulfillment_jobs",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "fulfillment_jobs",
        sa.Column(
            "delivery_payload_expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "fulfillment_jobs",
        sa.Column("failure_reason", sa.Text(), nullable=True),
    )
    op.add_column(
        "fulfillment_jobs",
        sa.Column(
            "internal_note_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.drop_constraint(
        "ck_fulfillment_jobs_state_valid",
        "fulfillment_jobs",
        type_="check",
    )
    op.create_check_constraint(
        "ck_fulfillment_jobs_state_valid",
        "fulfillment_jobs",
        "state IN ('pending', 'awaiting_inventory', 'awaiting_seller', "
        "'awaiting_customer', 'processing', 'prepared', 'delivered', "
        "'completed', 'failed', 'cancelled', 'expired')",
    )
    op.create_check_constraint(
        "ck_fulfillment_jobs_internal_note_count_non_negative",
        "fulfillment_jobs",
        "internal_note_count >= 0",
    )
    op.create_index(
        "ix_fulfillment_jobs_store_due",
        "fulfillment_jobs",
        ["store_id", "action_due_at", "state"],
    )
    op.create_index(
        "ix_fulfillment_jobs_store_expiry",
        "fulfillment_jobs",
        ["store_id", "expires_at", "state"],
    )

    op.create_table(
        "fulfillment_customer_fields",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("field_key", sa.String(length=50), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("field_type", sa.String(length=30), nullable=False),
        sa.Column("is_required", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("is_sensitive", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("customer_visible", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("seller_visible", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "validation_rules",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("encrypted_value", sa.Text(), nullable=True),
        sa.Column("encryption_key_version", sa.Integer(), nullable=True),
        sa.Column("has_value", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("submitted_by_type", sa.String(length=20), nullable=True),
        sa.Column("submitted_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "field_key ~ '^[a-z][a-z0-9_]{0,49}$'",
            name="ck_fulfillment_customer_fields_key_format",
        ),
        sa.CheckConstraint(
            "field_type IN ('text', 'textarea', 'select', 'radio', 'checkbox', "
            "'number', 'date', 'time', 'datetime', 'phone', 'email')",
            name="ck_fulfillment_customer_fields_type_valid",
        ),
        sa.CheckConstraint(
            "submitted_by_type IS NULL OR submitted_by_type IN "
            "('system', 'seller', 'customer')",
            name="ck_fulfillment_customer_fields_actor_type_valid",
        ),
        sa.CheckConstraint(
            "encryption_key_version IS NULL OR encryption_key_version > 0",
            name="ck_fulfillment_customer_fields_key_version_positive",
        ),
        sa.CheckConstraint(
            "(has_value = false AND encrypted_value IS NULL) OR "
            "(has_value = true AND encrypted_value IS NOT NULL "
            "AND encryption_key_version IS NOT NULL)",
            name="ck_fulfillment_customer_fields_value_shape",
        ),
        sa.ForeignKeyConstraint(
            ["job_id", "order_id", "order_item_id", "store_id"],
            [
                "fulfillment_jobs.id",
                "fulfillment_jobs.order_id",
                "fulfillment_jobs.order_item_id",
                "fulfillment_jobs.store_id",
            ],
            name="fk_fulfillment_customer_fields_job_order_item_store",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "job_id", "field_key", name="uq_fulfillment_customer_fields_job_key"
        ),
    )
    op.create_index(
        "ix_fulfillment_customer_fields_store_id",
        "fulfillment_customer_fields",
        ["store_id"],
    )
    op.create_index(
        "ix_fulfillment_customer_fields_job_id",
        "fulfillment_customer_fields",
        ["job_id"],
    )
    op.create_index(
        "ix_fulfillment_customer_fields_order_id",
        "fulfillment_customer_fields",
        ["order_id"],
    )
    op.create_index(
        "ix_fulfillment_customer_fields_order_item_id",
        "fulfillment_customer_fields",
        ["order_item_id"],
    )
    op.create_index(
        "ix_fulfillment_customer_fields_store_job",
        "fulfillment_customer_fields",
        ["store_id", "job_id", "field_key"],
    )

    op.create_table(
        "fulfillment_internal_notes",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("encrypted_note", sa.Text(), nullable=False),
        sa.Column("encryption_key_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "encryption_key_version > 0",
            name="ck_fulfillment_internal_notes_key_version_positive",
        ),
        sa.ForeignKeyConstraint(
            ["job_id", "order_id", "order_item_id", "store_id"],
            [
                "fulfillment_jobs.id",
                "fulfillment_jobs.order_id",
                "fulfillment_jobs.order_item_id",
                "fulfillment_jobs.store_id",
            ],
            name="fk_fulfillment_internal_notes_job_order_item_store",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_fulfillment_internal_notes_store_id",
        "fulfillment_internal_notes",
        ["store_id"],
    )
    op.create_index(
        "ix_fulfillment_internal_notes_job_id",
        "fulfillment_internal_notes",
        ["job_id"],
    )
    op.create_index(
        "ix_fulfillment_internal_notes_order_id",
        "fulfillment_internal_notes",
        ["order_id"],
    )
    op.create_index(
        "ix_fulfillment_internal_notes_order_item_id",
        "fulfillment_internal_notes",
        ["order_item_id"],
    )
    op.create_index(
        "ix_fulfillment_internal_notes_store_job",
        "fulfillment_internal_notes",
        ["store_id", "job_id", "created_at"],
    )

    op.create_table(
        "fulfillment_delivery_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("use_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$'",
            name="ck_fulfillment_delivery_tokens_hash_format",
        ),
        sa.CheckConstraint(
            "use_count >= 0",
            name="ck_fulfillment_delivery_tokens_use_count_non_negative",
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "store_id"],
            ["orders.id", "orders.store_id"],
            name="fk_fulfillment_delivery_tokens_order_store",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "token_hash", name="uq_fulfillment_delivery_tokens_token_hash"
        ),
    )
    op.create_index(
        "ix_fulfillment_delivery_tokens_store_id",
        "fulfillment_delivery_tokens",
        ["store_id"],
    )
    op.create_index(
        "ix_fulfillment_delivery_tokens_order_id",
        "fulfillment_delivery_tokens",
        ["order_id"],
    )
    op.create_index(
        "ix_fulfillment_delivery_tokens_order",
        "fulfillment_delivery_tokens",
        ["store_id", "order_id", "created_at"],
    )
    op.create_index(
        "ix_fulfillment_delivery_tokens_active",
        "fulfillment_delivery_tokens",
        ["token_hash", "expires_at"],
        postgresql_where=sa.text("revoked_at IS NULL"),
    )

    op.create_table(
        "notification_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("transaction_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payment_reference", sa.String(length=120), nullable=False),
        sa.Column("event_key", sa.String(length=180), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("recipient", sa.String(length=320), nullable=False),
        sa.Column("template_key", sa.String(length=100), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="5", nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("dead_lettered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "channel IN ('dashboard', 'email')",
            name="ck_notification_outbox_channel_valid",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'delivered', 'retry', "
            "'dead_letter', 'cancelled')",
            name="ck_notification_outbox_status_valid",
        ),
        sa.CheckConstraint(
            "attempt_count >= 0 AND max_attempts > 0",
            name="ck_notification_outbox_attempts_valid",
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "store_id"],
            ["orders.id", "orders.store_id"],
            name="fk_notification_outbox_order_store",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["transactions.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "store_id",
            "event_key",
            "channel",
            "recipient",
            name="uq_notification_outbox_event_channel_recipient",
        ),
    )
    op.create_index(
        "ix_notification_outbox_store_id",
        "notification_outbox",
        ["store_id"],
    )
    op.create_index(
        "ix_notification_outbox_order_id",
        "notification_outbox",
        ["order_id"],
    )
    op.create_index(
        "ix_notification_outbox_transaction_id",
        "notification_outbox",
        ["transaction_id"],
    )
    op.create_index(
        "ix_notification_outbox_due",
        "notification_outbox",
        ["status", "next_attempt_at", "created_at", "id"],
    )
    op.create_index(
        "ix_notification_outbox_store_created",
        "notification_outbox",
        ["store_id", "created_at", "id"],
    )


def downgrade() -> None:
    op.drop_index("ix_notification_outbox_store_created", table_name="notification_outbox")
    op.drop_index("ix_notification_outbox_due", table_name="notification_outbox")
    op.drop_index("ix_notification_outbox_transaction_id", table_name="notification_outbox")
    op.drop_index("ix_notification_outbox_order_id", table_name="notification_outbox")
    op.drop_index("ix_notification_outbox_store_id", table_name="notification_outbox")
    op.drop_table("notification_outbox")

    op.drop_index("ix_fulfillment_delivery_tokens_active", table_name="fulfillment_delivery_tokens")
    op.drop_index("ix_fulfillment_delivery_tokens_order", table_name="fulfillment_delivery_tokens")
    op.drop_index("ix_fulfillment_delivery_tokens_order_id", table_name="fulfillment_delivery_tokens")
    op.drop_index("ix_fulfillment_delivery_tokens_store_id", table_name="fulfillment_delivery_tokens")
    op.drop_table("fulfillment_delivery_tokens")

    op.drop_index("ix_fulfillment_internal_notes_store_job", table_name="fulfillment_internal_notes")
    op.drop_index("ix_fulfillment_internal_notes_order_item_id", table_name="fulfillment_internal_notes")
    op.drop_index("ix_fulfillment_internal_notes_order_id", table_name="fulfillment_internal_notes")
    op.drop_index("ix_fulfillment_internal_notes_job_id", table_name="fulfillment_internal_notes")
    op.drop_index("ix_fulfillment_internal_notes_store_id", table_name="fulfillment_internal_notes")
    op.drop_table("fulfillment_internal_notes")

    op.drop_index("ix_fulfillment_customer_fields_store_job", table_name="fulfillment_customer_fields")
    op.drop_index("ix_fulfillment_customer_fields_order_item_id", table_name="fulfillment_customer_fields")
    op.drop_index("ix_fulfillment_customer_fields_order_id", table_name="fulfillment_customer_fields")
    op.drop_index("ix_fulfillment_customer_fields_job_id", table_name="fulfillment_customer_fields")
    op.drop_index("ix_fulfillment_customer_fields_store_id", table_name="fulfillment_customer_fields")
    op.drop_table("fulfillment_customer_fields")

    op.drop_index("ix_fulfillment_jobs_store_expiry", table_name="fulfillment_jobs")
    op.drop_index("ix_fulfillment_jobs_store_due", table_name="fulfillment_jobs")
    op.drop_constraint(
        "ck_fulfillment_jobs_internal_note_count_non_negative",
        "fulfillment_jobs",
        type_="check",
    )
    op.drop_constraint(
        "ck_fulfillment_jobs_state_valid",
        "fulfillment_jobs",
        type_="check",
    )
    op.create_check_constraint(
        "ck_fulfillment_jobs_state_valid",
        "fulfillment_jobs",
        "state IN ('pending', 'awaiting_inventory', 'awaiting_seller', "
        "'awaiting_customer', 'processing', 'prepared', 'delivered', "
        "'completed', 'failed', 'cancelled')",
    )
    op.drop_column("fulfillment_jobs", "internal_note_count")
    op.drop_column("fulfillment_jobs", "failure_reason")
    op.drop_column("fulfillment_jobs", "delivery_payload_expires_at")
    op.drop_column("fulfillment_jobs", "expires_at")
    op.drop_column("fulfillment_jobs", "action_due_at")

    op.drop_constraint(
        "ck_product_order_fields_visibility_valid",
        "product_order_fields",
        type_="check",
    )
    op.drop_constraint(
        "ck_product_order_fields_collection_phase_valid",
        "product_order_fields",
        type_="check",
    )
    op.drop_column("product_order_fields", "seller_visible")
    op.drop_column("product_order_fields", "customer_visible")
    op.drop_column("product_order_fields", "collection_phase")
