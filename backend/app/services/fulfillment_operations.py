from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Iterable, Mapping
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    FulfillmentCustomerField,
    FulfillmentEvent,
    FulfillmentInventoryItem,
    FulfillmentInternalNote,
    FulfillmentJob,
    InventoryPool,
    NotificationOutbox,
    ProductOrderField,
    ProductVariant,
)
from app.services.fulfillment_crypto import (
    decrypt_fulfillment_payload,
    encrypt_fulfillment_payload,
)


_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_PATTERN = re.compile(r"^\+?[0-9][0-9 ()-]{5,28}[0-9]$")
_ACTIVE_STATES = {
    "pending",
    "awaiting_inventory",
    "awaiting_seller",
    "awaiting_customer",
    "processing",
    "prepared",
    "delivered",
}


class FulfillmentOperationsError(Exception):
    def __init__(self, code: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _audit_event(
    job: FulfillmentJob,
    *,
    actor_type: str,
    actor_id: UUID | None,
    event_type: str,
    from_state: str | None = None,
    to_state: str | None = None,
    metadata: Mapping[str, object] | None = None,
) -> FulfillmentEvent:
    return FulfillmentEvent(
        store_id=job.store_id,
        job_id=job.id,
        order_id=job.order_id,
        order_item_id=job.order_item_id,
        actor_type=actor_type,
        actor_id=actor_id,
        event_type=event_type,
        from_state=from_state,
        to_state=to_state,
        event_metadata=dict(metadata or {}),
    )


def _validate_value(field: FulfillmentCustomerField, value: object) -> object:
    rules = dict(field.validation_rules or {})
    field_type = field.field_type

    if field_type == "checkbox":
        if isinstance(value, bool):
            normalized: object = value
        elif str(value).strip().lower() in {"true", "1", "yes", "on"}:
            normalized = True
        elif str(value).strip().lower() in {"false", "0", "no", "off"}:
            normalized = False
        else:
            raise FulfillmentOperationsError(
                "customer_field_invalid",
                f"{field.label} must be true or false.",
                status_code=422,
            )
        if field.is_required and normalized is not True:
            raise FulfillmentOperationsError(
                "customer_field_invalid",
                f"{field.label} must be confirmed.",
                status_code=422,
            )
        return normalized

    if field_type == "number":
        try:
            number = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError) as error:
            raise FulfillmentOperationsError(
                "customer_field_invalid",
                f"{field.label} must be a valid number.",
                status_code=422,
            ) from error
        if not number.is_finite():
            raise FulfillmentOperationsError(
                "customer_field_invalid",
                f"{field.label} must be a finite number.",
                status_code=422,
            )
        if rules.get("min") is not None and number < Decimal(str(rules["min"])):
            raise FulfillmentOperationsError(
                "customer_field_invalid",
                f"{field.label} is below the minimum allowed value.",
                status_code=422,
            )
        if rules.get("max") is not None and number > Decimal(str(rules["max"])):
            raise FulfillmentOperationsError(
                "customer_field_invalid",
                f"{field.label} is above the maximum allowed value.",
                status_code=422,
            )
        return format(number, "f")

    text_value = str(value).strip()
    if not text_value:
        if field.is_required:
            raise FulfillmentOperationsError(
                "customer_field_required",
                f"{field.label} is required.",
                status_code=422,
            )
        return ""
    if len(text_value) > int(rules.get("max_length", 2000)):
        raise FulfillmentOperationsError(
            "customer_field_invalid",
            f"{field.label} is too long.",
            status_code=422,
        )
    if len(text_value) < int(rules.get("min_length", 0)):
        raise FulfillmentOperationsError(
            "customer_field_invalid",
            f"{field.label} is too short.",
            status_code=422,
        )
    if field_type == "email" and _EMAIL_PATTERN.fullmatch(text_value) is None:
        raise FulfillmentOperationsError(
            "customer_field_invalid",
            f"{field.label} must be a valid email address.",
            status_code=422,
        )
    if field_type == "phone" and _PHONE_PATTERN.fullmatch(text_value) is None:
        raise FulfillmentOperationsError(
            "customer_field_invalid",
            f"{field.label} must be a valid phone number.",
            status_code=422,
        )
    allowed_values = rules.get("allowed_values")
    if field_type in {"select", "radio"} and isinstance(allowed_values, list):
        if text_value not in {str(item) for item in allowed_values}:
            raise FulfillmentOperationsError(
                "customer_field_invalid",
                f"{field.label} contains an invalid selection.",
                status_code=422,
            )
    try:
        if field_type == "date":
            date.fromisoformat(text_value)
        elif field_type == "time":
            time.fromisoformat(text_value)
        elif field_type == "datetime":
            datetime.fromisoformat(text_value.replace("Z", "+00:00"))
    except ValueError as error:
        raise FulfillmentOperationsError(
            "customer_field_invalid",
            f"{field.label} must be a valid {field_type} value.",
            status_code=422,
        ) from error
    return text_value


