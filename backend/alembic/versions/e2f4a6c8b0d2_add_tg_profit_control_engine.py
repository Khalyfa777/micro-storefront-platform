"""add TG Digital Hub premium profit control engine

Revision ID: e2f4a6c8b0d2
Revises: d1e3f5a7b9c2
Create Date: 2026-08-31
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "e2f4a6c8b0d2"
down_revision: str | None = "d1e3f5a7b9c2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TG_STORE = "147697e3-fe24-4e03-aae7-a335013d2aa4"


def upgrade() -> None:
    op.create_table(
        "product_cost_rules",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("variant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("unit_cost", sa.Numeric(12, 2), nullable=False),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=sa.text("'GHS'"),
            nullable=False,
        ),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"store_id = '{TG_STORE}'::uuid",
            name="ck_product_cost_rules_tg_store",
        ),
        sa.CheckConstraint(
            "unit_cost >= 0 AND unit_cost < 'Infinity'::numeric",
            name="ck_product_cost_rules_unit_cost_valid",
        ),
        sa.CheckConstraint(
            "currency = 'GHS'",
            name="ck_product_cost_rules_currency_ghs",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["product_id", "store_id"],
            ["products.id", "products.store_id"],
            name="fk_product_cost_rules_product_store",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["variant_id", "product_id", "store_id"],
            [
                "product_variants.id",
                "product_variants.product_id",
                "product_variants.store_id",
            ],
            name="fk_product_cost_rules_variant_product_store",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_product_cost_rules_store_id",
        "product_cost_rules",
        ["store_id"],
    )
    op.create_index(
        "ix_product_cost_rules_product_id",
        "product_cost_rules",
        ["product_id"],
    )
    op.create_index(
        "ix_product_cost_rules_variant_id",
        "product_cost_rules",
        ["variant_id"],
    )
    op.create_index(
        "ix_product_cost_rules_lookup",
        "product_cost_rules",
        ["store_id", "product_id", "variant_id", "effective_from"],
    )
    op.create_index(
        "uq_product_cost_rules_product_effective",
        "product_cost_rules",
        ["store_id", "product_id", "effective_from"],
        unique=True,
        postgresql_where=sa.text("variant_id IS NULL"),
    )
    op.create_index(
        "uq_product_cost_rules_variant_effective",
        "product_cost_rules",
        ["store_id", "product_id", "variant_id", "effective_from"],
        unique=True,
        postgresql_where=sa.text("variant_id IS NOT NULL"),
    )

    op.create_table(
        "profit_ledger_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entry_type", sa.String(length=20), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("revenue_delta", sa.Numeric(14, 2), nullable=False),
        sa.Column("cogs_delta", sa.Numeric(14, 2), nullable=False),
        sa.Column(
            "affiliate_commission_delta",
            sa.Numeric(14, 2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "payment_fee_delta",
            sa.Numeric(14, 2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "other_cost_delta",
            sa.Numeric(14, 2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("profit_delta", sa.Numeric(14, 2), nullable=False),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=sa.text("'GHS'"),
            nullable=False,
        ),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "entry_metadata",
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
        sa.CheckConstraint(
            f"store_id = '{TG_STORE}'::uuid",
            name="ck_profit_ledger_entries_tg_store",
        ),
        sa.CheckConstraint(
            "entry_type IN ('realization', 'refund', 'adjustment')",
            name="ck_profit_ledger_entries_type_valid",
        ),
        sa.CheckConstraint(
            "currency = 'GHS'",
            name="ck_profit_ledger_entries_currency_ghs",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "store_id"],
            ["orders.id", "orders.store_id"],
            name="fk_profit_ledger_entries_order_store",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "idempotency_key",
            name="uq_profit_ledger_entries_idempotency_key",
        ),
        sa.UniqueConstraint(
            "id",
            "store_id",
            name="uq_profit_ledger_entries_id_store_id",
        ),
    )
    op.create_index(
        "ix_profit_ledger_entries_store_id",
        "profit_ledger_entries",
        ["store_id"],
    )
    op.create_index(
        "ix_profit_ledger_entries_order_id",
        "profit_ledger_entries",
        ["order_id"],
    )
    op.create_index(
        "ix_profit_ledger_entries_occurred_at",
        "profit_ledger_entries",
        ["occurred_at"],
    )
    op.create_index(
        "uq_profit_ledger_realization_order",
        "profit_ledger_entries",
        ["store_id", "order_id"],
        unique=True,
        postgresql_where=sa.text("entry_type = 'realization'"),
    )
    op.create_index(
        "ix_profit_ledger_store_occurred",
        "profit_ledger_entries",
        ["store_id", "occurred_at", "id"],
    )

    op.create_table(
        "profit_ledger_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entry_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("variant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("cost_rule_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_name_snapshot", sa.String(length=255), nullable=False),
        sa.Column("variant_name_snapshot", sa.String(length=160), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_revenue_snapshot", sa.Numeric(14, 2), nullable=False),
        sa.Column("revenue_snapshot", sa.Numeric(14, 2), nullable=False),
        sa.Column("unit_cost_snapshot", sa.Numeric(14, 2), nullable=False),
        sa.Column("cogs_snapshot", sa.Numeric(14, 2), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"store_id = '{TG_STORE}'::uuid",
            name="ck_profit_ledger_lines_tg_store",
        ),
        sa.CheckConstraint(
            "quantity > 0",
            name="ck_profit_ledger_lines_quantity_positive",
        ),
        sa.CheckConstraint(
            "unit_revenue_snapshot >= 0 "
            "AND revenue_snapshot >= 0 "
            "AND unit_cost_snapshot >= 0 "
            "AND cogs_snapshot >= 0",
            name="ck_profit_ledger_lines_amounts_non_negative",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["entry_id", "store_id"],
            ["profit_ledger_entries.id", "profit_ledger_entries.store_id"],
            name="fk_profit_ledger_lines_entry_store",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["order_item_id", "order_id", "store_id"],
            ["order_items.id", "order_items.order_id", "order_items.store_id"],
            name="fk_profit_ledger_lines_order_item_store",
        ),
        sa.ForeignKeyConstraint(
            ["product_id", "store_id"],
            ["products.id", "products.store_id"],
            name="fk_profit_ledger_lines_product_store",
        ),
        sa.ForeignKeyConstraint(
            ["cost_rule_id"],
            ["product_cost_rules.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_profit_ledger_lines_store_id",
        "profit_ledger_lines",
        ["store_id"],
    )
    op.create_index(
        "ix_profit_ledger_lines_entry_id",
        "profit_ledger_lines",
        ["entry_id"],
    )
    op.create_index(
        "ix_profit_ledger_lines_order_id",
        "profit_ledger_lines",
        ["order_id"],
    )
    op.create_index(
        "ix_profit_ledger_lines_order_item_id",
        "profit_ledger_lines",
        ["order_item_id"],
    )
    op.create_index(
        "ix_profit_ledger_lines_product_id",
        "profit_ledger_lines",
        ["product_id"],
    )
    op.create_index(
        "ix_profit_ledger_lines_variant_id",
        "profit_ledger_lines",
        ["variant_id"],
    )
    op.create_index(
        "ix_profit_ledger_lines_store_product",
        "profit_ledger_lines",
        ["store_id", "product_id", "variant_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_profit_ledger_lines_store_product",
        table_name="profit_ledger_lines",
    )
    op.drop_index(
        "ix_profit_ledger_lines_variant_id",
        table_name="profit_ledger_lines",
    )
    op.drop_index(
        "ix_profit_ledger_lines_product_id",
        table_name="profit_ledger_lines",
    )
    op.drop_index(
        "ix_profit_ledger_lines_order_item_id",
        table_name="profit_ledger_lines",
    )
    op.drop_index(
        "ix_profit_ledger_lines_order_id",
        table_name="profit_ledger_lines",
    )
    op.drop_index(
        "ix_profit_ledger_lines_entry_id",
        table_name="profit_ledger_lines",
    )
    op.drop_index(
        "ix_profit_ledger_lines_store_id",
        table_name="profit_ledger_lines",
    )
    op.drop_table("profit_ledger_lines")

    op.drop_index(
        "ix_profit_ledger_store_occurred",
        table_name="profit_ledger_entries",
    )
    op.drop_index(
        "uq_profit_ledger_realization_order",
        table_name="profit_ledger_entries",
    )
    op.drop_index(
        "ix_profit_ledger_entries_occurred_at",
        table_name="profit_ledger_entries",
    )
    op.drop_index(
        "ix_profit_ledger_entries_order_id",
        table_name="profit_ledger_entries",
    )
    op.drop_index(
        "ix_profit_ledger_entries_store_id",
        table_name="profit_ledger_entries",
    )
    op.drop_table("profit_ledger_entries")

    op.drop_index(
        "uq_product_cost_rules_variant_effective",
        table_name="product_cost_rules",
    )
    op.drop_index(
        "uq_product_cost_rules_product_effective",
        table_name="product_cost_rules",
    )
    op.drop_index(
        "ix_product_cost_rules_lookup",
        table_name="product_cost_rules",
    )
    op.drop_index(
        "ix_product_cost_rules_variant_id",
        table_name="product_cost_rules",
    )
    op.drop_index(
        "ix_product_cost_rules_product_id",
        table_name="product_cost_rules",
    )
    op.drop_index(
        "ix_product_cost_rules_store_id",
        table_name="product_cost_rules",
    )
    op.drop_table("product_cost_rules")
