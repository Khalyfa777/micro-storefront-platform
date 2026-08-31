'''add tg partner data foundation

Revision ID: d5f7a9b1c3e6
Revises: c3e5f7a9b1d4
Create Date: 2026-08-18
'''

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d5f7a9b1c3e6"
down_revision: Union[str, None] = "c3e5f7a9b1d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_TG_STORE_CHECK = (
    "store_id = '147697e3-fe24-4e03-aae7-a335013d2aa4'::uuid"
)


def upgrade() -> None:
    op.create_table(
        "partner_accounts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("partner_type", sa.String(length=20), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column("referral_code", sa.String(length=24), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("contact_email", sa.String(length=255), nullable=False),
        sa.Column("contact_phone", sa.String(length=12), nullable=True),
        sa.Column("payout_name", sa.String(length=160), nullable=True),
        sa.Column("payout_network", sa.String(length=30), nullable=True),
        sa.Column("payout_phone", sa.String(length=12), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            _TG_STORE_CHECK,
            name="ck_partner_accounts_tg_store",
        ),
        sa.CheckConstraint(
            "partner_type IN ('affiliate', 'reseller')",
            name="ck_partner_accounts_type_valid",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'active', 'suspended')",
            name="ck_partner_accounts_status_valid",
        ),
        sa.CheckConstraint(
            "referral_code = upper(referral_code) "
            "AND referral_code ~ '^[A-Z0-9][A-Z0-9_-]{3,23}$'",
            name="ck_partner_accounts_referral_code_valid",
        ),
        sa.CheckConstraint(
            "contact_phone IS NULL OR "
            "contact_phone ~ '^233[25][0-9]{8}$'",
            name="ck_partner_accounts_contact_phone_ghana",
        ),
        sa.CheckConstraint(
            "payout_phone IS NULL OR "
            "payout_phone ~ '^233[25][0-9]{8}$'",
            name="ck_partner_accounts_payout_phone_ghana",
        ),
        sa.CheckConstraint(
            "(payout_name IS NULL AND payout_network IS NULL "
            "AND payout_phone IS NULL) OR "
            "(payout_name IS NOT NULL AND payout_network IS NOT NULL "
            "AND payout_phone IS NOT NULL)",
            name="ck_partner_accounts_payout_shape",
        ),
        sa.CheckConstraint(
            "(status = 'pending' AND approved_at IS NULL "
            "AND suspended_at IS NULL) OR "
            "(status = 'active' AND approved_at IS NOT NULL "
            "AND suspended_at IS NULL) OR "
            "(status = 'suspended' AND approved_at IS NOT NULL "
            "AND suspended_at IS NOT NULL)",
            name="ck_partner_accounts_status_timestamps",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name="fk_partner_accounts_store_id_stores",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_partner_accounts"),
        sa.UniqueConstraint(
            "id",
            "store_id",
            name="uq_partner_accounts_id_store_id",
        ),
        sa.UniqueConstraint(
            "store_id",
            "referral_code",
            name="uq_partner_accounts_store_referral_code",
        ),
    )
    op.create_index(
        "ix_partner_accounts_store_id",
        "partner_accounts",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_accounts_store_status_type",
        "partner_accounts",
        ["store_id", "status", "partner_type"],
        unique=False,
    )

    op.create_table(
        "partner_product_rules",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("partner_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("variant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("affiliate_commission_type", sa.String(length=20), nullable=True),
        sa.Column("affiliate_commission_value", sa.Numeric(12, 2), nullable=True),
        sa.Column("reseller_price", sa.Numeric(12, 2), nullable=True),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=sa.text("'GHS'"),
            nullable=False,
        ),
        sa.Column(
            "version",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            _TG_STORE_CHECK,
            name="ck_partner_product_rules_tg_store",
        ),
        sa.CheckConstraint(
            "(affiliate_commission_type IS NULL "
            "AND affiliate_commission_value IS NULL) OR "
            "(affiliate_commission_type = 'fixed' "
            "AND affiliate_commission_value > 0 "
            "AND affiliate_commission_value < 'Infinity'::numeric) OR "
            "(affiliate_commission_type = 'percentage' "
            "AND affiliate_commission_value > 0 "
            "AND affiliate_commission_value <= 100)",
            name="ck_partner_product_rules_affiliate_commission_valid",
        ),
        sa.CheckConstraint(
            "reseller_price IS NULL OR "
            "(reseller_price > 0 "
            "AND reseller_price < 'Infinity'::numeric)",
            name="ck_partner_product_rules_reseller_price_valid",
        ),
        sa.CheckConstraint(
            "affiliate_commission_value IS NOT NULL "
            "OR reseller_price IS NOT NULL",
            name="ck_partner_product_rules_has_value",
        ),
        sa.CheckConstraint(
            "currency = 'GHS'",
            name="ck_partner_product_rules_currency_ghs",
        ),
        sa.CheckConstraint(
            "version >= 1",
            name="ck_partner_product_rules_version_positive",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name="fk_partner_product_rules_store_id_stores",
        ),
        sa.ForeignKeyConstraint(
            ["partner_id", "store_id"],
            ["partner_accounts.id", "partner_accounts.store_id"],
            name="fk_partner_product_rules_partner_store",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["product_id", "store_id"],
            ["products.id", "products.store_id"],
            name="fk_partner_product_rules_product_store",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["variant_id", "product_id", "store_id"],
            [
                "product_variants.id",
                "product_variants.product_id",
                "product_variants.store_id",
            ],
            name="fk_partner_product_rules_variant_product_store",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_partner_product_rules"),
    )
    op.create_index(
        "ix_partner_product_rules_store_id",
        "partner_product_rules",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_product_rules_partner_id",
        "partner_product_rules",
        ["partner_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_product_rules_product_id",
        "partner_product_rules",
        ["product_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_product_rules_variant_id",
        "partner_product_rules",
        ["variant_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_product_rules_store_active",
        "partner_product_rules",
        ["store_id", "is_active"],
        unique=False,
    )
    op.create_index(
        "uq_partner_product_rules_global_product_version",
        "partner_product_rules",
        ["store_id", "product_id", "version"],
        unique=True,
        postgresql_where=sa.text(
            "partner_id IS NULL AND variant_id IS NULL"
        ),
    )
    op.create_index(
        "uq_partner_product_rules_global_variant_version",
        "partner_product_rules",
        ["store_id", "product_id", "variant_id", "version"],
        unique=True,
        postgresql_where=sa.text(
            "partner_id IS NULL AND variant_id IS NOT NULL"
        ),
    )
    op.create_index(
        "uq_partner_product_rules_partner_product_version",
        "partner_product_rules",
        ["store_id", "partner_id", "product_id", "version"],
        unique=True,
        postgresql_where=sa.text(
            "partner_id IS NOT NULL AND variant_id IS NULL"
        ),
    )
    op.create_index(
        "uq_partner_product_rules_partner_variant_version",
        "partner_product_rules",
        ["store_id", "partner_id", "product_id", "variant_id", "version"],
        unique=True,
        postgresql_where=sa.text(
            "partner_id IS NOT NULL AND variant_id IS NOT NULL"
        ),
    )
    op.create_index(
        "uq_partner_product_rules_active_global_product",
        "partner_product_rules",
        ["store_id", "product_id"],
        unique=True,
        postgresql_where=sa.text(
            "partner_id IS NULL AND variant_id IS NULL "
            "AND is_active IS TRUE"
        ),
    )
    op.create_index(
        "uq_partner_product_rules_active_global_variant",
        "partner_product_rules",
        ["store_id", "product_id", "variant_id"],
        unique=True,
        postgresql_where=sa.text(
            "partner_id IS NULL AND variant_id IS NOT NULL "
            "AND is_active IS TRUE"
        ),
    )
    op.create_index(
        "uq_partner_product_rules_active_partner_product",
        "partner_product_rules",
        ["store_id", "partner_id", "product_id"],
        unique=True,
        postgresql_where=sa.text(
            "partner_id IS NOT NULL AND variant_id IS NULL "
            "AND is_active IS TRUE"
        ),
    )
    op.create_index(
        "uq_partner_product_rules_active_partner_variant",
        "partner_product_rules",
        ["store_id", "partner_id", "product_id", "variant_id"],
        unique=True,
        postgresql_where=sa.text(
            "partner_id IS NOT NULL AND variant_id IS NOT NULL "
            "AND is_active IS TRUE"
        ),
    )

    op.create_table(
        "partner_order_attributions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("partner_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("partner_type_snapshot", sa.String(length=20), nullable=False),
        sa.Column("referral_code_snapshot", sa.String(length=24), nullable=False),
        sa.Column("attribution_source", sa.String(length=30), nullable=False),
        sa.Column("commission_amount_snapshot", sa.Numeric(12, 2), nullable=True),
        sa.Column(
            "reseller_wholesale_total_snapshot",
            sa.Numeric(12, 2),
            nullable=True,
        ),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=sa.text("'GHS'"),
            nullable=False,
        ),
        sa.Column(
            "rule_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "attributed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            _TG_STORE_CHECK,
            name="ck_partner_order_attributions_tg_store",
        ),
        sa.CheckConstraint(
            "partner_type_snapshot IN ('affiliate', 'reseller')",
            name="ck_partner_order_attributions_type_valid",
        ),
        sa.CheckConstraint(
            "referral_code_snapshot = upper(referral_code_snapshot) "
            "AND referral_code_snapshot ~ '^[A-Z0-9][A-Z0-9_-]{3,23}$'",
            name="ck_partner_order_attributions_referral_code_valid",
        ),
        sa.CheckConstraint(
            "char_length(attribution_source) BETWEEN 2 AND 30",
            name="ck_partner_order_attributions_source_length",
        ),
        sa.CheckConstraint(
            "currency = 'GHS'",
            name="ck_partner_order_attributions_currency_ghs",
        ),
        sa.CheckConstraint(
            "(partner_type_snapshot = 'affiliate' "
            "AND commission_amount_snapshot IS NOT NULL "
            "AND commission_amount_snapshot >= 0 "
            "AND commission_amount_snapshot < 'Infinity'::numeric "
            "AND reseller_wholesale_total_snapshot IS NULL) OR "
            "(partner_type_snapshot = 'reseller' "
            "AND commission_amount_snapshot IS NULL "
            "AND reseller_wholesale_total_snapshot IS NOT NULL "
            "AND reseller_wholesale_total_snapshot > 0 "
            "AND reseller_wholesale_total_snapshot < 'Infinity'::numeric)",
            name="ck_partner_order_attributions_snapshot_shape",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name="fk_partner_order_attributions_store_id_stores",
        ),
        sa.ForeignKeyConstraint(
            ["partner_id", "store_id"],
            ["partner_accounts.id", "partner_accounts.store_id"],
            name="fk_partner_order_attributions_partner_store",
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "store_id"],
            ["orders.id", "orders.store_id"],
            name="fk_partner_order_attributions_order_store",
        ),
        sa.PrimaryKeyConstraint(
            "id",
            name="pk_partner_order_attributions",
        ),
        sa.UniqueConstraint(
            "order_id",
            name="uq_partner_order_attributions_order_id",
        ),
        sa.UniqueConstraint(
            "id",
            "partner_id",
            "store_id",
            name="uq_partner_order_attributions_id_partner_store",
        ),
    )
    op.create_index(
        "ix_partner_order_attributions_store_id",
        "partner_order_attributions",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_order_attributions_order_id",
        "partner_order_attributions",
        ["order_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_order_attributions_partner_id",
        "partner_order_attributions",
        ["partner_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_order_attributions_partner_created",
        "partner_order_attributions",
        ["partner_id", "attributed_at"],
        unique=False,
    )

    op.create_table(
        "partner_withdrawals",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("partner_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=sa.text("'GHS'"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'requested'"),
            nullable=False,
        ),
        sa.Column("payout_name", sa.String(length=160), nullable=False),
        sa.Column("payout_network", sa.String(length=30), nullable=False),
        sa.Column("payout_phone", sa.String(length=12), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column(
            "reviewed_by_user_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column(
            "momo_transaction_reference",
            sa.String(length=160),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            _TG_STORE_CHECK,
            name="ck_partner_withdrawals_tg_store",
        ),
        sa.CheckConstraint(
            "status IN ('requested', 'approved', 'rejected', 'paid')",
            name="ck_partner_withdrawals_status_valid",
        ),
        sa.CheckConstraint(
            "amount > 0 AND amount < 'Infinity'::numeric",
            name="ck_partner_withdrawals_amount_positive_finite",
        ),
        sa.CheckConstraint(
            "currency = 'GHS'",
            name="ck_partner_withdrawals_currency_ghs",
        ),
        sa.CheckConstraint(
            "payout_phone ~ '^233[25][0-9]{8}$'",
            name="ck_partner_withdrawals_payout_phone_ghana",
        ),
        sa.CheckConstraint(
            "char_length(idempotency_key) BETWEEN 16 AND 128",
            name="ck_partner_withdrawals_idempotency_key_length",
        ),
        sa.CheckConstraint(
            "(status = 'requested' "
            "AND reviewed_at IS NULL "
            "AND paid_at IS NULL "
            "AND momo_transaction_reference IS NULL) OR "
            "(status = 'approved' "
            "AND reviewed_at IS NOT NULL "
            "AND paid_at IS NULL "
            "AND momo_transaction_reference IS NULL) OR "
            "(status = 'rejected' "
            "AND reviewed_at IS NOT NULL "
            "AND paid_at IS NULL "
            "AND momo_transaction_reference IS NULL "
            "AND rejection_reason IS NOT NULL) OR "
            "(status = 'paid' "
            "AND reviewed_at IS NOT NULL "
            "AND paid_at IS NOT NULL "
            "AND momo_transaction_reference IS NOT NULL)",
            name="ck_partner_withdrawals_status_shape",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name="fk_partner_withdrawals_store_id_stores",
        ),
        sa.ForeignKeyConstraint(
            ["partner_id", "store_id"],
            ["partner_accounts.id", "partner_accounts.store_id"],
            name="fk_partner_withdrawals_partner_store",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by_user_id"],
            ["users.id"],
            name="fk_partner_withdrawals_reviewed_by_user_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_partner_withdrawals"),
        sa.UniqueConstraint(
            "id",
            "partner_id",
            "store_id",
            name="uq_partner_withdrawals_id_partner_store",
        ),
        sa.UniqueConstraint(
            "store_id",
            "partner_id",
            "idempotency_key",
            name="uq_partner_withdrawals_partner_idempotency",
        ),
    )
    op.create_index(
        "ix_partner_withdrawals_store_id",
        "partner_withdrawals",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_withdrawals_partner_id",
        "partner_withdrawals",
        ["partner_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_withdrawals_reviewed_by_user_id",
        "partner_withdrawals",
        ["reviewed_by_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_withdrawals_partner_status_created",
        "partner_withdrawals",
        ["partner_id", "status", "created_at"],
        unique=False,
    )
    op.create_index(
        "uq_partner_withdrawals_momo_reference",
        "partner_withdrawals",
        ["store_id", "momo_transaction_reference"],
        unique=True,
        postgresql_where=sa.text(
            "momo_transaction_reference IS NOT NULL"
        ),
    )

    op.create_table(
        "partner_ledger_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("store_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("partner_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "order_attribution_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column("withdrawal_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("entry_type", sa.String(length=30), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=sa.text("'GHS'"),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("source_reference", sa.String(length=255), nullable=True),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            _TG_STORE_CHECK,
            name="ck_partner_ledger_entries_tg_store",
        ),
        sa.CheckConstraint(
            "entry_type IN ("
            "'commission_credit', 'commission_reversal', "
            "'withdrawal_debit', 'withdrawal_reversal', "
            "'adjustment_credit', 'adjustment_debit'"
            ")",
            name="ck_partner_ledger_entries_type_valid",
        ),
        sa.CheckConstraint(
            "amount <> 0 AND abs(amount) < 'Infinity'::numeric",
            name="ck_partner_ledger_entries_amount_nonzero_finite",
        ),
        sa.CheckConstraint(
            "(entry_type IN ("
            "'commission_credit', 'withdrawal_reversal', "
            "'adjustment_credit'"
            ") AND amount > 0) OR "
            "(entry_type IN ("
            "'commission_reversal', 'withdrawal_debit', "
            "'adjustment_debit'"
            ") AND amount < 0)",
            name="ck_partner_ledger_entries_amount_sign",
        ),
        sa.CheckConstraint(
            "currency = 'GHS'",
            name="ck_partner_ledger_entries_currency_ghs",
        ),
        sa.CheckConstraint(
            "char_length(idempotency_key) BETWEEN 16 AND 128",
            name="ck_partner_ledger_entries_idempotency_key_length",
        ),
        sa.CheckConstraint(
            "(entry_type IN ('commission_credit', 'commission_reversal') "
            "AND order_attribution_id IS NOT NULL "
            "AND withdrawal_id IS NULL) OR "
            "(entry_type IN ('withdrawal_debit', 'withdrawal_reversal') "
            "AND order_attribution_id IS NULL "
            "AND withdrawal_id IS NOT NULL) OR "
            "(entry_type IN ('adjustment_credit', 'adjustment_debit') "
            "AND order_attribution_id IS NULL "
            "AND withdrawal_id IS NULL)",
            name="ck_partner_ledger_entries_source_shape",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["stores.id"],
            name="fk_partner_ledger_entries_store_id_stores",
        ),
        sa.ForeignKeyConstraint(
            ["partner_id", "store_id"],
            ["partner_accounts.id", "partner_accounts.store_id"],
            name="fk_partner_ledger_entries_partner_store",
        ),
        sa.ForeignKeyConstraint(
            ["order_attribution_id", "partner_id", "store_id"],
            [
                "partner_order_attributions.id",
                "partner_order_attributions.partner_id",
                "partner_order_attributions.store_id",
            ],
            name="fk_partner_ledger_entries_attribution_partner_store",
        ),
        sa.ForeignKeyConstraint(
            ["withdrawal_id", "partner_id", "store_id"],
            [
                "partner_withdrawals.id",
                "partner_withdrawals.partner_id",
                "partner_withdrawals.store_id",
            ],
            name="fk_partner_ledger_entries_withdrawal_partner_store",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_partner_ledger_entries_created_by_user_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_partner_ledger_entries"),
        sa.UniqueConstraint(
            "store_id",
            "partner_id",
            "idempotency_key",
            name="uq_partner_ledger_entries_partner_idempotency",
        ),
    )
    op.create_index(
        "ix_partner_ledger_entries_store_id",
        "partner_ledger_entries",
        ["store_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_ledger_entries_partner_id",
        "partner_ledger_entries",
        ["partner_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_ledger_entries_order_attribution_id",
        "partner_ledger_entries",
        ["order_attribution_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_ledger_entries_withdrawal_id",
        "partner_ledger_entries",
        ["withdrawal_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_ledger_entries_created_by_user_id",
        "partner_ledger_entries",
        ["created_by_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_ledger_entries_partner_created",
        "partner_ledger_entries",
        ["partner_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "uq_partner_ledger_commission_credit_attribution",
        "partner_ledger_entries",
        ["order_attribution_id"],
        unique=True,
        postgresql_where=sa.text(
            "entry_type = 'commission_credit'"
        ),
    )
    op.create_index(
        "uq_partner_ledger_commission_reversal_attribution",
        "partner_ledger_entries",
        ["order_attribution_id"],
        unique=True,
        postgresql_where=sa.text(
            "entry_type = 'commission_reversal'"
        ),
    )
    op.create_index(
        "uq_partner_ledger_withdrawal_debit",
        "partner_ledger_entries",
        ["withdrawal_id"],
        unique=True,
        postgresql_where=sa.text(
            "entry_type = 'withdrawal_debit'"
        ),
    )
    op.create_index(
        "uq_partner_ledger_withdrawal_reversal",
        "partner_ledger_entries",
        ["withdrawal_id"],
        unique=True,
        postgresql_where=sa.text(
            "entry_type = 'withdrawal_reversal'"
        ),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_partner_ledger_withdrawal_reversal",
        table_name="partner_ledger_entries",
    )
    op.drop_index(
        "uq_partner_ledger_withdrawal_debit",
        table_name="partner_ledger_entries",
    )
    op.drop_index(
        "uq_partner_ledger_commission_reversal_attribution",
        table_name="partner_ledger_entries",
    )
    op.drop_index(
        "uq_partner_ledger_commission_credit_attribution",
        table_name="partner_ledger_entries",
    )
    op.drop_index(
        "ix_partner_ledger_entries_partner_created",
        table_name="partner_ledger_entries",
    )
    op.drop_index(
        "ix_partner_ledger_entries_created_by_user_id",
        table_name="partner_ledger_entries",
    )
    op.drop_index(
        "ix_partner_ledger_entries_withdrawal_id",
        table_name="partner_ledger_entries",
    )
    op.drop_index(
        "ix_partner_ledger_entries_order_attribution_id",
        table_name="partner_ledger_entries",
    )
    op.drop_index(
        "ix_partner_ledger_entries_partner_id",
        table_name="partner_ledger_entries",
    )
    op.drop_index(
        "ix_partner_ledger_entries_store_id",
        table_name="partner_ledger_entries",
    )
    op.drop_table("partner_ledger_entries")

    op.drop_index(
        "uq_partner_withdrawals_momo_reference",
        table_name="partner_withdrawals",
    )
    op.drop_index(
        "ix_partner_withdrawals_partner_status_created",
        table_name="partner_withdrawals",
    )
    op.drop_index(
        "ix_partner_withdrawals_reviewed_by_user_id",
        table_name="partner_withdrawals",
    )
    op.drop_index(
        "ix_partner_withdrawals_partner_id",
        table_name="partner_withdrawals",
    )
    op.drop_index(
        "ix_partner_withdrawals_store_id",
        table_name="partner_withdrawals",
    )
    op.drop_table("partner_withdrawals")

    op.drop_index(
        "ix_partner_order_attributions_partner_created",
        table_name="partner_order_attributions",
    )
    op.drop_index(
        "ix_partner_order_attributions_partner_id",
        table_name="partner_order_attributions",
    )
    op.drop_index(
        "ix_partner_order_attributions_order_id",
        table_name="partner_order_attributions",
    )
    op.drop_index(
        "ix_partner_order_attributions_store_id",
        table_name="partner_order_attributions",
    )
    op.drop_table("partner_order_attributions")

    op.drop_index(
        "uq_partner_product_rules_active_partner_variant",
        table_name="partner_product_rules",
    )
    op.drop_index(
        "uq_partner_product_rules_active_partner_product",
        table_name="partner_product_rules",
    )
    op.drop_index(
        "uq_partner_product_rules_active_global_variant",
        table_name="partner_product_rules",
    )
    op.drop_index(
        "uq_partner_product_rules_active_global_product",
        table_name="partner_product_rules",
    )
    op.drop_index(
        "uq_partner_product_rules_partner_variant_version",
        table_name="partner_product_rules",
    )
    op.drop_index(
        "uq_partner_product_rules_partner_product_version",
        table_name="partner_product_rules",
    )
    op.drop_index(
        "uq_partner_product_rules_global_variant_version",
        table_name="partner_product_rules",
    )
    op.drop_index(
        "uq_partner_product_rules_global_product_version",
        table_name="partner_product_rules",
    )
    op.drop_index(
        "ix_partner_product_rules_store_active",
        table_name="partner_product_rules",
    )
    op.drop_index(
        "ix_partner_product_rules_variant_id",
        table_name="partner_product_rules",
    )
    op.drop_index(
        "ix_partner_product_rules_product_id",
        table_name="partner_product_rules",
    )
    op.drop_index(
        "ix_partner_product_rules_partner_id",
        table_name="partner_product_rules",
    )
    op.drop_index(
        "ix_partner_product_rules_store_id",
        table_name="partner_product_rules",
    )
    op.drop_table("partner_product_rules")

    op.drop_index(
        "ix_partner_accounts_store_status_type",
        table_name="partner_accounts",
    )
    op.drop_index(
        "ix_partner_accounts_store_id",
        table_name="partner_accounts",
    )
    op.drop_table("partner_accounts")