async def initialize_job_customer_fields(
    db: AsyncSession,
    *,
    job: FulfillmentJob,
    product_id: UUID,
    required_keys: Iterable[str],
    selected_options: Mapping[str, object],
) -> int:
    required = {str(key).strip().lower() for key in required_keys}
    result = await db.execute(
        select(ProductOrderField)
        .options(selectinload(ProductOrderField.options))
        .where(
            ProductOrderField.product_id == product_id,
            ProductOrderField.is_active.is_(True),
        )
        .order_by(ProductOrderField.sort_order, ProductOrderField.id)
    )
    definitions = [
        field
        for field in result.scalars().unique().all()
        if field.collection_phase == "fulfillment" or field.key in required
    ]
    missing_definitions = sorted(required - {field.key for field in definitions})
    if missing_definitions:
        raise FulfillmentOperationsError(
            "customer_field_definition_missing",
            "Required customer field definitions are missing: "
            + ", ".join(missing_definitions)
            + ".",
            status_code=422,
        )

    created = 0
    for definition in definitions:
        rules = dict(definition.validation_rules or {})
        if definition.field_type in {"select", "radio"}:
            rules["allowed_values"] = [
                option.value for option in definition.options if option.is_active
            ]
        customer_field = FulfillmentCustomerField(
            store_id=job.store_id,
            job_id=job.id,
            order_id=job.order_id,
            order_item_id=job.order_item_id,
            field_key=definition.key,
            label=definition.label,
            field_type=definition.field_type,
            is_required=(definition.key in required or definition.is_required),
            is_sensitive=definition.is_sensitive,
            customer_visible=definition.customer_visible,
            seller_visible=definition.seller_visible,
            validation_rules=rules,
        )
        db.add(customer_field)
        await db.flush()
        if definition.key in selected_options:
            normalized = _validate_value(customer_field, selected_options[definition.key])
            customer_field.encrypted_value = encrypt_fulfillment_payload(
                {"value": normalized},
                store_id=job.store_id,
                context=f"customer-field:{customer_field.id}",
            )
            customer_field.encryption_key_version = 1
            customer_field.has_value = True
            customer_field.submitted_by_type = "customer"
            customer_field.submitted_at = utc_now()
        created += 1
    return created


async def customer_fields_complete(db: AsyncSession, *, job_id: UUID) -> bool:
    result = await db.execute(
        select(func.count(FulfillmentCustomerField.id)).where(
            FulfillmentCustomerField.job_id == job_id,
            FulfillmentCustomerField.is_required.is_(True),
            FulfillmentCustomerField.has_value.is_(False),
        )
    )
    return int(result.scalar_one()) == 0


def _resume_state(mode: str) -> tuple[str, str]:
    if mode in {"INSTANT_CODE", "INSTANT_PIN_PAIR", "INSTANT_LINK"}:
        return "prepared", "delivery_ready"
    if mode == "MANUAL_INVITATION":
        return "awaiting_seller", "awaiting_invitation"
    if mode == "MANUAL_ACCOUNT_SETUP":
        return "awaiting_seller", "awaiting_account_setup"
    if mode == "LIVE_ASSISTED_FULFILLMENT":
        return "awaiting_seller", "awaiting_number_assignment"
    if mode == "CUSTOMER_ACTION_REQUIRED":
        return "awaiting_customer", "awaiting_customer_action"
    if mode == "SHARED_CAPACITY":
        return "awaiting_seller", "capacity_allocated"
    return "awaiting_seller", "awaiting_manual_delivery"


