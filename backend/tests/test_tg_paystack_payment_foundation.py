import hashlib
import hmac
import inspect
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException, Request
from pydantic import ValidationError

import app.api.v1.payments as payments_module
from app.api.v1.payments import paystack_webhook
from app.core.config import Settings, settings
from app.services.payment_capabilities import (
    ensure_store_can_use_tg_paystack,
    get_public_online_payment_flag,
)
from app.services.payment_confirmation import (
    PaymentConfirmation,
    PaymentConfirmationError,
    confirm_payment,
)
from app.services.paystack import (
    normalize_paystack_verification,
    verify_paystack_signature,
)


class FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def scalars(self):
        return self

    def all(self):
        if isinstance(self.value, list):
            return self.value

        return [self.value]


class FakeSession:
    def __init__(self, values):
        self.values = list(values)
        self.commit_count = 0

    async def execute(self, statement):
        del statement

        if not self.values:
            raise AssertionError("Unexpected database query")

        return FakeResult(self.values.pop(0))

    async def commit(self):
        self.commit_count += 1


class ExplodingSession:
    async def execute(self, statement):
        del statement
        raise AssertionError("Database access must not occur")


async def noop_notification_enqueue(*_args, **_kwargs):
    return 0


def build_operational_store(store_id):
    return SimpleNamespace(
        id=store_id,
        slug="tgdigitalhub",
        plan_name="business",
        publication_status="published",
        is_active=True,
        is_suspended=False,
        subscription_status="active",
        subscription_ends_at=(
            datetime.now(timezone.utc)
            + timedelta(days=30)
        ),
    )


def configure_tg_paystack(monkeypatch, store_id):
    monkeypatch.setattr(settings, "PAYMENTS_ENABLED", True)
    monkeypatch.setattr(
        settings,
        "TG_DIGITAL_HUB_PAYSTACK_ENABLED",
        True,
    )
    monkeypatch.setattr(
        settings,
        "TG_DIGITAL_HUB_STORE_ID",
        store_id,
    )
    monkeypatch.setattr(
        settings,
        "PAYSTACK_SECRET_KEY",
        "sk_test_secret",
    )


def build_order(store_id, product_id):
    order_id = uuid4()

    return SimpleNamespace(
        id=order_id,
        store_id=store_id,
        order_number="ORD-TG-PAYSTACK",
        status="pending",
        payment_status="pending",
        fulfillment_status="not_started",
        payment_method=None,
        paid_at=None,
        inventory_deducted=False,
        is_oversold=False,
        total=Decimal("25.00"),
        currency="GHS",
        items=[
            SimpleNamespace(
                product_id=product_id,
                quantity=2,
            )
        ],
    )


def build_transaction(order):
    return SimpleNamespace(
        id=uuid4(),
        order_id=order.id,
        store_id=order.store_id,
        provider="paystack",
        provider_reference="MSF-FOUNDATION",
        provider_transaction_id=None,
        amount=Decimal("25.00"),
        currency="GHS",
        status="pending",
        raw_response=None,
        confirmation_source=None,
        failure_code=None,
        verified_at=None,
    )


def build_confirmation(order):
    return PaymentConfirmation(
        provider="paystack",
        provider_transaction_id="4099260516",
        reference="MSF-FOUNDATION",
        status="success",
        amount_minor=2500,
        currency="GHS",
        metadata_order_id=order.id,
        metadata_store_id=order.store_id,
        paid_at=datetime.now(timezone.utc),
        evidence={
            "provider": "paystack",
            "reference": "MSF-FOUNDATION",
        },
    )


def build_plan():
    return SimpleNamespace(
        is_active=True,
        can_receive_online_payments=True,
    )


def test_feature_defaults_to_disabled_without_store_identity():
    configured = Settings(
        _env_file=None,
        DATABASE_URL=(
            "postgresql+asyncpg://postgres:postgres@localhost/test"
        ),
    )

    assert configured.TG_DIGITAL_HUB_PAYSTACK_ENABLED is False
    assert configured.TG_DIGITAL_HUB_STORE_ID is None


