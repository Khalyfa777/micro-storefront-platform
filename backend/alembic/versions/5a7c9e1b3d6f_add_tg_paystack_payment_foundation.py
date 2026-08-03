"""Add the TG Digital Hub Paystack payment foundation.

Revision ID: 5a7c9e1b3d6f
Revises: 0b2c4d6e8f1a
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "5a7c9e1b3d6f"
down_revision: str | None = "0b2c4d6e8f1a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _assert_existing_payment_integrity() -> None:
    connection = op.get_bind()

    store_mismatch_count = connection.execute(
        sa.text(
            """
            SELECT count(*)
            FROM transactions AS payment_transaction
            JOIN orders AS customer_order
              ON customer_order.id = payment_transaction.order_id
            WHERE payment_transaction.store_id <> customer_order.store_id
            """
        )
    ).scalar_one()

    if int(store_mismatch_count) != 0:
        raise RuntimeError(
            "Cannot add the payment foundation: existing transactions "
            "do not match their order store."
        )

    active_duplicate_count = connection.execute(
        sa.text(
            """
            SELECT count(*)
            FROM (
                SELECT order_id, provider
                FROM transactions
                WHERE status IN ('pending', 'success')
                GROUP BY order_id, provider
                HAVING count(*) > 1
            ) AS duplicate_active_payment
            """
        )
    ).scalar_one()

    if int(active_duplicate_count) != 0:
        raise RuntimeError(
            "Cannot add the payment foundation: an order already has "
            "multiple active transactions for one provider."
        )


def upgrade() -> None:
    _assert_existing_payment_integrity()

    op.add_column(
        "orders",
        sa.Column(
            "payment_status",
            sa.String(length=30),
            server_default="pending",
            nullable=False,
        ),
    )
    op.add_column(
        "orders",
        sa.Column(
            "fulfillment_status",
            sa.String(length=40),
            server_default="not_started",
            nullable=False,
        ),
    )
    op.add_column(
        "orders",
        sa.Column(
            "paid_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    op.execute(
        """
        UPDATE orders
        SET payment_status = CASE
            WHEN status IN ('paid', 'processing', 'completed')
                 OR payment_method IS NOT NULL
                THEN 'paid'
            ELSE 'pending'
        END,
        fulfillment_status = CASE status
            WHEN 'paid' THEN 'awaiting_fulfillment'
            WHEN 'processing' THEN 'processing'
            WHEN 'completed' THEN 'completed'
            WHEN 'cancelled' THEN 'cancelled'
            ELSE 'not_started'
        END
        """
    )
    op.execute(
        """
        UPDATE orders AS customer_order
        SET paid_at = COALESCE(
            (
                SELECT max(payment_transaction.verified_at)
                FROM transactions AS payment_transaction
                WHERE payment_transaction.order_id = customer_order.id
                  AND payment_transaction.status = 'success'
            ),
            customer_order.updated_at,
            customer_order.created_at
        )
        WHERE customer_order.payment_status = 'paid'
        """
    )

    op.create_check_constraint(
        "ck_orders_payment_status_valid",
        "orders",
        "payment_status IN ("
        "'pending', 'paid', 'failed', "
        "'partially_refunded', 'refunded'"
        ")",
    )
    op.create_check_constraint(
        "ck_orders_fulfillment_status_valid",
        "orders",
        "fulfillment_status IN ("
        "'not_started', 'awaiting_fulfillment', "
        "'awaiting_customer_information', "
        "'awaiting_customer_action', 'awaiting_invitation', "
        "'awaiting_account_setup', 'awaiting_number_assignment', "
        "'awaiting_sign_in_code', 'awaiting_verification_code', "
        "'processing', 'automatically_fulfilled', 'delivered', "
        "'completed', 'failed', 'cancelled'"
        ")",
    )
    op.create_unique_constraint(
        "uq_orders_id_store_id",
        "orders",
        ["id", "store_id"],
    )

    op.add_column(
        "transactions",
        sa.Column(
            "provider_transaction_id",
            sa.String(length=64),
            nullable=True,
        ),
    )
    op.add_column(
        "transactions",
        sa.Column(
            "confirmation_source",
            sa.String(length=30),
            nullable=True,
        ),
    )
    op.add_column(
        "transactions",
        sa.Column(
            "failure_code",
            sa.String(length=80),
            nullable=True,
        ),
    )
    op.add_column(
        "transactions",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    op.drop_constraint(
        "transactions_order_id_fkey",
        "transactions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_transactions_order_store",
        "transactions",
        "orders",
        ["order_id", "store_id"],
        ["id", "store_id"],
    )
    op.create_index(
        "uq_transactions_provider_transaction_id",
        "transactions",
        ["provider", "provider_transaction_id"],
        unique=True,
        postgresql_where=sa.text(
            "provider_transaction_id IS NOT NULL"
        ),
    )
    op.create_index(
        "uq_transactions_active_order_provider",
        "transactions",
        ["order_id", "provider"],
        unique=True,
        postgresql_where=sa.text(
            "status IN ('pending', 'success')"
        ),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_transactions_active_order_provider",
        table_name="transactions",
    )
    op.drop_index(
        "uq_transactions_provider_transaction_id",
        table_name="transactions",
    )
    op.drop_constraint(
        "fk_transactions_order_store",
        "transactions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "transactions_order_id_fkey",
        "transactions",
        "orders",
        ["order_id"],
        ["id"],
    )
    op.drop_column("transactions", "updated_at")
    op.drop_column("transactions", "failure_code")
    op.drop_column("transactions", "confirmation_source")
    op.drop_column("transactions", "provider_transaction_id")

    op.drop_constraint(
        "uq_orders_id_store_id",
        "orders",
        type_="unique",
    )
    op.drop_constraint(
        "ck_orders_fulfillment_status_valid",
        "orders",
        type_="check",
    )
    op.drop_constraint(
        "ck_orders_payment_status_valid",
        "orders",
        type_="check",
    )
    op.drop_column("orders", "paid_at")
    op.drop_column("orders", "fulfillment_status")
    op.drop_column("orders", "payment_status")
