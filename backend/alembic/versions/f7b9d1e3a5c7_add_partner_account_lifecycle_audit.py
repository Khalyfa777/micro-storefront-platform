"""add partner account lifecycle audit

Revision ID: f7b9d1e3a5c7
Revises: f1c3e5a7b9d2
Create Date: 2026-08-24
"""

from collections.abc import Sequence
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "f7b9d1e3a5c7"
down_revision: str | None = "f1c3e5a7b9d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_partner_accounts_status_valid", "partner_accounts", type_="check"
    )
    op.create_check_constraint(
        "ck_partner_accounts_status_valid",
        "partner_accounts",
        "status IN ('pending', 'active', 'suspended', 'rejected')",
    )

    op.create_table(
        "partner_account_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("partner_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("previous_account_status", sa.String(length=20), nullable=False),
        sa.Column("new_account_status", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('approve', 'reject', 'suspend', 'reactivate')",
            name="ck_partner_account_events_action",
        ),
        sa.CheckConstraint(
            "previous_account_status IN ('pending', 'active', 'suspended', 'rejected')",
            name="ck_partner_account_events_previous_status",
        ),
        sa.CheckConstraint(
            "new_account_status IN ('pending', 'active', 'suspended', 'rejected')",
            name="ck_partner_account_events_new_status",
        ),
        sa.ForeignKeyConstraint(
            ["partner_id"],
            ["partner_accounts.id"],
            name="fk_partner_account_events_partner_id_partner_accounts",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_partner_account_events_actor_user_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_partner_account_events"),
    )
    op.create_index(
        "ix_partner_account_events_partner_created_at_id_desc",
        "partner_account_events",
        ["partner_id", sa.text("created_at DESC"), sa.text("id DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_partner_account_events_partner_created_at_id_desc",
        table_name="partner_account_events",
    )
    op.drop_table("partner_account_events")
    op.execute(
        sa.text(
            "UPDATE partner_accounts SET status = 'pending' WHERE status = 'rejected'"
        )
    )
    op.drop_constraint(
        "ck_partner_accounts_status_valid", "partner_accounts", type_="check"
    )
    op.create_check_constraint(
        "ck_partner_accounts_status_valid",
        "partner_accounts",
        "status IN ('pending', 'active', 'suspended')",
    )