async def refresh_job_after_customer_information(
    db: AsyncSession,
    *,
    job: FulfillmentJob,
    actor_type: str,
    actor_id: UUID | None,
) -> None:
    if not job.payment_confirmed or job.state in {"completed", "cancelled", "failed", "expired"}:
        return
    if not await customer_fields_complete(db, job_id=job.id):
        if job.workflow_step != "awaiting_customer_information":
            previous = job.state
            job.state = "awaiting_customer"
            job.workflow_step = "awaiting_customer_information"
            db.add(
                _audit_event(
                    job,
                    actor_type=actor_type,
                    actor_id=actor_id,
                    event_type="customer_information_required",
                    from_state=previous,
                    to_state=job.state,
                )
            )
        return
    if job.workflow_step == "awaiting_customer_information":
        previous = job.state
        job.state, job.workflow_step = _resume_state(job.fulfillment_mode)
        db.add(
            _audit_event(
                job,
                actor_type=actor_type,
                actor_id=actor_id,
                event_type="customer_information_complete",
                from_state=previous,
                to_state=job.state,
            )
        )


async def list_customer_fields(
    db: AsyncSession,
    *,
    job_id: UUID,
    viewer: str,
    include_non_sensitive_values: bool,
) -> list[dict[str, object]]:
    result = await db.execute(
        select(FulfillmentCustomerField)
        .where(FulfillmentCustomerField.job_id == job_id)
        .order_by(FulfillmentCustomerField.created_at, FulfillmentCustomerField.id)
    )
    response: list[dict[str, object]] = []
    for field in result.scalars().all():
        if viewer == "customer" and not field.customer_visible:
            continue
        if viewer == "seller" and not field.seller_visible:
            continue
        value: object | None = None
        if include_non_sensitive_values and field.has_value and not field.is_sensitive:
            payload = decrypt_fulfillment_payload(
                field.encrypted_value or "",
                store_id=field.store_id,
                context=f"customer-field:{field.id}",
            )
            value = payload.get("value")
        response.append(
            {
                "field_key": field.field_key,
                "label": field.label,
                "field_type": field.field_type,
                "is_required": field.is_required,
                "is_sensitive": field.is_sensitive,
                "customer_visible": field.customer_visible,
                "seller_visible": field.seller_visible,
                "validation_rules": dict(field.validation_rules or {}),
                "has_value": field.has_value,
                "submitted_at": field.submitted_at,
                "value": value,
            }
        )
    return response


async def submit_customer_information(
    db: AsyncSession,
    *,
    jobs: list[FulfillmentJob],
    values: Mapping[str, object],
    actor_type: str,
    actor_id: UUID | None,
) -> int:
    if not jobs:
        raise FulfillmentOperationsError(
            "delivery_token_invalid", "Delivery access is invalid.", status_code=404
        )
    job_ids = [job.id for job in jobs]
    result = await db.execute(
        select(FulfillmentCustomerField)
        .where(FulfillmentCustomerField.job_id.in_(job_ids))
        .order_by(FulfillmentCustomerField.job_id, FulfillmentCustomerField.field_key)
        .with_for_update()
    )
    fields = list(result.scalars().all())
    normalized_values = {str(key).strip().lower(): value for key, value in values.items()}
    known_keys = {
        field.field_key
        for field in fields
        if actor_type != "customer" or field.customer_visible
    }
    unknown = sorted(set(normalized_values) - known_keys)
    if unknown:
        raise FulfillmentOperationsError(
            "customer_field_unknown",
            "Unknown customer information field(s): " + ", ".join(unknown) + ".",
            status_code=422,
        )

    updated = 0
    jobs_by_id = {job.id: job for job in jobs}
    for field in fields:
        if field.field_key not in normalized_values:
            continue
        if actor_type == "customer" and not field.customer_visible:
            raise FulfillmentOperationsError(
                "customer_field_not_visible",
                "That customer information field is not available.",
                status_code=404,
            )
        normalized = _validate_value(field, normalized_values[field.field_key])
        field.encrypted_value = encrypt_fulfillment_payload(
            {"value": normalized},
            store_id=field.store_id,
            context=f"customer-field:{field.id}",
        )
        field.encryption_key_version = 1
        field.has_value = True
        field.submitted_by_type = actor_type
        field.submitted_by_id = actor_id
        field.submitted_at = utc_now()
        job = jobs_by_id[field.job_id]
        db.add(
            _audit_event(
                job,
                actor_type=actor_type,
                actor_id=actor_id,
                event_type="customer_information_updated",
                metadata={
                    "field_key": field.field_key,
                    "sensitive": field.is_sensitive,
                },
            )
        )
        updated += 1

    for job in jobs:
        await refresh_job_after_customer_information(
            db,
            job=job,
            actor_type=actor_type,
            actor_id=actor_id,
        )
    return updated


