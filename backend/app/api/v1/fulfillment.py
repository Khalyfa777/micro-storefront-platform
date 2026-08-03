import hmac
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import require_store_owner
from app.db.session import get_db
from app.models import FulfillmentJob, InventoryPool, Order, Store
from app.schemas.fulfillment import (
    CustomerFulfillmentAction,
    DeliveryClaimRequest,
    DeliveryClaimResponse,
    DeliveryResponse,
    FulfillmentJobResponse,
    InventoryImportRequest,
    InventoryImportResponse,
    InventoryPoolCreate,
    InventoryPoolResponse,
    InventoryPoolUpdate,
    SellerFulfillmentAction,
)
from app.services.fulfillment import (
    FulfillmentError,
    apply_customer_action,
    apply_seller_action,
    derive_order_fulfillment_status,
    import_unique_inventory,
    issue_delivery_grant,
    release_expired_unpaid_reservations,
    require_delivery_token_jobs,
    reveal_delivery,
)
from app.services.fulfillment_crypto import FulfillmentCryptoError
from app.services.order_tracking import (
    PUBLIC_NO_STORE_HEADERS,
    apply_public_no_store_headers,
    normalize_customer_phone,
)
from app.services.order_tracking_rate_limit import enforce_order_tracking_rate_limit


router = APIRouter(tags=["fulfillment"])


def _raise_service_error(error: Exception) -> None:
    if isinstance(error, FulfillmentError):
        raise HTTPException(
            status_code=error.status_code,
            detail=error.message,
            headers=(PUBLIC_NO_STORE_HEADERS if error.status_code == 404 else None),
        ) from error
    raise HTTPException(
        status_code=503,
        detail="Secure fulfillment is unavailable.",
    ) from error


def _job_response(job: FulfillmentJob) -> dict[str, object]:
    now = datetime.now(timezone.utc)
    token_available = bool(
        job.delivery_token_hash
        and job.delivery_token_expires_at
        and job.delivery_token_expires_at > now
        and job.delivery_token_revoked_at is None
    )
    return {
        "id": job.id,
        "store_id": job.store_id,
        "order_id": job.order_id,
        "order_item_id": job.order_item_id,
        "variant_id": job.variant_id,
        "inventory_pool_id": job.inventory_pool_id,
        "fulfillment_mode": job.fulfillment_mode,
        "state": job.state,
        "workflow_step": job.workflow_step,
        "payment_confirmed": job.payment_confirmed,
        "quantity": job.quantity,
        "required_customer_data": job.required_customer_data,
        "variant_snapshot": job.variant_snapshot,
        "customer_instructions": job.customer_instructions,
        "seller_instructions": job.seller_instructions,
        "expected_delivery_minutes": job.expected_delivery_minutes,
        "notification_priority": job.notification_priority,
        "capacity_source": job.capacity_source,
        "capacity_units": job.capacity_units,
        "delivery_available": token_available,
        "delivery_token_expires_at": job.delivery_token_expires_at,
        "first_revealed_at": job.first_revealed_at,
        "completed_at": job.completed_at,
        "action_due_at": job.action_due_at,
        "expires_at": job.expires_at,
        "delivery_payload_expires_at": job.delivery_payload_expires_at,
        "failure_reason": job.failure_reason,
        "internal_note_count": job.internal_note_count,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
        "events": [
            {
                "id": event.id,
                "actor_type": event.actor_type,
                "actor_id": event.actor_id,
                "event_type": event.event_type,
                "from_state": event.from_state,
                "to_state": event.to_state,
                "metadata": event.event_metadata,
                "created_at": event.created_at,
            }
            for event in job.events
        ],
    }


async def _owned_job(
    db: AsyncSession,
    *,
    store_id: UUID,
    job_id: UUID,
    lock: bool,
) -> FulfillmentJob:
    query = (
        select(FulfillmentJob)
        .options(selectinload(FulfillmentJob.events))
        .where(FulfillmentJob.id == job_id, FulfillmentJob.store_id == store_id)
    )
    if lock:
        query = query.with_for_update()
    result = await db.execute(query)
    job = result.scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Fulfillment job not found")
    return job


