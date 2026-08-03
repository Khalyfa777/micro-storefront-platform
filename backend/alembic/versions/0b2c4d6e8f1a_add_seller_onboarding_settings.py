"""add configurable seller onboarding defaults

Revision ID: 0b2c4d6e8f1a
Revises: f0a2b4d6e8c1
Create Date: 2026-07-18
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0b2c4d6e8f1a"
down_revision: str | None = "f0a2b4d6e8c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "seller_onboarding_settings",
        sa.Column(
            "id",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "free_trial_enabled",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
        sa.Column(
            "trial_days",
            sa.Integer(),
            server_default=sa.text("14"),
            nullable=False,
        ),
        sa.Column(
            "updated_by_user_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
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
        sa.CheckConstraint(
            "id = 1",
            name=(
                "ck_seller_onboarding_settings_"
                "singleton_id"
            ),
        ),
        sa.CheckConstraint(
            "trial_days BETWEEN 1 AND 365",
            name=(
                "ck_seller_onboarding_settings_"
                "trial_days"
            ),
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_user_id"],
            ["users.id"],
            name=(
                "fk_seller_onboarding_settings_"
                "updated_by_user_id_users"
            ),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint(
            "id",
            name="pk_seller_onboarding_settings",
        ),
    )

    op.execute(
        """
        INSERT INTO seller_onboarding_settings (
            id,
            free_trial_enabled,
            trial_days
        )
        VALUES (1, true, 14)
        """
    )

    op.create_table(
        "seller_onboarding_settings_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "settings_id",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "actor_role",
            sa.String(length=20),
            nullable=False,
        ),
        sa.Column(
            "previous_free_trial_enabled",
            sa.Boolean(),
            nullable=False,
        ),
        sa.Column(
            "new_free_trial_enabled",
            sa.Boolean(),
            nullable=False,
        ),
        sa.Column(
            "previous_trial_days",
            sa.Integer(),
            nullable=False,
        ),
        sa.Column(
            "new_trial_days",
            sa.Integer(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            (
                "actor_role IN "
                "('admin', 'platform_admin', 'super_admin')"
            ),
            name=(
                "ck_seller_onboarding_settings_events_"
                "actor_role"
            ),
        ),
        sa.CheckConstraint(
            (
                "previous_trial_days "
                "BETWEEN 1 AND 365"
            ),
            name=(
                "ck_seller_onboarding_settings_events_"
                "previous_trial_days"
            ),
        ),
        sa.CheckConstraint(
            "new_trial_days BETWEEN 1 AND 365",
            name=(
                "ck_seller_onboarding_settings_events_"
                "new_trial_days"
            ),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=(
                "fk_seller_onboarding_settings_events_"
                "actor_user_id_users"
            ),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["settings_id"],
            ["seller_onboarding_settings.id"],
            name=(
                "fk_seller_onboarding_settings_events_"
                "settings_id_settings"
            ),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "id",
            name=(
                "pk_seller_onboarding_settings_events"
            ),
        ),
    )

    op.create_index(
        (
            "ix_seller_onboarding_settings_events_"
            "created_at_id"
        ),
        "seller_onboarding_settings_events",
        ["created_at", "id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        (
            "ix_seller_onboarding_settings_events_"
            "created_at_id"
        ),
        table_name=(
            "seller_onboarding_settings_events"
        ),
    )
    op.drop_table(
        "seller_onboarding_settings_events"
    )
    op.drop_table("seller_onboarding_settings")