async def request_customer_information(
    db: AsyncSession,
    *,
    job: FulfillmentJob,
    field_keys: Iterable[str],
    message: str | None,
    actor_id: UUID,
) -> int:
    requested = sorted(
        {
            str(key).strip().lower()
            for key in field_keys
            if str(key).strip()
        }
    )
    if not requested:
        raise FulfillmentOperationsError(
            "customer_fields_required",
            "Select at least one configured customer information field.",
            status_code=422,
        )

    result = await db.execute(
        select(FulfillmentCustomerField)
        .where(
            FulfillmentCustomerField.job_id == job.id,
            FulfillmentCustomerField.store_id == job.store_id,
            FulfillmentCustomerField.field_key.in_(requested),
            FulfillmentCustomerField.customer_visible.is_(True),
        )
        .order_by(FulfillmentCustomerField.field_key)
        .with_for_update()
    )
    fields = list(result.scalars().all())
    found = {field.field_key for field in fields}
    missing = sorted(set(requested) - found)
    if missing:
        raise FulfillmentOperationsError(
            "customer_field_unavailable",
            "One or more requested customer information fields are unavailable.",
            status_code=422,
        )

    for field in fields:
        field.is_required = True

    normalized_message = str(message or "").strip()
    if normalized_message:
        job.customer_instructions = normalized_message[:1000]

    previous = job.state
    job.state = "awaiting_customer"
    job.workflow_step = "awaiting_customer_information"
    db.add(
        _audit_event(
            job,
            actor_type="seller",
            actor_id=actor_id,
            event_type="customer_information_requested",
            from_state=previous,
            to_state=job.state,
            metadata={
                "field_keys": requested,
                "message_present": bool(normalized_message),
                "message_length": len(normalized_message),
            },
        )
    )
    return len(fields)


async def reveal_customer_field(
    db: AsyncSession,
    *,
    job: FulfillmentJob,
    field_key: str,
    actor_id: UUID,
) -> object:
    result = await db.execute(
        select(FulfillmentCustomerField)
        .where(
            FulfillmentCustomerField.job_id == job.id,
            FulfillmentCustomerField.store_id == job.store_id,
            FulfillmentCustomerField.field_key == field_key,
            FulfillmentCustomerField.seller_visible.is_(True),
        )
        .with_for_update()
    )
    field = result.scalar_one_or_none()
    if field is None or not field.has_value or not field.encrypted_value:
        raise FulfillmentOperationsError(
            "customer_field_unavailable",
            "Customer information is not available.",
            status_code=404,
        )
    payload = decrypt_fulfillment_payload(
        field.encrypted_value,
        store_id=field.store_id,
        context=f"customer-field:{field.id}",
    )
    db.add(
        _audit_event(
            job,
            actor_type="seller",
            actor_id=actor_id,
            event_type="customer_information_revealed",
            metadata={"field_key": field.field_key, "sensitive": field.is_sensitive},
        )
    )
    return payload.get("value")


