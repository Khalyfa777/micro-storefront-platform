from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas.seller import (
    SellerInvitationAcceptRequest,
)
from app.schemas.store import StoreCreate, StoreUpdate
from app.storefront_templates import (
    LEGACY_STOREFRONT_TEMPLATE,
    SELLER_SELECTABLE_STOREFRONT_TEMPLATES,
    STOREFRONT_TEMPLATE_KEYS,
    is_seller_selectable_storefront_template,
    is_storefront_template_key,
)


def make_store(**overrides):
    payload = {
        "slug": "template-contract-store",
        "name": "Template Contract Store",
    }
    payload.update(overrides)
    return payload


def test_template_keys_are_explicit():
    assert STOREFRONT_TEMPLATE_KEYS == (
        "legacy",
        "compact",
        "showcase",
        "grid",
        "catalogue",
        "editorial",
    )


def test_legacy_is_internal_compatibility_only():
    assert LEGACY_STOREFRONT_TEMPLATE == "legacy"
    assert is_storefront_template_key("legacy")
    assert not is_seller_selectable_storefront_template(
        "legacy"
    )


@pytest.mark.parametrize(
    "template",
    SELLER_SELECTABLE_STOREFRONT_TEMPLATES,
)
def test_create_accepts_every_seller_template(template):
    payload = StoreCreate(
        **make_store(storefront_template=template)
    )
    assert payload.storefront_template == template


def test_create_defaults_to_legacy():
    payload = StoreCreate(**make_store())
    assert payload.storefront_template == "legacy"


@pytest.mark.parametrize(
    "template",
    ("", "default", "premium", "tg-digital-hub", "unknown"),
)
def test_unknown_template_is_rejected(template):
    with pytest.raises(ValidationError):
        StoreCreate(
            **make_store(storefront_template=template)
        )


def test_update_can_omit_template():
    payload = StoreUpdate(name="Updated Store")
    assert "storefront_template" not in (
        payload.model_dump(exclude_unset=True)
    )


def test_update_rejects_explicit_null_template():
    with pytest.raises(ValidationError):
        StoreUpdate(storefront_template=None)


def test_update_accepts_valid_template():
    payload = StoreUpdate(
        storefront_template="showcase"
    )
    assert payload.storefront_template == "showcase"


def test_migration_preserves_existing_stores():
    migration = (
        Path(__file__).parents[1]
        / "alembic"
        / "versions"
        / "f2b4d6e8a0c1_add_storefront_template.py"
    ).read_text(encoding="utf-8")

    assert 'down_revision = "e2a4c6f8b0d1"' in migration
    assert 'server_default="legacy"' in migration
    assert "ck_stores_storefront_template" in migration



def test_invitation_accept_requires_seller_template():
    token = (
        "storeplug-controlled-invitation-token-"
        "0123456789"
    )

    payload = SellerInvitationAcceptRequest(
        token=token,
        password="StrongPass123!",
        storefront_template="compact",
    )

    assert payload.storefront_template == "compact"

    with pytest.raises(ValidationError):
        SellerInvitationAcceptRequest(
            token=token,
            password="StrongPass123!",
            storefront_template="legacy",
        )

    with pytest.raises(ValidationError):
        SellerInvitationAcceptRequest(
            token=token,
            password="StrongPass123!",
        )
