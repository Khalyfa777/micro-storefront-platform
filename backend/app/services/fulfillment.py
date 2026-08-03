from __future__ import annotations

import hmac
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Iterable, Mapping
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import (
    FulfillmentCustomerField,
    FulfillmentDeliveryToken,
    FulfillmentEvent,
    FulfillmentInventoryItem,
    FulfillmentJob,
    InventoryPool,
    Order,
    OrderItem,
    ProductVariant,
)
from app.services.fulfillment_crypto import (
    decrypt_fulfillment_payload,
    encrypt_fulfillment_payload,
    fingerprint_fulfillment_payload,
    generate_delivery_token,
    hash_delivery_token,
)
from app.services.fulfillment_operations import (
    FulfillmentOperationsError,
    customer_fields_complete,
    initialize_job_customer_fields,
)


INSTANT_MODES = frozenset(
    {"INSTANT_CODE", "INSTANT_PIN_PAIR", "INSTANT_LINK"}
)
TERMINAL_JOB_STATES = frozenset({"completed", "cancelled", "failed", "expired"})


class FulfillmentError(Exception):
    def __init__(self, code: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class DeliveryGrant:
    token: str
    expires_at: datetime
    job_count: int


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def variant_snapshot(variant: ProductVariant) -> dict[str, object]:
    return {
        "variant_id": str(variant.id),
        "name": variant.name,
        "price": format(Decimal(variant.price), ".2f"),
        "currency": variant.currency,
        "fulfillment_mode": variant.fulfillment_mode,
        "inventory_type": variant.inventory_type,
        "inventory_pool_id": (
            str(variant.inventory_pool_id) if variant.inventory_pool_id else None
        ),
        "required_customer_field_keys": list(
            variant.required_customer_field_keys or []
        ),
        "expected_delivery_minutes": variant.expected_delivery_minutes,
        "notification_priority": variant.notification_priority,
    }


def validate_variant_customer_fields(
    *,
    required_keys: Iterable[str],
    product_fields: Iterable[Any],
) -> None:
    active_keys = {
        str(field.key).strip().lower()
        for field in product_fields
        if bool(field.is_active)
    }
    missing = sorted(set(required_keys) - active_keys)
    if missing:
        raise FulfillmentError(
            "variant_customer_fields_invalid",
            "Variant-required customer fields are not active product fields: "
            + ", ".join(missing)
            + ".",
            status_code=422,
        )


def required_customer_data(
    *,
    variant: ProductVariant,
    selected_options: Mapping[str, object],
) -> dict[str, object]:
    keys = list(variant.required_customer_field_keys or [])
    return {
        key: selected_options[key]
        for key in keys
        if key in selected_options
    }


def _event(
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


async def _lock_pool(
    db: AsyncSession,
    *,
    store_id: UUID,
    pool_id: UUID,
    require_active: bool = True,
) -> InventoryPool:
    result = await db.execute(
        select(InventoryPool)
        .where(InventoryPool.id == pool_id, InventoryPool.store_id == store_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    pool = result.scalar_one_or_none()
    if pool is None or (require_active and not pool.is_active):
        raise FulfillmentError(
            "inventory_pool_unavailable",
            "The selected inventory pool is unavailable.",
            status_code=409,
        )
    return pool


async def _lock_variant(
    db: AsyncSession,
    *,
    store_id: UUID,
    variant_id: UUID,
) -> ProductVariant:
    result = await db.execute(
        select(ProductVariant)
        .where(
            ProductVariant.id == variant_id,
            ProductVariant.store_id == store_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    variant = result.scalar_one_or_none()
    if variant is None:
        raise FulfillmentError(
            "variant_not_found",
            "The selected product variant is unavailable.",
            status_code=409,
        )
    return variant


async def _reserve_unique_inventory(
    db: AsyncSession,
    *,
    order_item: OrderItem,
    variant: ProductVariant,
    quantity: int,
) -> None:
    conditions = [
        FulfillmentInventoryItem.store_id == order_item.store_id,
        FulfillmentInventoryItem.state == "available",
        (
            (FulfillmentInventoryItem.expires_at.is_(None))
            | (FulfillmentInventoryItem.expires_at > utc_now())
        ),
    ]
    if variant.inventory_pool_id is not None:
        pool = await _lock_pool(
            db,
            store_id=order_item.store_id,
            pool_id=variant.inventory_pool_id,
        )
        if pool.pool_type != "UNIQUE":
            raise FulfillmentError(
                "inventory_pool_type_mismatch",
                "The variant inventory pool is incompatible.",
                status_code=409,
            )
        conditions.append(
            FulfillmentInventoryItem.inventory_pool_id == variant.inventory_pool_id
        )
    else:
        conditions.append(FulfillmentInventoryItem.variant_id == variant.id)

    result = await db.execute(
        select(FulfillmentInventoryItem)
        .where(*conditions)
        .order_by(FulfillmentInventoryItem.created_at, FulfillmentInventoryItem.id)
        .limit(quantity)
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    )
    items = list(result.scalars().all())
    if len(items) != quantity:
        raise FulfillmentError(
            "unique_inventory_exhausted",
            "This variant does not have enough available inventory.",
            status_code=409,
        )

    now = utc_now()
    reserved_until = now + timedelta(
        seconds=settings.FULFILLMENT_RESERVATION_TTL_SECONDS
    )
    for inventory_item in items:
        inventory_item.state = "reserved"
        inventory_item.assigned_order_item_id = order_item.id
        inventory_item.reserved_at = now
        inventory_item.reserved_until = reserved_until


async def _reserve_shared_capacity(
    db: AsyncSession,
    *,
    variant: ProductVariant,
    quantity: int,
) -> tuple[str, int]:
    if variant.inventory_pool_id is not None:
        pool = await _lock_pool(
            db,
            store_id=variant.store_id,
            pool_id=variant.inventory_pool_id,
        )
        if pool.pool_type != "SHARED_CAPACITY" or pool.capacity_total is None:
            raise FulfillmentError(
                "inventory_pool_type_mismatch",
                "The variant capacity pool is incompatible.",
                status_code=409,
            )
        available = pool.capacity_total - pool.capacity_reserved - pool.capacity_allocated
        if available < quantity:
            raise FulfillmentError(
                "shared_capacity_exhausted",
                "This variant does not have enough available capacity.",
                status_code=409,
            )
        pool.capacity_reserved += quantity
        return "POOL", quantity

    locked_variant = await _lock_variant(
        db,
        store_id=variant.store_id,
        variant_id=variant.id,
    )
    if locked_variant.capacity is None:
        raise FulfillmentError(
            "variant_capacity_missing",
            "The variant capacity is not configured.",
            status_code=409,
        )
    available = (
        locked_variant.capacity
        - locked_variant.capacity_reserved
        - locked_variant.capacity_allocated
    )
    if available < quantity:
        raise FulfillmentError(
            "shared_capacity_exhausted",
            "This variant does not have enough available capacity.",
            status_code=409,
        )
    locked_variant.capacity_reserved += quantity
    return "VARIANT", quantity


async def reserve_and_create_fulfillment_job(
    db: AsyncSession,
    *,
    order: Order,
    order_item: OrderItem,
    variant: ProductVariant,
) -> FulfillmentJob:
    existing = await db.execute(
        select(FulfillmentJob).where(FulfillmentJob.order_item_id == order_item.id)
    )
    existing_job = existing.scalar_one_or_none()
    if existing_job is not None:
        return existing_job

    data = required_customer_data(
        variant=variant,
        selected_options=order_item.selected_options or {},
    )
    capacity_source = "NONE"
    capacity_units = 0
    if variant.inventory_type == "UNIQUE":
        await _reserve_unique_inventory(
            db,
            order_item=order_item,
            variant=variant,
            quantity=order_item.quantity,
        )
    elif variant.inventory_type == "SHARED_CAPACITY":
        capacity_source, capacity_units = await _reserve_shared_capacity(
            db,
            variant=variant,
            quantity=order_item.quantity,
        )

    job = FulfillmentJob(
        store_id=order.store_id,
        order_id=order.id,
        order_item_id=order_item.id,
        variant_id=variant.id,
        inventory_pool_id=variant.inventory_pool_id,
        fulfillment_mode=variant.fulfillment_mode,
        state="pending",
        workflow_step="awaiting_payment",
        payment_confirmed=False,
        quantity=order_item.quantity,
        required_customer_data=data,
        variant_snapshot=variant_snapshot(variant),
        customer_instructions=variant.customer_instructions,
        seller_instructions=variant.seller_instructions,
        expected_delivery_minutes=variant.expected_delivery_minutes,
        notification_priority=variant.notification_priority,
        capacity_source=capacity_source,
        capacity_units=capacity_units,
    )
    db.add(job)
    await db.flush()
    try:
        await initialize_job_customer_fields(
            db,
            job=job,
            product_id=order_item.product_id,
            required_keys=variant.required_customer_field_keys or [],
            selected_options=order_item.selected_options or {},
        )
    except FulfillmentOperationsError as error:
        raise FulfillmentError(
            error.code,
            error.message,
            status_code=error.status_code,
        ) from error
    db.add(
        _event(
            job,
            actor_type="system",
            actor_id=None,
            event_type="job_reserved",
            to_state="pending",
            metadata={"mode": variant.fulfillment_mode},
        )
    )
    return job


async def _move_capacity_to_allocated(
    db: AsyncSession,
    job: FulfillmentJob,
) -> None:
    units = int(job.capacity_units)
    if units == 0:
        return
    if job.capacity_source == "POOL":
        if job.inventory_pool_id is None:
            raise FulfillmentError("capacity_binding_invalid", "Capacity binding is invalid.")
        pool = await _lock_pool(
            db,
            store_id=job.store_id,
            pool_id=job.inventory_pool_id,
        )
        if pool.capacity_reserved < units:
            raise FulfillmentError("capacity_reservation_missing", "Reserved capacity is missing.")
        pool.capacity_reserved -= units
        pool.capacity_allocated += units
    elif job.capacity_source == "VARIANT":
        variant = await _lock_variant(
            db,
            store_id=job.store_id,
            variant_id=job.variant_id,
        )
        if variant.capacity_reserved < units:
            raise FulfillmentError("capacity_reservation_missing", "Reserved capacity is missing.")
        variant.capacity_reserved -= units
        variant.capacity_allocated += units


def _activated_state(mode: str) -> tuple[str, str]:
    if mode in INSTANT_MODES:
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


async def activate_paid_order_fulfillment(
    db: AsyncSession,
    order: Order,
) -> int:
    result = await db.execute(
        select(FulfillmentJob)
        .where(
            FulfillmentJob.order_id == order.id,
            FulfillmentJob.store_id == order.store_id,
        )
        .order_by(FulfillmentJob.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    jobs = list(result.scalars().all())
    expected_order_item_ids = {
        item.id
        for item in getattr(order, "items", [])
        if getattr(item, "variant_id", None) is not None
    }
    actual_order_item_ids = {job.order_item_id for job in jobs}
    if actual_order_item_ids != expected_order_item_ids:
        raise FulfillmentError(
            "fulfillment_job_binding_incomplete",
            "Paid variant order items do not match their fulfillment jobs.",
        )

    activated = 0
    for job in jobs:
        if job.payment_confirmed:
            continue
        if job.state == "cancelled" and job.workflow_step == "reservation_expired":
            previous = job.state
            job.payment_confirmed = True
            job.state = "awaiting_inventory"
            job.workflow_step = "seller_inventory_intervention"
            db.add(
                _event(
                    job,
                    actor_type="system",
                    actor_id=None,
                    event_type="payment_after_reservation_expiry",
                    from_state=previous,
                    to_state=job.state,
                )
            )
            activated += 1
            continue
        if job.fulfillment_mode in INSTANT_MODES:
            item_count = await db.execute(
                select(FulfillmentInventoryItem.id).where(
                    FulfillmentInventoryItem.store_id == job.store_id,
                    FulfillmentInventoryItem.assigned_order_item_id == job.order_item_id,
                    FulfillmentInventoryItem.state == "reserved",
                )
            )
            if len(item_count.scalars().all()) != job.quantity:
                raise FulfillmentError(
                    "unique_inventory_reservation_missing",
                    "Reserved digital inventory is missing.",
                )
        await _move_capacity_to_allocated(db, job)
        previous = job.state
        job.payment_confirmed = True
        if await customer_fields_complete(db, job_id=job.id):
            job.state, job.workflow_step = _activated_state(job.fulfillment_mode)
        else:
            job.state = "awaiting_customer"
            job.workflow_step = "awaiting_customer_information"
        now = utc_now()
        if job.expected_delivery_minutes > 0:
            job.action_due_at = now + timedelta(
                minutes=job.expected_delivery_minutes
            )
        if job.fulfillment_mode == "LIVE_ASSISTED_FULFILLMENT":
            job.expires_at = now + timedelta(
                seconds=settings.FULFILLMENT_ASSISTED_TTL_SECONDS
            )
        db.add(
            _event(
                job,
                actor_type="system",
                actor_id=None,
                event_type="payment_activated",
                from_state=previous,
                to_state=job.state,
            )
        )
        activated += 1
    if jobs:
        order.fulfillment_status = await derive_order_fulfillment_status(db, order)
    return activated


async def derive_order_fulfillment_status(db: AsyncSession, order: Order) -> str:
    result = await db.execute(
        select(FulfillmentJob.state, FulfillmentJob.workflow_step).where(
            FulfillmentJob.order_id == order.id,
            FulfillmentJob.store_id == order.store_id,
        )
    )
    rows = list(result.all())
    if not rows:
        return order.fulfillment_status
    states = {state for state, _ in rows}
    steps = {step for _, step in rows}
    if states <= {"completed"}:
        return "completed"
    if states <= {"delivered", "completed"}:
        return "delivered"
    if "failed" in states or "expired" in states:
        return "failed"
    if "awaiting_customer" in states:
        if "awaiting_customer_information" in steps:
            return "awaiting_customer_information"
        if "awaiting_verification_code" in steps:
            return "awaiting_verification_code"
        if "awaiting_sign_in_code" in steps:
            return "awaiting_sign_in_code"
        return "awaiting_customer_action"
    if "awaiting_seller" in states:
        if "awaiting_invitation" in steps:
            return "awaiting_invitation"
        if "awaiting_account_setup" in steps:
            return "awaiting_account_setup"
        if "awaiting_number_assignment" in steps:
            return "awaiting_number_assignment"
        return "awaiting_fulfillment"
    if "processing" in states:
        return "processing"
    if "prepared" in states:
        return "automatically_fulfilled"
    if states <= {"cancelled"}:
        return "cancelled"
    return "awaiting_fulfillment"


async def _release_job_reservation(
    db: AsyncSession,
    job: FulfillmentJob,
) -> None:
    if job.state in {"delivered", "completed"} or job.first_revealed_at is not None:
        return
    items_result = await db.execute(
        select(FulfillmentInventoryItem)
        .where(
            FulfillmentInventoryItem.store_id == job.store_id,
            FulfillmentInventoryItem.assigned_order_item_id == job.order_item_id,
            FulfillmentInventoryItem.state == "reserved",
        )
        .with_for_update()
    )
    for item in items_result.scalars().all():
        item.state = "available"
        item.assigned_order_item_id = None
        item.reserved_at = None
        item.reserved_until = None

    units = int(job.capacity_units)
    if units == 0:
        return
    allocated = bool(job.payment_confirmed)
    if job.capacity_source == "POOL" and job.inventory_pool_id:
        pool = await _lock_pool(
            db,
            store_id=job.store_id,
            pool_id=job.inventory_pool_id,
            require_active=False,
        )
        counter = "capacity_allocated" if allocated else "capacity_reserved"
        current = int(getattr(pool, counter))
        if current < units:
            raise FulfillmentError(
                "capacity_counter_inconsistent",
                "Reserved fulfillment capacity is inconsistent.",
            )
        setattr(pool, counter, current - units)
    elif job.capacity_source == "VARIANT":
        variant = await _lock_variant(db, store_id=job.store_id, variant_id=job.variant_id)
        counter = "capacity_allocated" if allocated else "capacity_reserved"
        current = int(getattr(variant, counter))
        if current < units:
            raise FulfillmentError(
                "capacity_counter_inconsistent",
                "Reserved fulfillment capacity is inconsistent.",
            )
        setattr(variant, counter, current - units)


async def cancel_order_fulfillment(
    db: AsyncSession,
    order: Order,
    *,
    actor_type: str,
    actor_id: UUID | None,
) -> int:
    result = await db.execute(
        select(FulfillmentJob)
        .where(FulfillmentJob.order_id == order.id, FulfillmentJob.store_id == order.store_id)
        .order_by(FulfillmentJob.id)
        .with_for_update()
    )
    cancelled = 0
    for job in result.scalars().all():
        if job.state in TERMINAL_JOB_STATES or job.first_revealed_at is not None:
            continue
        await _release_job_reservation(db, job)
        previous = job.state
        job.state = "cancelled"
        job.workflow_step = "cancelled"
        job.delivery_token_revoked_at = utc_now()
        db.add(_event(job, actor_type=actor_type, actor_id=actor_id, event_type="job_cancelled", from_state=previous, to_state="cancelled"))
        cancelled += 1
    return cancelled


async def release_expired_unpaid_reservations(
    db: AsyncSession,
    *,
    store_id: UUID,
) -> int:
    cutoff = utc_now() - timedelta(seconds=settings.FULFILLMENT_RESERVATION_TTL_SECONDS)
    result = await db.execute(
        select(FulfillmentJob)
        .where(
            FulfillmentJob.store_id == store_id,
            FulfillmentJob.payment_confirmed.is_(False),
            FulfillmentJob.state == "pending",
            FulfillmentJob.created_at <= cutoff,
        )
        .order_by(FulfillmentJob.id)
        .with_for_update(skip_locked=True)
    )
    released = 0
    for job in result.scalars().all():
        await _release_job_reservation(db, job)
        previous = job.state
        job.state = "cancelled"
        job.workflow_step = "reservation_expired"
        db.add(_event(job, actor_type="system", actor_id=None, event_type="reservation_expired", from_state=previous, to_state="cancelled"))
        released += 1
    return released


async def import_unique_inventory(
    db: AsyncSession,
    *,
    store_id: UUID,
    variant_id: UUID | None,
    inventory_pool_id: UUID | None,
    items: Iterable[Any],
) -> tuple[int, int]:
    if (variant_id is None) == (inventory_pool_id is None):
        raise FulfillmentError("inventory_target_invalid", "Specify one inventory target.")
    if variant_id is not None:
        variant = await _lock_variant(db, store_id=store_id, variant_id=variant_id)
        if variant.inventory_type != "UNIQUE" or variant.inventory_pool_id is not None:
            raise FulfillmentError("inventory_target_invalid", "The variant does not own unique inventory.")
    if inventory_pool_id is not None:
        pool = await _lock_pool(db, store_id=store_id, pool_id=inventory_pool_id)
        if pool.pool_type != "UNIQUE":
            raise FulfillmentError("inventory_target_invalid", "The pool is not a unique inventory pool.")

    imported = 0
    duplicates = 0
    seen: set[str] = set()
    for entry in items:
        payload = dict(entry.payload)
        fingerprint = fingerprint_fulfillment_payload(payload, store_id=store_id)
        if fingerprint in seen:
            duplicates += 1
            continue
        seen.add(fingerprint)
        existing = await db.execute(
            select(FulfillmentInventoryItem.id).where(
                FulfillmentInventoryItem.store_id == store_id,
                FulfillmentInventoryItem.payload_fingerprint == fingerprint,
            )
        )
        if existing.scalar_one_or_none() is not None:
            duplicates += 1
            continue
        inventory_item = FulfillmentInventoryItem(
            store_id=store_id,
            variant_id=variant_id,
            inventory_pool_id=inventory_pool_id,
            payload_kind=entry.payload_kind,
            encrypted_payload="",
            payload_fingerprint=fingerprint,
            expires_at=entry.expires_at,
        )
        db.add(inventory_item)
        await db.flush()
        inventory_item.encrypted_payload = encrypt_fulfillment_payload(
            payload,
            store_id=store_id,
            context=f"inventory:{inventory_item.id}",
        )
        imported += 1
    return imported, duplicates


async def issue_delivery_grant(
    db: AsyncSession,
    *,
    order: Order,
) -> DeliveryGrant:
    if order.payment_status != "paid":
        raise FulfillmentError("order_not_paid", "Delivery is not available.", status_code=404)
    result = await db.execute(
        select(FulfillmentJob)
        .where(
            FulfillmentJob.order_id == order.id,
            FulfillmentJob.store_id == order.store_id,
            FulfillmentJob.payment_confirmed.is_(True),
            FulfillmentJob.state.notin_(["failed", "cancelled", "expired"]),
        )
        .order_by(FulfillmentJob.id)
        .with_for_update()
    )
    jobs = list(result.scalars().all())
    if not jobs:
        raise FulfillmentError("delivery_not_available", "Delivery is not available.", status_code=404)

    now = utc_now()
    prior_tokens = await db.execute(
        select(FulfillmentDeliveryToken)
        .where(
            FulfillmentDeliveryToken.order_id == order.id,
            FulfillmentDeliveryToken.store_id == order.store_id,
            FulfillmentDeliveryToken.revoked_at.is_(None),
        )
        .with_for_update()
    )
    for prior in prior_tokens.scalars().all():
        prior.revoked_at = now

    token = generate_delivery_token()
    token_hash = hash_delivery_token(token)
    expires_at = now + timedelta(
        seconds=settings.FULFILLMENT_DELIVERY_TOKEN_TTL_SECONDS
    )
    db.add(
        FulfillmentDeliveryToken(
            store_id=order.store_id,
            order_id=order.id,
            token_hash=token_hash,
            expires_at=expires_at,
        )
    )
    for job in jobs:
        job.delivery_token_hash = token_hash
        job.delivery_token_expires_at = expires_at
        job.delivery_token_revoked_at = None
        db.add(_event(job, actor_type="customer", actor_id=None, event_type="delivery_token_issued"))
    return DeliveryGrant(token=token, expires_at=expires_at, job_count=len(jobs))


async def require_delivery_token_jobs(
    db: AsyncSession,
    *,
    token: str,
    lock: bool,
) -> list[FulfillmentJob]:
    try:
        token_hash = hash_delivery_token(token)
    except Exception as error:
        raise FulfillmentError("delivery_token_invalid", "Delivery access is invalid.", status_code=404) from error

    token_query = select(FulfillmentDeliveryToken).where(
        FulfillmentDeliveryToken.token_hash == token_hash
    )
    if lock:
        token_query = token_query.with_for_update()
    token_result = await db.execute(token_query)
    grant = token_result.scalar_one_or_none()
    now = utc_now()
    if (
        grant is None
        or grant.revoked_at is not None
        or grant.expires_at <= now
        or not hmac.compare_digest(grant.token_hash, token_hash)
    ):
        raise FulfillmentError("delivery_token_invalid", "Delivery access is invalid.", status_code=404)

    query = (
        select(FulfillmentJob)
        .where(
            FulfillmentJob.order_id == grant.order_id,
            FulfillmentJob.store_id == grant.store_id,
            FulfillmentJob.payment_confirmed.is_(True),
        )
        .order_by(FulfillmentJob.id)
    )
    if lock:
        query = query.with_for_update()
    result = await db.execute(query)
    jobs = list(result.scalars().all())
    if not jobs:
        raise FulfillmentError("delivery_token_invalid", "Delivery access is invalid.", status_code=404)
    grant.last_used_at = now
    grant.use_count += 1
    return jobs


async def reveal_delivery(
    db: AsyncSession,
    *,
    jobs: list[FulfillmentJob],
) -> list[dict[str, object]]:
    response: list[dict[str, object]] = []
    now = utc_now()
    for job in jobs:
        payload: dict[str, object] | None = None
        if job.fulfillment_mode in INSTANT_MODES:
            result = await db.execute(
                select(FulfillmentInventoryItem)
                .where(
                    FulfillmentInventoryItem.store_id == job.store_id,
                    FulfillmentInventoryItem.assigned_order_item_id == job.order_item_id,
                    FulfillmentInventoryItem.state.in_(["reserved", "delivered"]),
                )
                .order_by(FulfillmentInventoryItem.id)
                .with_for_update()
            )
            inventory_items = list(result.scalars().all())
            if len(inventory_items) != job.quantity:
                raise FulfillmentError("delivery_inventory_missing", "Delivery is not available.", status_code=409)
            revealed = []
            for item in inventory_items:
                revealed.append(
                    decrypt_fulfillment_payload(
                        item.encrypted_payload,
                        store_id=item.store_id,
                        context=f"inventory:{item.id}",
                    )
                )
                if item.state == "reserved":
                    item.state = "delivered"
                    item.delivered_at = now
            payload = {"items": revealed}
        elif job.encrypted_delivery_payload:
            if (
                job.delivery_payload_expires_at is not None
                and job.delivery_payload_expires_at <= now
            ):
                job.encrypted_delivery_payload = None
                job.encryption_key_version = None
                job.state = "expired"
                job.workflow_step = "delivery_payload_expired"
                job.failure_reason = "The time-sensitive delivery payload expired."
                payload = None
            else:
                payload = decrypt_fulfillment_payload(
                    job.encrypted_delivery_payload,
                    store_id=job.store_id,
                    context=f"job:{job.id}",
                )

        if payload is not None:
            previous = job.state
            if job.first_revealed_at is None:
                job.first_revealed_at = now
            if job.workflow_step in {
                "awaiting_sign_in_request",
                "awaiting_verification_request",
            }:
                db.add(
                    _event(
                        job,
                        actor_type="customer",
                        actor_id=None,
                        event_type="assisted_identifier_revealed",
                        from_state=previous,
                        to_state=job.state,
                        metadata={"payload_present": True},
                    )
                )
            else:
                job.state = "delivered"
                job.workflow_step = "delivered"
                db.add(_event(job, actor_type="customer", actor_id=None, event_type="delivery_revealed", from_state=previous, to_state="delivered", metadata={"payload_present": True}))
        response.append(
            {
                "job_id": job.id,
                "mode": job.fulfillment_mode,
                "state": job.state,
                "workflow_step": job.workflow_step,
                "customer_instructions": job.customer_instructions,
                "delivery_payload": payload,
                "revealed_at": job.first_revealed_at,
            }
        )

    if jobs:
        order_result = await db.execute(
            select(Order).where(
                Order.id == jobs[0].order_id,
                Order.store_id == jobs[0].store_id,
            ).with_for_update()
        )
        order = order_result.scalar_one()
        order.fulfillment_status = await derive_order_fulfillment_status(db, order)
    return response


async def _revoke_order_delivery_tokens(
    db: AsyncSession,
    *,
    job: FulfillmentJob,
) -> None:
    now = utc_now()
    result = await db.execute(
        select(FulfillmentDeliveryToken)
        .where(
            FulfillmentDeliveryToken.store_id == job.store_id,
            FulfillmentDeliveryToken.order_id == job.order_id,
            FulfillmentDeliveryToken.revoked_at.is_(None),
        )
        .with_for_update()
    )
    for grant in result.scalars().all():
        grant.revoked_at = now
    job.delivery_token_revoked_at = now


async def apply_seller_action(
    db: AsyncSession,
    *,
    job: FulfillmentJob,
    action: str,
    delivery_payload: Mapping[str, object] | None,
    actor_id: UUID,
) -> None:
    if job.state in {"cancelled", "failed", "completed", "expired"}:
        raise FulfillmentError("job_terminal", "The fulfillment job is already final.", status_code=409)
    previous = job.state
    if action == "provide_delivery":
        if not delivery_payload:
            raise FulfillmentError("delivery_payload_required", "A delivery payload is required.", status_code=422)
        job.encrypted_delivery_payload = encrypt_fulfillment_payload(
            delivery_payload,
            store_id=job.store_id,
            context=f"job:{job.id}",
        )
        job.encryption_key_version = 1
        job.state = "prepared"
        job.workflow_step = "delivery_ready"
    elif action in {"provide_account_identifier", "provide_phone_number"}:
        if not delivery_payload:
            raise FulfillmentError(
                "delivery_payload_required",
                "A secure account or phone-number payload is required.",
                status_code=422,
            )
        job.encrypted_delivery_payload = encrypt_fulfillment_payload(
            delivery_payload,
            store_id=job.store_id,
            context=f"job:{job.id}",
        )
        job.encryption_key_version = 1
        if action == "provide_phone_number":
            job.delivery_payload_expires_at = job.expires_at
        job.state = "awaiting_customer"
        job.workflow_step = (
            "awaiting_sign_in_request"
            if action == "provide_account_identifier"
            else "awaiting_verification_request"
        )
    elif action == "provide_temporary_code":
        if not delivery_payload:
            raise FulfillmentError("delivery_payload_required", "A secure code payload is required.", status_code=422)
        job.encrypted_delivery_payload = encrypt_fulfillment_payload(
            delivery_payload,
            store_id=job.store_id,
            context=f"job:{job.id}",
        )
        job.encryption_key_version = 1
        job.delivery_payload_expires_at = utc_now() + timedelta(
            seconds=settings.FULFILLMENT_ASSISTED_TTL_SECONDS
        )
        job.state = "prepared"
        job.workflow_step = "delivery_ready"
    elif action in {"mark_invitation_sent", "record_account_setup"}:
        job.state = "prepared"
        job.workflow_step = "delivery_ready"
    elif action == "request_customer_information":
        job.state = "awaiting_customer"
        job.workflow_step = "awaiting_customer_information"
    elif action == "advance":
        job.state = "processing"
        job.workflow_step = "seller_processing"
    elif action == "complete":
        job.state = "completed"
        job.workflow_step = "completed"
        job.completed_at = utc_now()
        if job.fulfillment_mode == "LIVE_ASSISTED_FULFILLMENT":
            job.encrypted_delivery_payload = None
            job.encryption_key_version = None
            job.delivery_payload_expires_at = None
    elif action == "fail":
        reason = str((delivery_payload or {}).get("reason") or "").strip()
        if not reason:
            raise FulfillmentError(
                "failure_reason_required",
                "A failure reason is required.",
                status_code=422,
            )
        job.state = "failed"
        job.workflow_step = "failed"
        job.failure_reason = reason[:1000]
    elif action == "cancel":
        reason = str((delivery_payload or {}).get("reason") or "").strip()
        if not reason:
            raise FulfillmentError(
                "cancellation_reason_required",
                "A cancellation reason is required.",
                status_code=422,
            )
        await _release_job_reservation(db, job)
        job.state = "cancelled"
        job.workflow_step = "cancelled"
        job.failure_reason = reason[:1000]
    elif action == "revoke_delivery":
        await _revoke_order_delivery_tokens(db, job=job)
    else:
        raise FulfillmentError("seller_action_invalid", "The fulfillment action is invalid.", status_code=422)
    db.add(_event(job, actor_type="seller", actor_id=actor_id, event_type=f"seller_{action}", from_state=previous, to_state=job.state))


async def apply_customer_action(
    db: AsyncSession,
    *,
    job: FulfillmentJob,
    action: str,
    response_value: str | None = None,
) -> None:
    previous = job.state
    if action == "request_sign_in_code":
        if job.workflow_step != "awaiting_sign_in_request":
            raise FulfillmentError("customer_action_invalid", "That action is not currently available.", status_code=409)
        job.state = "awaiting_seller"
        job.workflow_step = "awaiting_sign_in_code"
    elif action == "request_verification_code":
        if job.workflow_step != "awaiting_verification_request":
            raise FulfillmentError("customer_action_invalid", "That action is not currently available.", status_code=409)
        job.state = "awaiting_seller"
        job.workflow_step = "awaiting_verification_code"
    elif action == "submit_verification_code":
        if job.workflow_step != "awaiting_verification_request":
            raise FulfillmentError("customer_action_invalid", "That action is not currently available.", status_code=409)
        normalized = str(response_value or "").strip()
        if not normalized:
            raise FulfillmentError(
                "verification_code_required",
                "Enter the verification code you received.",
                status_code=422,
            )
        field_result = await db.execute(
            select(FulfillmentCustomerField)
            .where(
                FulfillmentCustomerField.job_id == job.id,
                FulfillmentCustomerField.store_id == job.store_id,
                FulfillmentCustomerField.field_key == "assisted_customer_code",
            )
            .with_for_update()
        )
        field = field_result.scalar_one_or_none()
        if field is None:
            field = FulfillmentCustomerField(
                store_id=job.store_id,
                job_id=job.id,
                order_id=job.order_id,
                order_item_id=job.order_item_id,
                field_key="assisted_customer_code",
                label="Customer verification code",
                field_type="text",
                is_required=True,
                is_sensitive=True,
                customer_visible=True,
                seller_visible=True,
                validation_rules={"min_length": 2, "max_length": 500},
            )
            db.add(field)
            await db.flush()
        field.encrypted_value = encrypt_fulfillment_payload(
            {"value": normalized},
            store_id=job.store_id,
            context=f"customer-field:{field.id}",
        )
        field.encryption_key_version = 1
        field.has_value = True
        field.submitted_by_type = "customer"
        field.submitted_at = utc_now()
        job.state = "awaiting_seller"
        job.workflow_step = "customer_code_submitted"
    elif action == "acknowledge":
        if job.state not in {"delivered", "prepared"}:
            raise FulfillmentError("customer_action_invalid", "That action is not currently available.", status_code=409)
        job.state = "completed"
        job.workflow_step = "completed"
        job.completed_at = utc_now()
        if job.fulfillment_mode == "LIVE_ASSISTED_FULFILLMENT":
            job.encrypted_delivery_payload = None
            job.encryption_key_version = None
            job.delivery_payload_expires_at = None
    else:
        raise FulfillmentError("customer_action_invalid", "The fulfillment action is invalid.", status_code=422)
    db.add(_event(job, actor_type="customer", actor_id=None, event_type=f"customer_{action}", from_state=previous, to_state=job.state))
