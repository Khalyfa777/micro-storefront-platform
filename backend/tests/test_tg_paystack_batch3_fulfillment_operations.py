import base64
import inspect
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.config import settings
from app.models import (
    FulfillmentCustomerField,
    FulfillmentDeliveryToken,
    FulfillmentInternalNote,
    NotificationOutbox,
)
from app.services import fulfillment as fulfillment_service
from app.services import fulfillment_operations as operations_service
from app.services import notification_outbox as outbox_service
from app.services import payment_confirmation as payment_service
from app.services.fulfillment import FulfillmentError, apply_customer_action, apply_seller_action
from app.services.fulfillment_operations import (
    FulfillmentOperationsError,
    _validate_value,
    add_internal_audit_note,
)
from app.services.notification_outbox import dispatch_due_notifications


ROOT = Path(__file__).resolve().parents[1]


def configure_encryption(monkeypatch) -> None:
    key = base64.urlsafe_b64encode(bytes(range(32))).decode("ascii")
    monkeypatch.setattr(settings, "FULFILLMENT_ENCRYPTION_KEY", key)


class _ScalarResult:
    def __init__(self, values):
        self._values = list(values)

    def scalars(self):
        return self

    def all(self):
        return list(self._values)

    def scalar_one_or_none(self):
        return self._values[0] if self._values else None


class _FakeSession:
    def __init__(self, result_values=()):
        self.result_values = list(result_values)
        self.added = []

    async def execute(self, _statement):
        return _ScalarResult(self.result_values)

    def add(self, value):
        self.added.append(value)

    async def flush(self):
        for value in self.added:
            if getattr(value, "id", None) is None:
                value.id = uuid4()