async def assign_inventory_item(
    db: AsyncSession,
    *,
    job: FulfillmentJob,
    inventory_item_id: UUID,
    actor_id: UUID,
) -> None:
    assigned_result = await db.execute(
        select(FulfillmentInventoryItem)
        .where(
            FulfillmentInventoryItem.store_id == job.store_id,
            FulfillmentInventoryItem.assigned_order_item_id == job.order_item_id,
            FulfillmentInventoryItem.state.in_(["reserved", "delivered"]),
        )
        .order_by(FulfillmentInventoryItem.id)
        .with_for_update()
    )
    already_assigned = list(assigned_result.scalars().all())
    if already_assigned:
        if (
            len(already_assigned) == 1
            and already_assigned[0].id == inventory_item_id
        ):
            return
        raise FulfillmentOperationsError(
            "inventory_already_assigned",
            "Inventory is already assigned to this order item.",
            status_code=409,
        )

    result = await db.execute(
        select(FulfillmentInventoryItem)
        .where(
            FulfillmentInventoryItem.id == inventory_item_id,
            FulfillmentInventoryItem.store_id == job.store_id,
        )
        .with_for_update()
    )
    item = result.scalar_one_or_none()
    if item is None or item.state != "available":
        raise FulfillmentOperationsError(
            "inventory_item_unavailable",
            "The selected inventory item is unavailable.",
            status_code=409,
        )
    if item.variant_id is not None and item.variant_id != job.variant_id:
        raise FulfillmentOperationsError(
            "inventory_item_mismatch",
            "The selected inventory item does not belong to this variant.",
            status_code=409,
        )
    if item.inventory_pool_id is not None and item.inventory_pool_id != job.inventory_pool_id:
        raise FulfillmentOperationsError(
            "inventory_item_mismatch",
            "The selected inventory item does not belong to this inventory pool.",
            status_code=409,
        )
    item.state = "reserved"
    item.assigned_order_item_id = job.order_item_id
    item.reserved_at = utc_now()
    item.reserved_until = None
    previous = job.state
    if job.payment_confirmed and job.fulfillment_mode in {
        "INSTANT_CODE",
        "INSTANT_PIN_PAIR",
        "INSTANT_LINK",
    }:
        job.state = "prepared"
        job.workflow_step = "delivery_ready"
    db.add(
        _audit_event(
            job,
            actor_type="seller",
            actor_id=actor_id,
            event_type="inventory_item_assigned",
            from_state=previous,
            to_state=job.state,
            metadata={"inventory_item_id": str(item.id)},
        )
    )


async def add_internal_audit_note(
    db: AsyncSession,
    *,
    job: FulfillmentJob,
    note: str,
    actor_id: UUID,
) -> None:
    normalized = note.strip()
    if not normalized:
        raise FulfillmentOperationsError(
            "audit_note_required", "Audit note is required.", status_code=422
        )
    internal_note = FulfillmentInternalNote(
        store_id=job.store_id,
        job_id=job.id,
        order_id=job.order_id,
        order_item_id=job.order_item_id,
        actor_id=actor_id,
        encrypted_note="",
        encryption_key_version=1,
    )
    db.add(internal_note)
    await db.flush()
    internal_note.encrypted_note = encrypt_fulfillment_payload(
        {"note": normalized},
        store_id=job.store_id,
        context=f"internal-note:{internal_note.id}",
    )
    job.internal_note_count += 1
    db.add(
        _audit_event(
            job,
            actor_type="seller",
            actor_id=actor_id,
            event_type="internal_note_added",
            metadata={
                "note_id": str(internal_note.id),
                "character_count": len(normalized),
                "encrypted": True,
            },
        )
    )


async def expire_assisted_jobs(
    db: AsyncSession,
    *,
    store_id: UUID,
) -> int:
    now = utc_now()
    result = await db.execute(
        select(FulfillmentJob)
        .where(
            FulfillmentJob.store_id == store_id,
            FulfillmentJob.fulfillment_mode == "LIVE_ASSISTED_FULFILLMENT",
            FulfillmentJob.expires_at.is_not(None),
            FulfillmentJob.expires_at <= now,
            FulfillmentJob.state.in_(list(_ACTIVE_STATES)),
        )
        .order_by(FulfillmentJob.expires_at, FulfillmentJob.id)
        .with_for_update(skip_locked=True)
    )
    expired = 0
    for job in result.scalars().all():
        previous = job.state
        job.state = "expired"
        job.workflow_step = "expired"
        job.failure_reason = "Assisted fulfillment expired before completion."
        job.delivery_token_revoked_at = now
        db.add(
            _audit_event(
                job,
                actor_type="system",
                actor_id=None,
                event_type="assisted_job_expired",
                from_state=previous,
                to_state="expired",
                metadata={"expired_at": now.isoformat()},
            )
        )
        expired += 1
    return expired


