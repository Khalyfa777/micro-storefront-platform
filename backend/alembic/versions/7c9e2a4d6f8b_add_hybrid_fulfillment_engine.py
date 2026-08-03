"""Add the provider-neutral hybrid fulfillment engine.

Revision ID: 7c9e2a4d6f8b
Revises: 5a7c9e1b3d6f
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "7c9e2a4d6f8b"
down_revision: str | None = "5a7c9e1b3d6f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


FULFILLMENT_MODES = (
    "'INSTANT_CODE', 'INSTANT_PIN_PAIR', 'INSTANT_LINK', "
    "'SECURE_MANUAL_DELIVERY', 'MANUAL_INVITATION', "
    "'MANUAL_ACCOUNT_SETUP', 'SHARED_CAPACITY', "
    "'LIVE_ASSISTED_FULFILLMENT', "
    "'CUSTOMER_ACTION_REQUIRED', 'CUSTOM_MANUAL'"
)


def _assert_existing_order_item_integrity() -> None:
    connection = op.get_bind()
    mismatch_count = connection.execute(
        sa.text(
            """
            SELECT count(*)
            FROM order_items AS item
            JOIN orders AS customer_order ON customer_order.id = item.order_id
            JOIN products AS product ON product.id = item.product_id
            WHERE customer_order.store_id <> product.store_id
            """
        )
    ).scalar_one()
    if int(mismatch_count) != 0:
        raise RuntimeError(
            "Cannot add hybrid fulfillment: existing order items cross store boundaries."
        )


def upgrade() -> None:
    _assert_existing_order_item_integrity()

    op.create_unique_constraint(
        "uq_products_id_store_id",
        "products",
        ["id", "store_id"],
    )

    op.create_table(
        "inventory_pools",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("pool_type", sa.String(length=30), nullable=False),
        sa.Column("capacity_total", sa.Integer(), nullable=True),
        sa.Column("capacity_reserved", sa.Integer(), server_default="0", nullable=False),
        sa.Column("capacity_allocated", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "pool_type IN ('UNIQUE', 'SHARED_CAPACITY')",
            name="ck_inventory_pools_type_valid",
        ),
        sa.CheckConstraint(
            "(pool_type = 'UNIQUE' AND capacity_total IS NULL) OR "
            "(pool_type = 'SHARED_CAPACITY' AND capacity_total IS NOT NULL)",
            name="ck_inventory_pools_capacity_shape",
        ),
        sa.CheckConstraint(
            "capacity_total IS NULL OR capacity_total >= 0",
            name="ck_inventory_pools_capacity_non_negative",
        ),
        sa.CheckConstraint(
            "capacity_reserved >= 0 AND capacity_allocated >= 0",
            name="ck_inventory_pools_counters_non_negative",
        ),
        sa.CheckConstraint(
            "capacity_total IS NULL OR capacity_reserved + capacity_allocated <= capacity_total",
            name="ck_inventory_pools_capacity_not_oversold",
        ),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "store_id", name="uq_inventory_pools_id_store_id"),
        sa.UniqueConstraint("store_id", "name", name="uq_inventory_pools_store_id_name"),
    )
    op.create_index("ix_inventory_pools_store_id", "inventory_pools", ["store_id"])
    op.create_index(
        "ix_inventory_pools_store_active",
        "inventory_pools",
        ["store_id", "is_active", "pool_type"],
    )

    op.create_table(
        "product_variants",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("inventory_pool_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("price", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="GHS", nullable=False),
        sa.Column(
            "required_customer_field_keys",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("fulfillment_mode", sa.String(length=50), nullable=False),
        sa.Column("inventory_type", sa.String(length=30), server_default="NONE", nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=True),
        sa.Column("capacity_reserved", sa.Integer(), server_default="0", nullable=False),
        sa.Column("capacity_allocated", sa.Integer(), server_default="0", nullable=False),
        sa.Column("seller_instructions", sa.Text(), nullable=True),
        sa.Column("customer_instructions", sa.Text(), nullable=True),
        sa.Column("expected_delivery_minutes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("notification_priority", sa.String(length=20), server_default="NORMAL", nullable=False),
        sa.Column("is_available", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("low_stock_threshold", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("price > 0 AND price < 'Infinity'::numeric", name="ck_product_variants_price_positive_finite"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_product_variants_currency_format"),
        sa.CheckConstraint(f"fulfillment_mode IN ({FULFILLMENT_MODES})", name="ck_product_variants_fulfillment_mode_valid"),
        sa.CheckConstraint("inventory_type IN ('NONE', 'UNIQUE', 'SHARED_CAPACITY', 'MANUAL')", name="ck_product_variants_inventory_type_valid"),
        sa.CheckConstraint("(inventory_type = 'UNIQUE' AND capacity IS NULL) OR (inventory_type = 'SHARED_CAPACITY' AND ((inventory_pool_id IS NULL AND capacity IS NOT NULL) OR (inventory_pool_id IS NOT NULL AND capacity IS NULL))) OR (inventory_type IN ('NONE', 'MANUAL') AND inventory_pool_id IS NULL AND capacity IS NULL)", name="ck_product_variants_inventory_shape"),
        sa.CheckConstraint("fulfillment_mode NOT IN ('INSTANT_CODE', 'INSTANT_PIN_PAIR', 'INSTANT_LINK') OR inventory_type = 'UNIQUE'", name="ck_product_variants_instant_inventory"),
        sa.CheckConstraint("fulfillment_mode <> 'SHARED_CAPACITY' OR inventory_type = 'SHARED_CAPACITY'", name="ck_product_variants_shared_mode_inventory"),
        sa.CheckConstraint("capacity IS NULL OR capacity >= 0", name="ck_product_variants_capacity_non_negative"),
        sa.CheckConstraint("capacity_reserved >= 0 AND capacity_allocated >= 0", name="ck_product_variants_capacity_counters_non_negative"),
        sa.CheckConstraint("capacity IS NULL OR capacity_reserved + capacity_allocated <= capacity", name="ck_product_variants_capacity_not_oversold"),
        sa.CheckConstraint("low_stock_threshold >= 0", name="ck_product_variants_low_stock_non_negative"),
        sa.CheckConstraint("expected_delivery_minutes >= 0", name="ck_product_variants_delivery_time_non_negative"),
        sa.CheckConstraint("notification_priority IN ('LOW', 'NORMAL', 'HIGH', 'URGENT')", name="ck_product_variants_notification_priority_valid"),
        sa.ForeignKeyConstraint(
            ["product_id", "store_id"],
            ["products.id", "products.store_id"],
            name="fk_product_variants_product_store",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["inventory_pool_id", "store_id"],
            ["inventory_pools.id", "inventory_pools.store_id"],
            name="fk_product_variants_inventory_pool_store",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "store_id", name="uq_product_variants_id_store_id"),
        sa.UniqueConstraint("id", "product_id", "store_id", name="uq_product_variants_id_product_store"),
        sa.UniqueConstraint("product_id", "name", name="uq_product_variants_product_id_name"),
    )
    op.create_index("ix_product_variants_store_id", "product_variants", ["store_id"])
    op.create_index("ix_product_variants_product_id", "product_variants", ["product_id"])
    op.create_index(
        "ix_product_variants_store_product_active",
        "product_variants",
        ["store_id", "product_id", "is_active", "is_available"],
    )

    op.add_column("order_items", sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("order_items", sa.Column("variant_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column(
        "order_items",
        sa.Column("variant_snapshot", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    )
    op.add_column(
        "order_items",
        sa.Column("required_customer_data", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    )
    op.execute(
        """
        UPDATE order_items AS item
        SET store_id = customer_order.store_id
        FROM orders AS customer_order
        WHERE customer_order.id = item.order_id
        """
    )
    op.alter_column("order_items", "store_id", nullable=False)
    op.drop_constraint("order_items_order_id_fkey", "order_items", type_="foreignkey")
    op.drop_constraint("order_items_product_id_fkey", "order_items", type_="foreignkey")
    op.create_unique_constraint("uq_order_items_id_store_id", "order_items", ["id", "store_id"])
    op.create_unique_constraint("uq_order_items_id_order_store", "order_items", ["id", "order_id", "store_id"])
    op.create_unique_constraint("uq_order_items_id_variant_store", "order_items", ["id", "variant_id", "store_id"])
    op.create_foreign_key("fk_order_items_store", "order_items", "stores", ["store_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_order_items_order_store", "order_items", "orders", ["order_id", "store_id"], ["id", "store_id"], ondelete="CASCADE")
    op.create_foreign_key("fk_order_items_product_store", "order_items", "products", ["product_id", "store_id"], ["id", "store_id"])
    op.create_foreign_key("fk_order_items_variant_product_store", "order_items", "product_variants", ["variant_id", "product_id", "store_id"], ["id", "product_id", "store_id"])
    op.create_index("ix_order_items_store_id", "order_items", ["store_id"])
    op.create_index("ix_order_items_variant_id", "order_items", ["variant_id"])

    op.create_table(
        "fulfillment_inventory_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("variant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("inventory_pool_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("payload_kind", sa.String(length=20), nullable=False),
        sa.Column("encrypted_payload", sa.Text(), nullable=False),
        sa.Column("payload_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("encryption_key_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("state", sa.String(length=20), server_default="available", nullable=False),
        sa.Column("assigned_order_item_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reserved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reserved_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("payload_fingerprint ~ '^[0-9a-f]{64}$'", name="ck_fulfillment_inventory_fingerprint_format"),
        sa.CheckConstraint("payload_kind IN ('CODE', 'PIN_PAIR', 'LINK', 'GENERIC')", name="ck_fulfillment_inventory_payload_kind_valid"),
        sa.CheckConstraint("state IN ('available', 'reserved', 'delivered', 'disabled', 'expired')", name="ck_fulfillment_inventory_state_valid"),
        sa.CheckConstraint("(state = 'available' AND assigned_order_item_id IS NULL) OR (state IN ('reserved', 'delivered') AND assigned_order_item_id IS NOT NULL) OR state IN ('disabled', 'expired')", name="ck_fulfillment_inventory_assignment_state"),
        sa.CheckConstraint("encryption_key_version > 0", name="ck_fulfillment_inventory_key_version_positive"),
        sa.CheckConstraint("(variant_id IS NULL) <> (inventory_pool_id IS NULL)", name="ck_fulfillment_inventory_exactly_one_target"),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["variant_id", "store_id"], ["product_variants.id", "product_variants.store_id"], name="fk_fulfillment_inventory_variant_store"),
        sa.ForeignKeyConstraint(["inventory_pool_id", "store_id"], ["inventory_pools.id", "inventory_pools.store_id"], name="fk_fulfillment_inventory_pool_store"),
        sa.ForeignKeyConstraint(["assigned_order_item_id", "store_id"], ["order_items.id", "order_items.store_id"], name="fk_fulfillment_inventory_order_item_store"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("store_id", "payload_fingerprint", name="uq_fulfillment_inventory_store_fingerprint"),
    )
    op.create_index("ix_fulfillment_inventory_items_store_id", "fulfillment_inventory_items", ["store_id"])
    op.create_index("ix_fulfillment_inventory_variant_available", "fulfillment_inventory_items", ["store_id", "variant_id", "state", "created_at", "id"])
    op.create_index("ix_fulfillment_inventory_pool_available", "fulfillment_inventory_items", ["store_id", "inventory_pool_id", "state", "created_at", "id"])
    op.create_index("ix_fulfillment_inventory_assignment", "fulfillment_inventory_items", ["store_id", "assigned_order_item_id"])

    op.create_table(
        "fulfillment_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("variant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("inventory_pool_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("fulfillment_mode", sa.String(length=50), nullable=False),
        sa.Column("state", sa.String(length=30), server_default="pending", nullable=False),
        sa.Column("workflow_step", sa.String(length=80), server_default="awaiting_payment", nullable=False),
        sa.Column("payment_confirmed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("required_customer_data", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("variant_snapshot", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("customer_instructions", sa.Text(), nullable=True),
        sa.Column("seller_instructions", sa.Text(), nullable=True),
        sa.Column("expected_delivery_minutes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("notification_priority", sa.String(length=20), server_default="NORMAL", nullable=False),
        sa.Column("capacity_source", sa.String(length=20), server_default="NONE", nullable=False),
        sa.Column("capacity_units", sa.Integer(), server_default="0", nullable=False),
        sa.Column("encrypted_delivery_payload", sa.Text(), nullable=True),
        sa.Column("encryption_key_version", sa.Integer(), nullable=True),
        sa.Column("delivery_token_hash", sa.String(length=64), nullable=True),
        sa.Column("delivery_token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivery_token_revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_revealed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(f"fulfillment_mode IN ({FULFILLMENT_MODES})", name="ck_fulfillment_jobs_mode_valid"),
        sa.CheckConstraint("state IN ('pending', 'awaiting_inventory', 'awaiting_seller', 'awaiting_customer', 'processing', 'prepared', 'delivered', 'completed', 'failed', 'cancelled')", name="ck_fulfillment_jobs_state_valid"),
        sa.CheckConstraint("capacity_source IN ('NONE', 'POOL', 'VARIANT')", name="ck_fulfillment_jobs_capacity_source_valid"),
        sa.CheckConstraint("capacity_units >= 0", name="ck_fulfillment_jobs_capacity_units_non_negative"),
        sa.CheckConstraint("(capacity_source = 'NONE' AND capacity_units = 0) OR (capacity_source = 'POOL' AND capacity_units > 0 AND inventory_pool_id IS NOT NULL) OR (capacity_source = 'VARIANT' AND capacity_units > 0)", name="ck_fulfillment_jobs_capacity_binding"),
        sa.CheckConstraint("quantity > 0", name="ck_fulfillment_jobs_quantity_positive"),
        sa.CheckConstraint("expected_delivery_minutes >= 0", name="ck_fulfillment_jobs_delivery_time_non_negative"),
        sa.CheckConstraint("notification_priority IN ('LOW', 'NORMAL', 'HIGH', 'URGENT')", name="ck_fulfillment_jobs_notification_priority_valid"),
        sa.CheckConstraint("encryption_key_version IS NULL OR encryption_key_version > 0", name="ck_fulfillment_jobs_key_version_positive"),
        sa.CheckConstraint("delivery_token_hash IS NULL OR delivery_token_hash ~ '^[0-9a-f]{64}$'", name="ck_fulfillment_jobs_delivery_token_hash_format"),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["order_id", "store_id"], ["orders.id", "orders.store_id"], name="fk_fulfillment_jobs_order_store"),
        sa.ForeignKeyConstraint(["order_item_id", "order_id", "store_id"], ["order_items.id", "order_items.order_id", "order_items.store_id"], name="fk_fulfillment_jobs_order_item_order_store"),
        sa.ForeignKeyConstraint(["order_item_id", "variant_id", "store_id"], ["order_items.id", "order_items.variant_id", "order_items.store_id"], name="fk_fulfillment_jobs_order_item_variant_store"),
        sa.ForeignKeyConstraint(["variant_id", "store_id"], ["product_variants.id", "product_variants.store_id"], name="fk_fulfillment_jobs_variant_store"),
        sa.ForeignKeyConstraint(["inventory_pool_id", "store_id"], ["inventory_pools.id", "inventory_pools.store_id"], name="fk_fulfillment_jobs_pool_store"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "store_id", name="uq_fulfillment_jobs_id_store_id"),
        sa.UniqueConstraint("id", "order_id", "order_item_id", "store_id", name="uq_fulfillment_jobs_id_order_item_store"),
        sa.UniqueConstraint("order_item_id", name="uq_fulfillment_jobs_order_item_id"),
    )
    op.create_index("ix_fulfillment_jobs_store_id", "fulfillment_jobs", ["store_id"])
    op.create_index("ix_fulfillment_jobs_delivery_token_hash", "fulfillment_jobs", ["delivery_token_hash"], postgresql_where=sa.text("delivery_token_hash IS NOT NULL"))
    op.create_index("ix_fulfillment_jobs_store_state_created", "fulfillment_jobs", ["store_id", "state", "created_at", "id"])
    op.create_index("ix_fulfillment_jobs_order", "fulfillment_jobs", ["store_id", "order_id"])

    op.create_table(
        "fulfillment_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_type", sa.String(length=20), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("from_state", sa.String(length=30), nullable=True),
        sa.Column("to_state", sa.String(length=30), nullable=True),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("actor_type IN ('system', 'seller', 'customer')", name="ck_fulfillment_events_actor_type_valid"),
        sa.ForeignKeyConstraint(["job_id", "order_id", "order_item_id", "store_id"], ["fulfillment_jobs.id", "fulfillment_jobs.order_id", "fulfillment_jobs.order_item_id", "fulfillment_jobs.store_id"], name="fk_fulfillment_events_job_order_item_store"),
        sa.ForeignKeyConstraint(["order_id", "store_id"], ["orders.id", "orders.store_id"], name="fk_fulfillment_events_order_store"),
        sa.ForeignKeyConstraint(["order_item_id", "store_id"], ["order_items.id", "order_items.store_id"], name="fk_fulfillment_events_order_item_store"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_fulfillment_events_store_id", "fulfillment_events", ["store_id"])
    op.create_index("ix_fulfillment_events_job_created", "fulfillment_events", ["job_id", "created_at", "id"])
    op.create_index("ix_fulfillment_events_store_created", "fulfillment_events", ["store_id", "created_at", "id"])

    op.execute(
        """
        CREATE FUNCTION reject_fulfillment_event_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'fulfillment_events is append-only';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_fulfillment_events_append_only
        BEFORE UPDATE OR DELETE ON fulfillment_events
        FOR EACH ROW EXECUTE FUNCTION reject_fulfillment_event_mutation()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_fulfillment_events_append_only ON fulfillment_events")
    op.execute("DROP FUNCTION IF EXISTS reject_fulfillment_event_mutation()")
    op.drop_table("fulfillment_events")
    op.drop_table("fulfillment_jobs")
    op.drop_table("fulfillment_inventory_items")

    op.drop_index("ix_order_items_variant_id", table_name="order_items")
    op.drop_index("ix_order_items_store_id", table_name="order_items")
    op.drop_constraint("fk_order_items_variant_product_store", "order_items", type_="foreignkey")
    op.drop_constraint("fk_order_items_product_store", "order_items", type_="foreignkey")
    op.drop_constraint("fk_order_items_order_store", "order_items", type_="foreignkey")
    op.drop_constraint("fk_order_items_store", "order_items", type_="foreignkey")
    op.drop_constraint("uq_order_items_id_variant_store", "order_items", type_="unique")
    op.drop_constraint("uq_order_items_id_order_store", "order_items", type_="unique")
    op.drop_constraint("uq_order_items_id_store_id", "order_items", type_="unique")
    op.create_foreign_key("order_items_product_id_fkey", "order_items", "products", ["product_id"], ["id"])
    op.create_foreign_key("order_items_order_id_fkey", "order_items", "orders", ["order_id"], ["id"])
    op.drop_column("order_items", "required_customer_data")
    op.drop_column("order_items", "variant_snapshot")
    op.drop_column("order_items", "variant_id")
    op.drop_column("order_items", "store_id")

    op.drop_table("product_variants")
    op.drop_table("inventory_pools")
    op.drop_constraint("uq_products_id_store_id", "products", type_="unique")
