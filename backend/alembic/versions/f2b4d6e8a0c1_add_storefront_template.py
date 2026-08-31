# add storefront template selector
# Revision ID: f2b4d6e8a0c1
# Revises: e2a4c6f8b0d1

from alembic import op
import sqlalchemy as sa


revision = "f2b4d6e8a0c1"
down_revision = "e2a4c6f8b0d1"
branch_labels = None
depends_on = None


_TEMPLATE_CHECK = (
    "storefront_template IN "
    "('legacy', 'compact', 'showcase', "
    "'grid', 'catalogue', 'editorial')"
)


def upgrade() -> None:
    op.add_column(
        "stores",
        sa.Column(
            "storefront_template",
            sa.String(length=32),
            nullable=False,
            server_default="legacy",
        ),
    )
    op.create_check_constraint(
        "ck_stores_storefront_template",
        "stores",
        _TEMPLATE_CHECK,
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_stores_storefront_template",
        "stores",
        type_="check",
    )
    op.drop_column(
        "stores",
        "storefront_template",
    )