async def build_fulfillment_alerts(
    db: AsyncSession,
    *,
    store_id: UUID,
) -> list[dict[str, object]]:
    now = utc_now()
    alerts: list[dict[str, object]] = []

    variant_result = await db.execute(
        select(ProductVariant).where(
            ProductVariant.store_id == store_id,
            ProductVariant.is_active.is_(True),
        )
    )
    variants = list(variant_result.scalars().all())
    pool_ids = {variant.inventory_pool_id for variant in variants if variant.inventory_pool_id}
    pools: dict[UUID, InventoryPool] = {}
    if pool_ids:
        pool_result = await db.execute(
            select(InventoryPool).where(
                InventoryPool.store_id == store_id,
                InventoryPool.id.in_(pool_ids),
            )
        )
        pools = {pool.id: pool for pool in pool_result.scalars().all()}

    unique_counts_result = await db.execute(
        select(
            FulfillmentInventoryItem.variant_id,
            func.count(FulfillmentInventoryItem.id),
        )
        .where(
            FulfillmentInventoryItem.store_id == store_id,
            FulfillmentInventoryItem.state == "available",
            FulfillmentInventoryItem.variant_id.is_not(None),
        )
        .group_by(FulfillmentInventoryItem.variant_id)
    )
    unique_counts = {variant_id: int(count) for variant_id, count in unique_counts_result.all()}

    for variant in variants:
        threshold = max(int(variant.low_stock_threshold or 0), 0)
        available: int | None = None
        alert_type: str | None = None
        if variant.inventory_type == "UNIQUE":
            available = unique_counts.get(variant.id, 0)
            alert_type = "inventory_exhausted" if available == 0 else "low_inventory"
        elif variant.inventory_type == "SHARED_CAPACITY":
            if variant.inventory_pool_id and variant.inventory_pool_id in pools:
                pool = pools[variant.inventory_pool_id]
                available = int(pool.capacity_total or 0) - int(pool.capacity_reserved) - int(pool.capacity_allocated)
            elif variant.capacity is not None:
                available = int(variant.capacity) - int(variant.capacity_reserved) - int(variant.capacity_allocated)
            alert_type = (
                "shared_capacity_exhausted" if available == 0 else "low_shared_capacity"
            )
        if available is None or alert_type is None:
            continue
        if available == 0 or (threshold > 0 and available <= threshold):
            alerts.append(
                {
                    "alert_type": alert_type,
                    "severity": "critical" if available == 0 else "warning",
                    "title": "Inventory needs attention",
                    "detail": f"{variant.name} has {available} available unit(s).",
                    "variant_id": variant.id,
                    "available_units": available,
                    "threshold": threshold,
                }
            )

    jobs_result = await db.execute(
        select(FulfillmentJob).where(
            FulfillmentJob.store_id == store_id,
            FulfillmentJob.state.in_(list(_ACTIVE_STATES)),
        )
    )
    for job in jobs_result.scalars().all():
        if job.expires_at and job.expires_at <= now:
            alerts.append(
                {
                    "alert_type": "assisted_job_overdue",
                    "severity": "critical",
                    "title": "Assisted fulfillment overdue",
                    "detail": "A time-sensitive fulfillment job has expired.",
                    "job_id": job.id,
                    "order_id": job.order_id,
                    "due_at": job.expires_at,
                }
            )
        elif job.action_due_at and job.action_due_at <= now + timedelta(minutes=30):
            alerts.append(
                {
                    "alert_type": "job_nearing_expiry",
                    "severity": "warning",
                    "title": "Fulfillment action due soon",
                    "detail": "A fulfillment job needs action soon.",
                    "job_id": job.id,
                    "order_id": job.order_id,
                    "due_at": job.action_due_at,
                }
            )

    notification_result = await db.execute(
        select(NotificationOutbox).where(
            NotificationOutbox.store_id == store_id,
            NotificationOutbox.status.in_(["retry", "dead_letter"]),
        )
    )
    for notification in notification_result.scalars().all():
        alerts.append(
            {
                "alert_type": "notification_failure",
                "severity": "critical" if notification.status == "dead_letter" else "warning",
                "title": "Seller notification failed",
                "detail": notification.failure_reason or "Notification delivery needs attention.",
                "order_id": notification.order_id,
                "notification_id": notification.id,
            }
        )

    return alerts