@router.get(
    "/stores/{store_id}/fulfillment/pools",
    response_model=list[InventoryPoolResponse],
)
async def list_inventory_pools(
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(InventoryPool)
        .where(InventoryPool.store_id == store.id)
        .order_by(InventoryPool.created_at.desc())
    )
    return result.scalars().all()


@router.post(
    "/stores/{store_id}/fulfillment/pools",
    response_model=InventoryPoolResponse,
)
async def create_inventory_pool(
    payload: InventoryPoolCreate,
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    pool = InventoryPool(store_id=store.id, **payload.model_dump())
    db.add(pool)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    await db.refresh(pool)
    return pool


@router.patch(
    "/stores/{store_id}/fulfillment/pools/{pool_id}",
    response_model=InventoryPoolResponse,
)
async def update_inventory_pool(
    pool_id: UUID,
    payload: InventoryPoolUpdate,
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(InventoryPool)
        .where(InventoryPool.id == pool_id, InventoryPool.store_id == store.id)
        .with_for_update()
    )
    pool = result.scalar_one_or_none()
    if pool is None:
        raise HTTPException(status_code=404, detail="Inventory pool not found")
    updates = payload.model_dump(exclude_unset=True)
    if "capacity_total" in updates:
        total = updates["capacity_total"]
        if pool.pool_type != "SHARED_CAPACITY" or total is None:
            raise HTTPException(status_code=422, detail="Pool capacity is invalid.")
        if total < pool.capacity_reserved + pool.capacity_allocated:
            raise HTTPException(status_code=409, detail="Capacity is already reserved or allocated.")
    for key, value in updates.items():
        setattr(pool, key, value)
    await db.commit()
    await db.refresh(pool)
    return pool


@router.post(
    "/stores/{store_id}/fulfillment/inventory/import",
    response_model=InventoryImportResponse,
)
async def import_inventory(
    payload: InventoryImportRequest,
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    try:
        imported, duplicates = await import_unique_inventory(
            db,
            store_id=store.id,
            variant_id=payload.variant_id,
            inventory_pool_id=payload.inventory_pool_id,
            items=payload.items,
        )
        await db.commit()
    except (FulfillmentError, FulfillmentCryptoError) as error:
        await db.rollback()
        _raise_service_error(error)
    return {"imported_count": imported, "duplicate_count": duplicates}


@router.get(
    "/stores/{store_id}/fulfillment/jobs",
    response_model=list[FulfillmentJobResponse],
)
async def list_fulfillment_jobs(
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(FulfillmentJob)
        .options(selectinload(FulfillmentJob.events))
        .where(FulfillmentJob.store_id == store.id)
        .order_by(FulfillmentJob.created_at.desc())
    )
    return [_job_response(job) for job in result.scalars().unique().all()]


@router.get(
    "/stores/{store_id}/fulfillment/jobs/{job_id}",
    response_model=FulfillmentJobResponse,
)
async def get_fulfillment_job(
    job_id: UUID,
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    return _job_response(
        await _owned_job(db, store_id=store.id, job_id=job_id, lock=False)
    )


@router.post(
    "/stores/{store_id}/fulfillment/jobs/{job_id}/actions",
    response_model=FulfillmentJobResponse,
)
async def seller_fulfillment_action(
    job_id: UUID,
    payload: SellerFulfillmentAction,
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    job = await _owned_job(db, store_id=store.id, job_id=job_id, lock=True)
    try:
        await apply_seller_action(
            db,
            job=job,
            action=payload.action,
            delivery_payload=payload.delivery_payload,
            actor_id=store.owner_id,
        )
        order_result = await db.execute(
            select(Order)
            .where(Order.id == job.order_id, Order.store_id == store.id)
            .with_for_update()
        )
        order = order_result.scalar_one()
        order.fulfillment_status = await derive_order_fulfillment_status(db, order)
        await db.commit()
    except (FulfillmentError, FulfillmentCryptoError) as error:
        await db.rollback()
        _raise_service_error(error)
    job = await _owned_job(db, store_id=store.id, job_id=job_id, lock=False)
    return _job_response(job)


@router.post("/stores/{store_id}/fulfillment/reservations/release-expired")
async def release_expired_reservations(
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    try:
        released = await release_expired_unpaid_reservations(
            db,
            store_id=store.id,
        )
        await db.commit()
    except FulfillmentError as error:
        await db.rollback()
        _raise_service_error(error)
    return {"released_count": released}


@router.post(
    "/public/fulfillment/delivery/claim",
    response_model=DeliveryClaimResponse,
)
async def claim_delivery(
    payload: DeliveryClaimRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    apply_public_no_store_headers(response)
    await enforce_order_tracking_rate_limit(request)
    result = await db.execute(
        select(Order)
        .where(Order.order_number == payload.order_number.strip().upper())
        .with_for_update()
    )
    order = result.scalar_one_or_none()
    try:
        supplied_phone = normalize_customer_phone(payload.customer_phone)
        stored_phone = normalize_customer_phone(order.customer_phone) if order else ""
    except ValueError:
        stored_phone = ""
        supplied_phone = "invalid"
    if order is None or not hmac.compare_digest(stored_phone, supplied_phone):
        raise HTTPException(
            status_code=404,
            detail="Delivery is not available.",
            headers=PUBLIC_NO_STORE_HEADERS,
        )
    try:
        grant = await issue_delivery_grant(db, order=order)
        await db.commit()
    except FulfillmentError as error:
        await db.rollback()
        _raise_service_error(error)
    return {
        "delivery_token": grant.token,
        "expires_at": grant.expires_at,
        "job_count": grant.job_count,
    }


@router.post(
    "/public/fulfillment/delivery/reveal",
    response_model=DeliveryResponse,
)
async def reveal_customer_delivery(
    request: Request,
    response: Response,
    delivery_token: str = Header(alias="X-Delivery-Token", min_length=32, max_length=200),
    db: AsyncSession = Depends(get_db),
):
    apply_public_no_store_headers(response)
    await enforce_order_tracking_rate_limit(request)
    try:
        jobs = await require_delivery_token_jobs(db, token=delivery_token, lock=True)
        items = await reveal_delivery(db, jobs=jobs)
        order_result = await db.execute(select(Order).where(Order.id == jobs[0].order_id))
        order = order_result.scalar_one()
        await db.commit()
    except (FulfillmentError, FulfillmentCryptoError) as error:
        await db.rollback()
        _raise_service_error(error)
    return {"order_number": order.order_number, "items": items}


@router.post("/public/fulfillment/jobs/{job_id}/actions")
async def customer_fulfillment_action(
    job_id: UUID,
    payload: CustomerFulfillmentAction,
    request: Request,
    response: Response,
    delivery_token: str = Header(alias="X-Delivery-Token", min_length=32, max_length=200),
    db: AsyncSession = Depends(get_db),
):
    apply_public_no_store_headers(response)
    await enforce_order_tracking_rate_limit(request)
    try:
        jobs = await require_delivery_token_jobs(db, token=delivery_token, lock=True)
        job = next((candidate for candidate in jobs if candidate.id == job_id), None)
        if job is None:
            raise FulfillmentError("delivery_job_invalid", "Delivery access is invalid.", status_code=404)
        await apply_customer_action(
            db,
            job=job,
            action=payload.action,
            response_value=payload.response_value,
        )
        order_result = await db.execute(
            select(Order).where(Order.id == job.order_id, Order.store_id == job.store_id).with_for_update()
        )
        order = order_result.scalar_one()
        order.fulfillment_status = await derive_order_fulfillment_status(db, order)
        await db.commit()
    except (FulfillmentError, FulfillmentCryptoError) as error:
        await db.rollback()
        _raise_service_error(error)
    return {"status": "success", "job_id": str(job.id), "state": job.state, "workflow_step": job.workflow_step}
