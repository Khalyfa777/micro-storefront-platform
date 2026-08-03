import base64
import inspect
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.api.v1 import fulfillment as fulfillment_api
from app.core.config import Settings, settings
from app.models import (
    FulfillmentEvent,
    FulfillmentInventoryItem,
    FulfillmentJob,
    OrderItem,
    ProductVariant,
)
from app.schemas.product import (
    ProductVariantCreate,
    PublicProductVariantResponse,
)
from app.services import fulfillment as fulfillment_service
from app.services.fulfillment import (
    FulfillmentError,
    required_customer_data,
    validate_variant_customer_fields,
)
from app.services.fulfillment_crypto import (
    FulfillmentEncryptionUnavailable,
    FulfillmentPayloadInvalid,
    decrypt_fulfillment_payload,
    encrypt_fulfillment_payload,
    fingerprint_fulfillment_payload,
    generate_delivery_token,
    hash_delivery_token,
)
from app.services.payment_confirmation import _deduct_inventory_once, confirm_payment


def configure_encryption(monkeypatch) -> str:
    encoded = base64.urlsafe_b64encode(bytes(range(32))).decode("ascii")
    monkeypatch.setattr(settings, "FULFILLMENT_ENCRYPTION_KEY", encoded)
    return encoded


def test_secure_payload_round_trip_is_store_and_context_bound(monkeypatch):
    configure_encryption(monkeypatch)
    store_id = uuid4()
    payload = {"code": "ONE-TIME-123", "link": "https://example.test/delivery"}

    first = encrypt_fulfillment_payload(
        payload,
        store_id=store_id,
        context="inventory:item-one",
    )
    second = encrypt_fulfillment_payload(
        payload,
        store_id=store_id,
        context="inventory:item-one",
    )

    assert first != second
    assert "ONE-TIME-123" not in first
    assert decrypt_fulfillment_payload(
        first,
        store_id=store_id,
        context="inventory:item-one",
    ) == payload

    with pytest.raises(FulfillmentPayloadInvalid):
        decrypt_fulfillment_payload(
            first,
            store_id=uuid4(),
            context="inventory:item-one",
        )
    with pytest.raises(FulfillmentPayloadInvalid):
        decrypt_fulfillment_payload(
            first,
            store_id=store_id,
            context="inventory:item-two",
        )


def test_secure_payload_tamper_is_rejected(monkeypatch):
    configure_encryption(monkeypatch)
    store_id = uuid4()
    sealed = encrypt_fulfillment_payload(
        {"pin": "1234"},
        store_id=store_id,
        context="job:one",
    )
    replacement = "A" if sealed[-1] != "A" else "B"
    with pytest.raises(FulfillmentPayloadInvalid):
        decrypt_fulfillment_payload(
            sealed[:-1] + replacement,
            store_id=store_id,
            context="job:one",
        )


def test_encryption_is_disabled_by_default_and_fails_closed(monkeypatch):
    monkeypatch.setattr(settings, "FULFILLMENT_ENCRYPTION_KEY", "")
    with pytest.raises(FulfillmentEncryptionUnavailable):
        encrypt_fulfillment_payload(
            {"code": "not-stored"},
            store_id=uuid4(),
            context="inventory:one",
        )

    configured = Settings(
        _env_file=None,
        DATABASE_URL="postgresql+asyncpg://user:password@localhost/test",
    )
    assert configured.FULFILLMENT_ENCRYPTION_KEY == ""


def test_payload_fingerprint_rejects_duplicates_per_store(monkeypatch):
    configure_encryption(monkeypatch)
    payload = {"code": "UNIQUE-001"}
    store_id = uuid4()
    assert fingerprint_fulfillment_payload(payload, store_id=store_id) == (
        fingerprint_fulfillment_payload(payload, store_id=store_id)
    )
    assert fingerprint_fulfillment_payload(payload, store_id=store_id) != (
        fingerprint_fulfillment_payload(payload, store_id=uuid4())
    )


def test_delivery_tokens_are_high_entropy_and_only_hash_is_persistable():
    first = generate_delivery_token()
    second = generate_delivery_token()
    assert first != second
    assert len(first) >= 40
    assert len(hash_delivery_token(first)) == 64
    assert first not in hash_delivery_token(first)


@pytest.mark.parametrize(
    ("mode", "inventory_type"),
    [
        ("INSTANT_CODE", "UNIQUE"),
        ("INSTANT_PIN_PAIR", "UNIQUE"),
        ("INSTANT_LINK", "UNIQUE"),
        ("SECURE_MANUAL_DELIVERY", "MANUAL"),
        ("MANUAL_INVITATION", "MANUAL"),
        ("MANUAL_ACCOUNT_SETUP", "MANUAL"),
        ("LIVE_ASSISTED_FULFILLMENT", "MANUAL"),
        ("CUSTOMER_ACTION_REQUIRED", "NONE"),
        ("CUSTOM_MANUAL", "MANUAL"),
    ],
)
def test_provider_neutral_variant_modes_validate(mode, inventory_type):
    variant = ProductVariantCreate(
        name="Configured option",
        price=Decimal("25.00"),
        fulfillment_mode=mode,
        inventory_type=inventory_type,
    )
    assert variant.fulfillment_mode == mode


