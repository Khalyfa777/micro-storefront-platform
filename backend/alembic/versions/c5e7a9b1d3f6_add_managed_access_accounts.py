"""Add provider-neutral managed-access account allocation.

Revision ID: c5e7a9b1d3f6
Revises: b3d5f7a9c1e4
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c5e7a9b1d3f6"
down_revision: str | None = "b3d5f7a9c1e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "managed_access_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("variant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "inventory_pool_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column(
            "account_capacity",
            sa.Integer(),
            server_default="9",
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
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
            name="uq_managed_access_configs_id_store_id",
        ),
        sa.UniqueConstraint(
            "store_id",
            "variant_id",
            name="uq_managed_access_configs_store_variant",
        ),
        sa.ForeignKeyConstraint(
            ["variant_id", "store_id"],
            ["product_variants.id", "product_variants.store_id"],
            name="fk_managed_access_configs_variant_store",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["inventory_pool_id", "store_id"],
            ["inventory_pools.id", "inventory_pools.store_id"],
            name="fk_managed_access_configs_pool_store",
        ),
        sa.CheckConstraint(
            "provider <> ''",
            name="ck_managed_access_configs_provider_nonempty",
        ),
        sa.CheckConstraint(
            "account_capacity > 0",
            name="ck_managed_access_configs_account_capacity_positive",
        ),
    )
    op.create_index(
        "ix_managed_access_configs_store_id",
        "managed_access_configs",
        ["store_id"],
    )
    op.create_index(
        "ix_managed_access_configs_variant_id",
        "managed_access_configs",
        ["variant_id"],
    )
    op.create_index(
        "ix_managed_access_configs_inventory_pool_id",
        "managed_access_configs",
        ["inventory_pool_id"],
    )
    op.create_index(
        "ix_managed_access_configs_store_active",
        "managed_access_configs",
        ["store_id", "is_active", "provider"],
    )

    op.create_table(
        "managed_access_accounts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("config_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("encrypted_identifier", sa.Text(), nullable=False),
        sa.Column(
            "identifier_fingerprint",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column("identifier_hint", sa.String(length=160), nullable=False),
        sa.Column(
            "encryption_key_version",
            sa.Integer(),
            server_default="1",
            nullable=False,
        ),
        sa.Column(
            "capacity_total",
            sa.Integer(),
            server_default="9",
            nullable=False,
        ),
        sa.Column(
            "legacy_occupied_slots",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "capacity_reserved",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "capacity_allocated",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "subscription_status",
            sa.String(length=20),
            server_default="active",
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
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
            name="uq_managed_access_accounts_id_store_id",
        ),
        sa.UniqueConstraint(
            "config_id",
            "identifier_fingerprint",
            name="uq_managed_access_accounts_config_identifier",
        ),
        sa.ForeignKeyConstraint(
            ["config_id", "store_id"],
            ["managed_access_configs.id", "managed_access_configs.store_id"],
            name="fk_managed_access_accounts_config_store",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "capacity_total > 0",
            name="ck_managed_access_accounts_capacity_positive",
        ),
        sa.CheckConstraint(
            "legacy_occupied_slots >= 0 "
            "AND capacity_reserved >= 0 "
            "AND capacity_allocated >= 0",
            name="ck_managed_access_accounts_counters_non_negative",
        ),
        sa.CheckConstraint(
            "legacy_occupied_slots + capacity_reserved + capacity_allocated "
            "<= capacity_total",
            name="ck_managed_access_accounts_capacity_not_oversold",
        ),
        sa.CheckConstraint(
            "subscription_status IN "
            "('active', 'paused', 'expired', 'disabled')",
            name="ck_managed_access_accounts_subscription_status",
        ),
        sa.CheckConstraint(
            "identifier_fingerprint ~ '^[0-9a-f]{64}$'",
            name="ck_managed_access_accounts_fingerprint_format",
        ),
        sa.CheckConstraint(
            "encryption_key_version > 0",
            name="ck_managed_access_accounts_key_version_positive",
        ),
    )
    op.create_index(
        "ix_managed_access_accounts_store_id",
        "managed_access_accounts",
        ["store_id"],
    )
    op.create_index(
        "ix_managed_access_accounts_config_id",
        "managed_access_accounts",
        ["config_id"],
    )
    op.create_index(
        "ix_managed_access_accounts_config_eligible",
        "managed_access_accounts",
        ["config_id", "is_active", "subscription_status"],
    )
    op.create_index(
        "ix_managed_access_accounts_store_status",
        "managed_access_accounts",
        ["store_id", "subscription_status", "is_active"],
    )

    op.create_table(
        "managed_access_assignments",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("config_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "units",
            sa.Integer(),
            server_default="1",
            nullable=False,
        ),
        sa.Column(
            "state",
            sa.String(length=20),
            server_default="reserved",
            nullable=False,
        ),
        sa.Column(
            "reserved_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("reserved_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("allocated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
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
            "store_id",
            "job_id",
            name="uq_managed_access_assignments_store_job",
        ),
        sa.ForeignKeyConstraint(
            ["config_id", "store_id"],
            ["managed_access_configs.id", "managed_access_configs.store_id"],
            name="fk_managed_access_assignments_config_store",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "store_id"],
            ["managed_access_accounts.id", "managed_access_accounts.store_id"],
            name="fk_managed_access_assignments_account_store",
        ),
        sa.ForeignKeyConstraint(
            ["job_id", "store_id"],
            ["fulfillment_jobs.id", "fulfillment_jobs.store_id"],
            name="fk_managed_access_assignments_job_store",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "store_id"],
            ["orders.id", "orders.store_id"],
            name="fk_managed_access_assignments_order_store",
        ),
        sa.ForeignKeyConstraint(
            ["order_item_id", "order_id", "store_id"],
            ["order_items.id", "order_items.order_id", "order_items.store_id"],
            name="fk_managed_access_assignments_order_item_store",
        ),
        sa.CheckConstraint(
            "units > 0",
            name="ck_managed_access_assignments_units_positive",
        ),
        sa.CheckConstraint(
            "state IN ('reserved', 'allocated', 'released')",
            name="ck_managed_access_assignments_state",
        ),
    )
    op.create_index(
        "ix_managed_access_assignments_store_id",
        "managed_access_assignments",
        ["store_id"],
    )
    op.create_index(
        "ix_managed_access_assignments_config_id",
        "managed_access_assignments",
        ["config_id"],
    )
    op.create_index(
        "ix_managed_access_assignments_account_id",
        "managed_access_assignments",
        ["account_id"],
    )
    op.create_index(
        "ix_managed_access_assignments_job_id",
        "managed_access_assignments",
        ["job_id"],
    )
    op.create_index(
        "ix_managed_access_assignments_order_id",
        "managed_access_assignments",
        ["order_id"],
    )
    op.create_index(
        "ix_managed_access_assignments_order_item_id",
        "managed_access_assignments",
        ["order_item_id"],
    )
    op.create_index(
        "ix_managed_access_assignments_account_state",
        "managed_access_assignments",
        ["account_id", "state"],
    )
    op.create_index(
        "ix_managed_access_assignments_store_order",
        "managed_access_assignments",
        ["store_id", "order_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_managed_access_assignments_store_order",
        table_name="managed_access_assignments",
    )
    op.drop_index(
        "ix_managed_access_assignments_account_state",
        table_name="managed_access_assignments",
    )
    op.drop_index(
        "ix_managed_access_assignments_order_item_id",
        table_name="managed_access_assignments",
    )
    op.drop_index(
        "ix_managed_access_assignments_order_id",
        table_name="managed_access_assignments",
    )
    op.drop_index(
        "ix_managed_access_assignments_job_id",
        table_name="managed_access_assignments",
    )
    op.drop_index(
        "ix_managed_access_assignments_account_id",
        table_name="managed_access_assignments",
    )
    op.drop_index(
        "ix_managed_access_assignments_config_id",
        table_name="managed_access_assignments",
    )
    op.drop_index(
        "ix_managed_access_assignments_store_id",
        table_name="managed_access_assignments",
    )
    op.drop_table("managed_access_assignments")

    op.drop_index(
        "ix_managed_access_accounts_store_status",
        table_name="managed_access_accounts",
    )
    op.drop_index(
        "ix_managed_access_accounts_config_eligible",
        table_name="managed_access_accounts",
    )
    op.drop_index(
        "ix_managed_access_accounts_config_id",
        table_name="managed_access_accounts",
    )
    op.drop_index(
        "ix_managed_access_accounts_store_id",
        table_name="managed_access_accounts",
    )
    op.drop_table("managed_access_accounts")

    op.drop_index(
        "ix_managed_access_configs_store_active",
        table_name="managed_access_configs",
    )
    op.drop_index(
        "ix_managed_access_configs_inventory_pool_id",
        table_name="managed_access_configs",
    )
    op.drop_index(
        "ix_managed_access_configs_variant_id",
        table_name="managed_access_configs",
    )
    op.drop_index(
        "ix_managed_access_configs_store_id",
        table_name="managed_access_configs",
    )
    op.drop_table("managed_access_configs")