def test_feature_cannot_be_enabled_without_verified_store_uuid():
    with pytest.raises(
        ValidationError,
        match="TG_DIGITAL_HUB_STORE_ID",
    ):
        Settings(
            _env_file=None,
            DATABASE_URL=(
                "postgresql+asyncpg://postgres:postgres@localhost/test"
            ),
            PAYMENTS_ENABLED=True,
            TG_DIGITAL_HUB_PAYSTACK_ENABLED=True,
            TG_DIGITAL_HUB_STORE_ID="",
            PAYSTACK_SECRET_KEY="sk_test_secret",
        )


@pytest.mark.asyncio
async def test_slug_never_authorizes_a_different_store(
    monkeypatch,
):
    configured_store_id = uuid4()
    configure_tg_paystack(
        monkeypatch,
        configured_store_id,
    )
    lookalike_store = build_operational_store(uuid4())

    available = await get_public_online_payment_flag(
        ExplodingSession(),
        lookalike_store,
    )

    assert lookalike_store.slug == "tgdigitalhub"
    assert available is False


@pytest.mark.asyncio
async def test_matching_store_still_requires_plan_permission(
    monkeypatch,
):
    store_id = uuid4()
    configure_tg_paystack(monkeypatch, store_id)
    store = build_operational_store(store_id)
    denied_plan = SimpleNamespace(
        is_active=True,
        can_receive_online_payments=False,
    )

    assert (
        await get_public_online_payment_flag(
            FakeSession([denied_plan]),
            store,
        )
        is False
    )


@pytest.mark.asyncio
async def test_other_store_is_rejected_by_private_capability_gate(
    monkeypatch,
):
    configure_tg_paystack(monkeypatch, uuid4())

    with pytest.raises(HTTPException) as captured:
        await ensure_store_can_use_tg_paystack(
            ExplodingSession(),
            build_operational_store(uuid4()),
        )

    assert captured.value.status_code == 404


def test_paystack_signature_uses_exact_raw_body():
    body = b'{"event":"charge.success"}'
    secret = "sk_test_secret"
    signature = hmac.new(
        secret.encode("utf-8"),
        body,
        hashlib.sha512,
    ).hexdigest()

    assert verify_paystack_signature(
        body,
        signature,
        secret,
    )
    assert not verify_paystack_signature(
        body + b" ",
        signature,
        secret,
    )


def test_verification_normalization_is_strict_and_sanitized():
    order_id = uuid4()
    store_id = uuid4()
    payload = {
        "status": True,
        "data": {
            "id": 4099260516,
            "status": "success",
            "reference": "MSF-FOUNDATION",
            "amount": 2500,
            "currency": "GHS",
            "paid_at": "2026-08-01T20:00:00.000Z",
            "metadata": {
                "order_id": str(order_id),
                "store_id": str(store_id),
            },
            "customer": {"email": "private@example.com"},
            "authorization": {"last4": "0000"},
            "log": {"history": ["private"]},
        },
    }

    confirmation = normalize_paystack_verification(payload)
    encoded_evidence = json.dumps(confirmation.evidence)

    assert confirmation.metadata_order_id == order_id
    assert confirmation.metadata_store_id == store_id
    assert confirmation.amount_minor == 2500
    assert "private@example.com" not in encoded_evidence
    assert "authorization" not in encoded_evidence
    assert "history" not in encoded_evidence


@pytest.mark.asyncio
async def test_confirmation_sets_paid_state_and_deducts_once(
    monkeypatch,
):
    monkeypatch.setitem(
        confirm_payment.__globals__,
        "enqueue_confirmed_payment_notifications",
        noop_notification_enqueue,
    )
    store_id = uuid4()
    product_id = uuid4()
    configure_tg_paystack(monkeypatch, store_id)
    store = build_operational_store(store_id)
    order = build_order(store_id, product_id)
    transaction = build_transaction(order)
    product = SimpleNamespace(
        id=product_id,
        store_id=store_id,
        stock_quantity=5,
    )
    confirmation = build_confirmation(order)
    db = FakeSession(
        [transaction, order, store, build_plan(), [product]]
    )

    result = await confirm_payment(
        db,
        confirmation=confirmation,
        source="webhook",
    )

    assert result.status == "success"
    assert result.already_confirmed is False
    assert order.payment_status == "paid"
    assert order.fulfillment_status == "awaiting_fulfillment"
    assert order.status == "paid"
    assert order.payment_method == "paystack"
    assert order.paid_at == confirmation.paid_at
    assert transaction.provider_transaction_id == "4099260516"
    assert transaction.confirmation_source == "webhook"
    assert product.stock_quantity == 3
    assert order.inventory_deducted is True
    assert db.commit_count == 1