def test_shared_capacity_requires_exactly_one_capacity_source():
    with pytest.raises(ValidationError):
        ProductVariantCreate(
            name="No capacity",
            price=Decimal("25.00"),
            fulfillment_mode="SHARED_CAPACITY",
            inventory_type="SHARED_CAPACITY",
        )
    with pytest.raises(ValidationError):
        ProductVariantCreate(
            name="Two sources",
            price=Decimal("25.00"),
            fulfillment_mode="SHARED_CAPACITY",
            inventory_type="SHARED_CAPACITY",
            inventory_pool_id=uuid4(),
            capacity=10,
        )


def test_variant_required_fields_must_be_active_safe_product_fields():
    fields = [SimpleNamespace(key="account_email", is_active=True)]
    validate_variant_customer_fields(
        required_keys=["account_email"],
        product_fields=fields,
    )
    with pytest.raises(FulfillmentError, match="not active"):
        validate_variant_customer_fields(
            required_keys=["verification_code"],
            product_fields=fields,
        )


def test_variant_required_values_are_copied_without_exposing_other_fields():
    variant = SimpleNamespace(
        required_customer_field_keys=["account_email"],
    )
    assert required_customer_data(
        variant=variant,
        selected_options={"account_email": "buyer@example.test", "note": "private"},
    ) == {"account_email": "buyer@example.test"}


def test_database_models_declare_store_and_exactly_once_guards():
    variant_constraints = {
        constraint.name for constraint in ProductVariant.__table__.constraints
    }
    order_item_constraints = {
        constraint.name for constraint in OrderItem.__table__.constraints
    }
    inventory_constraints = {
        constraint.name
        for constraint in FulfillmentInventoryItem.__table__.constraints
    }
    job_constraints = {
        constraint.name for constraint in FulfillmentJob.__table__.constraints
    }
    event_constraints = {
        constraint.name for constraint in FulfillmentEvent.__table__.constraints
    }

    assert "uq_product_variants_id_product_store" in variant_constraints
    assert "fk_order_items_variant_product_store" in order_item_constraints
    assert "ck_fulfillment_inventory_exactly_one_target" in inventory_constraints
    assert "uq_fulfillment_inventory_store_fingerprint" in inventory_constraints
    assert "uq_fulfillment_jobs_order_item_id" in job_constraints
    assert "ck_fulfillment_jobs_capacity_binding" in job_constraints
    assert "fk_fulfillment_events_job_order_item_store" in event_constraints


def test_public_variant_schema_never_exposes_seller_or_inventory_secrets():
    fields = set(PublicProductVariantResponse.model_fields)
    assert "seller_instructions" not in fields
    assert "inventory_pool_id" not in fields
    assert "capacity_reserved" not in fields
    assert "encrypted_payload" not in fields
    assert "delivery_token_hash" not in fields


class NoQuerySession:
    async def execute(self, statement):
        del statement
        raise AssertionError("Variant orders must not deduct legacy product stock.")


@pytest.mark.asyncio
async def test_variant_payment_never_deducts_legacy_product_stock():
    order = SimpleNamespace(
        inventory_deducted=False,
        store_id=uuid4(),
        is_oversold=False,
        items=[SimpleNamespace(product_id=uuid4(), variant_id=uuid4(), quantity=3)],
    )
    await _deduct_inventory_once(NoQuerySession(), order)
    assert order.inventory_deducted is True
    assert order.is_oversold is False


def test_payment_is_committed_before_fulfillment_activation():
    source = inspect.getsource(confirm_payment)
    success_path = source.split("await _deduct_inventory_once(db, order)", 1)[1]
    outbox_write = success_path.index(
        "await enqueue_confirmed_payment_notifications"
    )
    payment_commit = success_path.index("await db.commit()", outbox_write)
    activation = success_path.index(
        "await activate_paid_order_fulfillment",
        payment_commit,
    )
    assert outbox_write < payment_commit < activation


def test_activation_and_reservation_use_row_locks_and_exactly_once_job():
    reservation_source = inspect.getsource(
        fulfillment_service.reserve_and_create_fulfillment_job
    )
    activation_source = inspect.getsource(
        fulfillment_service.activate_paid_order_fulfillment
    )
    unique_source = inspect.getsource(fulfillment_service._reserve_unique_inventory)
    assert "order_item_id == order_item.id" in reservation_source
    assert ".with_for_update()" in activation_source
    assert "if job.payment_confirmed" in activation_source
    assert ".with_for_update(skip_locked=True)" in unique_source


def test_events_are_append_only_and_no_notification_work_is_present():
    service_source = inspect.getsource(fulfillment_service)
    api_source = inspect.getsource(fulfillment_api)
    assert "encrypted_payload" not in inspect.getsource(
        fulfillment_api._job_response
    )
    assert "send_email" not in service_source
    assert "notification_outbox" not in service_source
    assert 'Header(alias="X-Delivery-Token"' in api_source