def make_job(**overrides):
    values = {
        "id": uuid4(),
        "store_id": uuid4(),
        "order_id": uuid4(),
        "order_item_id": uuid4(),
        "variant_id": uuid4(),
        "inventory_pool_id": None,
        "state": "awaiting_customer",
        "workflow_step": "awaiting_verification_request",
        "fulfillment_mode": "LIVE_ASSISTED_FULFILLMENT",
        "payment_confirmed": True,
        "encrypted_delivery_payload": None,
        "encryption_key_version": None,
        "delivery_payload_expires_at": None,
        "delivery_token_revoked_at": None,
        "completed_at": None,
        "failure_reason": None,
        "internal_note_count": 0,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.parametrize(
    ("field_type", "value", "expected"),
    [
        ("email", " buyer@example.com ", "buyer@example.com"),
        ("phone", "+233 24 000 0000", "+233 24 000 0000"),
        ("checkbox", "yes", True),
        ("number", "12.50", "12.50"),
    ],
)
def test_configurable_customer_information_validation(field_type, value, expected):
    field = FulfillmentCustomerField(
        label="Configured field",
        field_type=field_type,
        is_required=True,
        validation_rules={"min_length": 2, "max_length": 100},
    )
    assert _validate_value(field, value) == expected


def test_configurable_select_rejects_unknown_value():
    field = FulfillmentCustomerField(
        label="Region",
        field_type="select",
        is_required=True,
        validation_rules={"allowed_values": ["GH", "US"]},
    )
    with pytest.raises(FulfillmentOperationsError) as error:
        _validate_value(field, "GB")
    assert error.value.code == "customer_field_invalid"


@pytest.mark.asyncio
async def test_assisted_customer_code_is_encrypted_and_not_logged(monkeypatch):
    configure_encryption(monkeypatch)
    db = _FakeSession()
    job = make_job()
    plaintext = "482991"

    await apply_customer_action(
        db,
        job=job,
        action="submit_verification_code",
        response_value=plaintext,
    )

    fields = [item for item in db.added if isinstance(item, FulfillmentCustomerField)]
    events = [item for item in db.added if item.__class__.__name__ == "FulfillmentEvent"]
    assert len(fields) == 1
    assert fields[0].is_sensitive is True
    assert plaintext not in fields[0].encrypted_value
    assert job.state == "awaiting_seller"
    assert job.workflow_step == "customer_code_submitted"
    assert plaintext not in repr(events[0].event_metadata)


@pytest.mark.asyncio
async def test_internal_note_is_encrypted_and_audit_metadata_is_safe(monkeypatch):
    configure_encryption(monkeypatch)
    db = _FakeSession()
    job = make_job(internal_note_count=0)
    note = "Customer called; do not expose temporary code 774411."

    await add_internal_audit_note(db, job=job, note=note, actor_id=uuid4())

    notes = [item for item in db.added if isinstance(item, FulfillmentInternalNote)]
    events = [item for item in db.added if item.__class__.__name__ == "FulfillmentEvent"]
    assert len(notes) == 1
    assert note not in notes[0].encrypted_note
    assert note not in repr(events[0].event_metadata)
    assert events[0].event_metadata["encrypted"] is True
    assert job.internal_note_count == 1


@pytest.mark.asyncio
async def test_notification_failure_retries_then_dead_letters_without_raising():
    notification = SimpleNamespace(
        status="pending",
        attempt_count=0,
        max_attempts=2,
        next_attempt_at=datetime.now(timezone.utc) - timedelta(seconds=1),
        created_at=datetime.now(timezone.utc),
        last_attempt_at=None,
        delivered_at=None,
        failure_reason=None,
        dead_lettered_at=None,
    )
    db = _FakeSession([notification])

    def provider_failure(_notification):
        raise RuntimeError("provider unavailable; secret=must-not-be-copied")

    first = await dispatch_due_notifications(
        db,
        store_id=uuid4(),
        limit=10,
        deliverer=provider_failure,
    )
    assert first == {
        "selected_count": 1,
        "delivered_count": 0,
        "retry_count": 1,
        "dead_letter_count": 0,
    }
    assert notification.status == "retry"
    assert "must-not-be-copied" not in notification.failure_reason

    notification.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    second = await dispatch_due_notifications(
        db,
        store_id=uuid4(),
        limit=10,
        deliverer=provider_failure,
    )
    assert second["dead_letter_count"] == 1
    assert notification.status == "dead_letter"
    assert notification.dead_lettered_at is not None




def test_customer_information_request_uses_configured_fields_and_safe_audit_metadata():
    service_source = inspect.getsource(operations_service.request_customer_information)
    api_source = (ROOT / "app" / "api" / "v1" / "fulfillment_operations.py").read_text()
    assert "FulfillmentCustomerField.field_key.in_(requested)" in service_source
    assert "FulfillmentCustomerField.customer_visible.is_(True)" in service_source
    assert "field.is_required = True" in service_source
    assert '"message_present"' in service_source
    assert '"message_length"' in service_source
    assert '"message": payload.message' not in api_source

def test_outbox_schema_enforces_exactly_once_event_channel_recipient():
    names = {constraint.name for constraint in NotificationOutbox.__table__.constraints}
    assert "uq_notification_outbox_event_channel_recipient" in names
    assert "ck_notification_outbox_attempts_valid" in names
    assert "ck_notification_outbox_status_valid" in names


def test_delivery_token_schema_is_hashed_order_scoped_and_revocable():
    columns = FulfillmentDeliveryToken.__table__.columns
    assert "token_hash" in columns
    assert "order_id" in columns
    assert "store_id" in columns
    assert "expires_at" in columns
    assert "revoked_at" in columns
    assert "token" not in columns


def test_confirmed_payment_enqueues_without_provider_io_and_is_duplicate_safe():
    payment_source = inspect.getsource(payment_service.confirm_payment)
    enqueue_source = inspect.getsource(outbox_service.enqueue_confirmed_payment_notifications)
    assert payment_source.count("enqueue_confirmed_payment_notifications(") == 2
    assert "on_conflict_do_nothing" in enqueue_source
    assert "_deliver(" not in enqueue_source
    assert "_send_email_sync(" not in enqueue_source
    assert payment_source.index("enqueue_confirmed_payment_notifications(") < payment_source.index("await db.commit()")


def test_provider_delivery_is_separate_from_payment_confirmation_transaction():
    payment_source = inspect.getsource(payment_service.confirm_payment)
    assert "dispatch_due_notifications" not in payment_source
    assert "smtplib" not in payment_source
    assert "provider I/O" in payment_source


def test_queue_and_delivery_token_queries_are_tenant_and_order_scoped():
    queue_source = (ROOT / "app" / "api" / "v1" / "fulfillment_operations.py").read_text()
    token_source = inspect.getsource(fulfillment_service.require_delivery_token_jobs)
    assert "FulfillmentJob.store_id == store.id" in queue_source
    assert "require_store_owner" in queue_source
    assert "FulfillmentJob.order_id == grant.order_id" in token_source
    assert "FulfillmentJob.store_id == grant.store_id" in token_source
    assert "slug" not in token_source


def test_customer_submission_is_bound_to_claimed_job_not_all_order_items():
    source = (ROOT / "app" / "api" / "v1" / "fulfillment_operations.py").read_text()
    assert "candidate.id == payload.job_id" in source
    assert "jobs=[job]" in source


def test_no_delivery_before_confirmed_payment_and_reveal_is_at_most_once_by_state():
    grant_source = inspect.getsource(fulfillment_service.issue_delivery_grant)
    reveal_source = inspect.getsource(fulfillment_service.reveal_delivery)
    assert 'order.payment_status != "paid"' in grant_source
    assert "FulfillmentJob.payment_confirmed.is_(True)" in grant_source
    assert 'FulfillmentInventoryItem.state.in_(["reserved", "delivered"])' in reveal_source
    assert 'if item.state == "reserved"' in reveal_source
    assert 'item.state = "delivered"' in reveal_source


def test_seller_failure_and_cancellation_require_reasons():
    source = inspect.getsource(apply_seller_action)
    assert "failure_reason_required" in source
    assert "cancellation_reason_required" in source
    assert "_release_job_reservation" in source


@pytest.mark.asyncio
async def test_terminal_job_rejects_additional_seller_action():
    job = make_job(state="completed", workflow_step="completed")
    with pytest.raises(FulfillmentError) as error:
        await apply_seller_action(
            _FakeSession(),
            job=job,
            action="complete",
            delivery_payload=None,
            actor_id=uuid4(),
        )
    assert error.value.code == "job_terminal"


def test_alerts_cover_inventory_capacity_expiry_and_notification_failures():
    source = inspect.getsource(operations_service.build_fulfillment_alerts)
    for token in {
        "low_inventory",
        "inventory_exhausted",
        "low_shared_capacity",
        "shared_capacity_exhausted",
        "job_nearing_expiry",
        "assisted_job_overdue",
        "notification_failure",
    }:
        assert token in source
    assert "capacity_reserved" in source
    assert "capacity_allocated" in source


def test_inventory_assignment_has_double_reservation_guard():
    source = inspect.getsource(operations_service.assign_inventory_item)
    assert "assigned_order_item_id == job.order_item_id" in source
    assert "inventory_already_assigned" in source
    assert ".with_for_update()" in source


def test_public_delivery_page_keeps_token_out_of_url_and_persistent_storage():
    source = (ROOT.parent / "storefront-web" / "app" / "delivery" / "page.tsx").read_text()
    assert "sessionStorage" in source
    assert "localStorage" not in source
    assert '"X-Delivery-Token"' in source
    assert "delivery_token=" not in source
    assert "job_id: job.job_id" in source