@pytest.mark.asyncio
async def test_duplicate_confirmation_is_a_successful_no_op(
    monkeypatch,
):
    monkeypatch.setitem(
        confirm_payment.__globals__,
        "enqueue_confirmed_payment_notifications",
        noop_notification_enqueue,
    )
    store_id = uuid4()
    product_id = uuid4()
    configure_tg_paystack(monkeypatch, store_id)
    store = build_operational_store(store_id)
    order = build_order(store_id, product_id)
    transaction = build_transaction(order)
    confirmation = build_confirmation(order)
    original_evidence = {"first": "confirmation"}
    order.status = "paid"
    order.payment_status = "paid"
    order.fulfillment_status = "awaiting_fulfillment"
    order.payment_method = "paystack"
    order.inventory_deducted = True
    transaction.status = "success"
    transaction.provider_transaction_id = (
        confirmation.provider_transaction_id
    )
    transaction.raw_response = original_evidence
    db = FakeSession(
        [transaction, order, store, build_plan()]
    )

    result = await confirm_payment(
        db,
        confirmation=confirmation,
        source="redirect_verify",
    )

    assert result.status == "success"
    assert result.already_confirmed is True
    assert transaction.raw_response is original_evidence
    # Duplicate-safe outbox reconciliation commits the transaction without changing payment state.
    assert db.commit_count == 1


@pytest.mark.asyncio
async def test_confirmed_payment_cannot_be_downgraded(
    monkeypatch,
):
    store_id = uuid4()
    product_id = uuid4()
    configure_tg_paystack(monkeypatch, store_id)
    store = build_operational_store(store_id)
    order = build_order(store_id, product_id)
    transaction = build_transaction(order)
    confirmation = build_confirmation(order)
    original_evidence = {"first": "confirmation"}
    order.status = "paid"
    order.payment_status = "paid"
    order.fulfillment_status = "awaiting_fulfillment"
    order.payment_method = "paystack"
    order.inventory_deducted = True
    transaction.status = "success"
    transaction.provider_transaction_id = (
        confirmation.provider_transaction_id
    )
    transaction.raw_response = original_evidence
    db = FakeSession(
        [transaction, order, store, build_plan()]
    )

    with pytest.raises(
        PaymentConfirmationError
    ) as captured:
        await confirm_payment(
            db,
            confirmation=replace(
                confirmation,
                status="pending",
                paid_at=None,
            ),
            source="webhook",
        )

    assert captured.value.code == "provider_status_regression"
    assert order.payment_status == "paid"
    assert transaction.status == "success"
    assert transaction.raw_response is original_evidence
    assert db.commit_count == 0


@pytest.mark.asyncio
async def test_provider_failure_cannot_override_manual_payment(
    monkeypatch,
):
    store_id = uuid4()
    product_id = uuid4()
    configure_tg_paystack(monkeypatch, store_id)
    store = build_operational_store(store_id)
    order = build_order(store_id, product_id)
    transaction = build_transaction(order)
    order.status = "paid"
    order.payment_status = "paid"
    order.payment_method = "manual"
    original_evidence = {"operation": "initialize"}
    transaction.raw_response = original_evidence
    db = FakeSession(
        [transaction, order, store, build_plan()]
    )

    with pytest.raises(
        PaymentConfirmationError
    ) as captured:
        await confirm_payment(
            db,
            confirmation=replace(
                build_confirmation(order),
                status="failed",
                paid_at=None,
            ),
            source="redirect_verify",
        )

    assert captured.value.code == "order_already_paid"
    assert order.payment_status == "paid"
    assert order.payment_method == "manual"
    assert transaction.status == "pending"
    assert transaction.raw_response is original_evidence
    assert db.commit_count == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field_name", "bad_value", "expected_code"),
    [
        ("reference", "MSF-DIFFERENT", "reference_mismatch"),
        ("amount_minor", 2499, "amount_mismatch"),
        ("currency", "NGN", "currency_mismatch"),
        ("metadata_order_id", uuid4(), "metadata_order_mismatch"),
        ("metadata_store_id", uuid4(), "metadata_store_mismatch"),
        ("provider", "other", "provider_mismatch"),
    ],
)
async def test_confirmation_rejects_every_remote_binding_mismatch(
    monkeypatch,
    field_name,
    bad_value,
    expected_code,
):
    store_id = uuid4()
    product_id = uuid4()
    configure_tg_paystack(monkeypatch, store_id)
    store = build_operational_store(store_id)
    order = build_order(store_id, product_id)
    transaction = build_transaction(order)
    confirmation = replace(
        build_confirmation(order),
        **{field_name: bad_value},
    )
    db = FakeSession(
        [transaction, order, store, build_plan()]
    )

    with pytest.raises(
        PaymentConfirmationError
    ) as captured:
        await confirm_payment(
            db,
            confirmation=confirmation,
            source="webhook",
        )

    assert captured.value.code == expected_code
    assert order.payment_status == "pending"
    assert order.inventory_deducted is False
    assert db.commit_count == 0


@pytest.mark.asyncio
async def test_confirmation_rejects_cross_store_transaction(
    monkeypatch,
):
    store_id = uuid4()
    product_id = uuid4()
    configure_tg_paystack(monkeypatch, store_id)
    store = build_operational_store(store_id)
    order = build_order(store_id, product_id)
    transaction = build_transaction(order)
    transaction.store_id = uuid4()
    db = FakeSession(
        [transaction, order, store, build_plan()]
    )

    with pytest.raises(
        PaymentConfirmationError,
        match="store",
    ):
        await confirm_payment(
            db,
            confirmation=build_confirmation(order),
            source="webhook",
        )

    assert order.payment_status == "pending"
    assert db.commit_count == 0


@pytest.mark.asyncio
async def test_invalid_webhook_signature_prevents_database_access(
    monkeypatch,
):
    configure_tg_paystack(monkeypatch, uuid4())
    raw_body = b'{"event":"charge.success"}'

    async def receive():
        return {
            "type": "http.request",
            "body": raw_body,
            "more_body": False,
        }

    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/payments/webhook",
            "headers": [
                (b"x-paystack-signature", b"0" * 128),
            ],
        },
        receive,
    )

    with pytest.raises(HTTPException) as captured:
        await paystack_webhook(
            request=request,
            db=ExplodingSession(),
        )

    assert captured.value.status_code == 401


@pytest.mark.asyncio
async def test_webhook_converges_on_backend_verification_service(
    monkeypatch,
):
    configure_tg_paystack(monkeypatch, uuid4())
    raw_body = json.dumps(
        {
            "event": "charge.success",
            "data": {"reference": "MSF-FOUNDATION"},
        },
        separators=(",", ":"),
    ).encode("utf-8")
    signature = hmac.new(
        b"sk_test_secret",
        raw_body,
        hashlib.sha512,
    ).hexdigest()
    calls = []

    async def authorize(db, **kwargs):
        del db
        calls.append(("authorize", kwargs["reference"]))

    async def confirm(db, **kwargs):
        del db
        calls.append(
            (
                "verify",
                kwargs["reference"],
                kwargs["source"],
            )
        )
        return SimpleNamespace(
            status="success",
            order_number="ORD-TG-PAYSTACK",
            payment_status="paid",
            fulfillment_status="awaiting_fulfillment",
            order_status="paid",
            inventory_deducted=True,
            already_confirmed=False,
        )

    monkeypatch.setattr(
        payments_module,
        "require_authorized_payment_reference",
        authorize,
    )
    monkeypatch.setattr(
        payments_module,
        "_confirm_verified_payment",
        confirm,
    )

    received = False

    async def receive():
        nonlocal received

        if received:
            return {
                "type": "http.request",
                "body": b"",
                "more_body": False,
            }

        received = True
        return {
            "type": "http.request",
            "body": raw_body,
            "more_body": False,
        }

    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/payments/webhook",
            "headers": [
                (
                    b"x-paystack-signature",
                    signature.encode("ascii"),
                ),
            ],
        },
        receive,
    )

    response = await paystack_webhook(
        request=request,
        db=object(),
    )

    assert response["status"] == "success"
    assert calls == [
        ("authorize", "MSF-FOUNDATION"),
        (
            "verify",
            "MSF-FOUNDATION",
            "webhook",
        ),
    ]


def test_legacy_undefined_store_slug_call_is_removed():
    source = inspect.getsource(payments_module)

    assert "get_order_store_slug" not in source
