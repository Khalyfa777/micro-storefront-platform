from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import require_store_owner
from app.db.session import get_db
from app.models import FulfillmentJob, NotificationOutbox, Order, OrderItem, Store
from app.schemas.fulfillment_operations import (
    CustomerFieldRevealResponse,
    CustomerInformationRequest,
    CustomerInformationSubmission,
    FulfillmentAlertResponse,
    FulfillmentQueueItem,
    InternalAuditNoteRequest,
    InventoryAssignmentRequest,
    NotificationDispatchRequest,
    NotificationResponse,
    PublicFulfillmentStatusResponse,
)
from app.services.fulfillment import (
    FulfillmentError,
    derive_order_fulfillment_status,
    require_delivery_token_jobs,
)
from app.services.fulfillment_crypto import FulfillmentCryptoError
from app.services.fulfillment_operations import (
    FulfillmentOperationsError,
    add_internal_audit_note,
    assign_inventory_item,
    build_fulfillment_alerts,
    expire_assisted_jobs,
    list_customer_fields,
    refresh_job_after_customer_information,
    request_customer_information,
    reveal_customer_field,
    submit_customer_information,
    utc_now,
)
from app.services.notification_outbox import (
    NotificationOutboxError,
    dispatch_due_notifications,
    retry_notification,
)
from app.services.order_tracking import (
    PUBLIC_NO_STORE_HEADERS,
    apply_public_no_store_headers,
)
from app.services.order_tracking_rate_limit import enforce_order_tracking_rate_limit


router = APIRouter(tags=["fulfillment-operations"])


def _raise_operations_error(error: Exception) -> None:
    if isinstance(error, (FulfillmentOperationsError, NotificationOutboxError, FulfillmentError)):
        raise HTTPException(
            status_code=error.status_code,
            detail=error.message,
            headers=PUBLIC_NO_STORE_HEADERS if error.status_code == 404 else None,
        ) from error
    raise HTTPException(
        status_code=503,
        detail="Secure fulfillment operations are unavailable.",
    ) from error


def _action_required(job: FulfillmentJob) -> str:
    step = job.workflow_step
    if step == "awaiting_customer_information":
        return "customer_information"
    if step in {"awaiting_sign_in_request", "awaiting_verification_request"}:
        return "customer_action"
    if step in {"awaiting_sign_in_code", "awaiting_verification_code"}:
        return "seller_code"
    if job.state == "awaiting_inventory":
        return "inventory"
    if job.state in {"awaiting_seller", "processing"}:
        return "seller_action"
    if job.state in {"failed", "expired"}:
        return "needs_attention"
    return "none"


def _queue_item(job: FulfillmentJob, order: Order, item: OrderItem) -> dict[str, object]:
    return {
        "job_id": job.id,
        "order_id": order.id,
        "order_number": order.order_number,
        "order_status": order.status,
        "payment_status": order.payment_status,
        "fulfillment_status": order.fulfillment_status,
        "product_name": item.product_name,
        "customer_name": order.customer_name,
        "customer_phone": order.customer_phone,
        "customer_email": order.customer_email,
        "fulfillment_mode": job.fulfillment_mode,
        "state": job.state,
        "workflow_step": job.workflow_step,
        "urgency": job.notification_priority,
        "action_required": _action_required(job),
        "action_due_at": job.action_due_at,
        "expires_at": job.expires_at,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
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
    "/stores/{store_id}/fulfillment/queue",
    response_model=list[FulfillmentQueueItem],
)
async def seller_fulfillment_queue(
    fulfillment_mode: str | None = None,
    order_status: str | None = None,
    fulfillment_status: str | None = None,
    payment_status: str | None = None,
    product_id: UUID | None = None,
    product: str | None = Query(default=None, max_length=160),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    customer: str | None = Query(default=None, max_length=120),
    urgency: str | None = None,
    action_required: str | None = None,
    limit: int = Query(default=100, ge=1, le=250),
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    query = (
        select(FulfillmentJob, Order, OrderItem)
        .join(
            Order,
            (Order.id == FulfillmentJob.order_id)
            & (Order.store_id == FulfillmentJob.store_id),
        )
        .join(
            OrderItem,
            (OrderItem.id == FulfillmentJob.order_item_id)
            & (OrderItem.store_id == FulfillmentJob.store_id),
        )
        .where(FulfillmentJob.store_id == store.id)
        .order_by(FulfillmentJob.created_at.desc(), FulfillmentJob.id.desc())
        .limit(limit)
    )
    if fulfillment_mode:
        query = query.where(FulfillmentJob.fulfillment_mode == fulfillment_mode)
    if order_status:
        query = query.where(Order.status == order_status)
    if fulfillment_status:
        query = query.where(Order.fulfillment_status == fulfillment_status)
    if payment_status:
        query = query.where(Order.payment_status == payment_status)
    if product_id:
        query = query.where(OrderItem.product_id == product_id)
    if product:
        query = query.where(OrderItem.product_name.ilike(f"%{product.strip()}%"))
    if date_from:
        query = query.where(FulfillmentJob.created_at >= date_from)
    if date_to:
        query = query.where(FulfillmentJob.created_at <= date_to)
    if urgency:
        query = query.where(FulfillmentJob.notification_priority == urgency)
    if customer:
        needle = f"%{customer.strip()}%"
        query = query.where(
            or_(
                Order.customer_name.ilike(needle),
                Order.customer_phone.ilike(needle),
                Order.customer_email.ilike(needle),
                Order.order_number.ilike(needle),
            )
        )
    rows = (await db.execute(query)).all()
    response = [_queue_item(job, order, item) for job, order, item in rows]
    if action_required:
        response = [
            item for item in response if item["action_required"] == action_required
        ]
    return response


@router.get("/stores/{store_id}/fulfillment/jobs/{job_id}/operations")
async def seller_fulfillment_detail(
    job_id: UUID,
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    job = await _owned_job(db, store_id=store.id, job_id=job_id, lock=False)
    order_result = await db.execute(
        select(Order, OrderItem)
        .join(
            OrderItem,
            (OrderItem.order_id == Order.id) & (OrderItem.store_id == Order.store_id),
        )
        .where(
            Order.id == job.order_id,
            Order.store_id == store.id,
            OrderItem.id == job.order_item_id,
        )
    )
    order, item = order_result.one()
    fields = await list_customer_fields(
        db,
        job_id=job.id,
        viewer="seller",
        include_non_sensitive_values=True,
    )
    return {
        "queue_item": _queue_item(job, order, item),
        "customer_fields": fields,
        "customer_instructions": job.customer_instructions,
        "seller_instructions": job.seller_instructions,
        "failure_reason": job.failure_reason,
        "internal_note_count": job.internal_note_count,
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


@router.post("/stores/{store_id}/fulfillment/jobs/{job_id}/inventory/assign")
async def seller_assign_inventory(
    job_id: UUID,
    payload: InventoryAssignmentRequest,
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    job = await _owned_job(db, store_id=store.id, job_id=job_id, lock=True)
    try:
        await assign_inventory_item(
            db,
            job=job,
            inventory_item_id=payload.inventory_item_id,
            actor_id=store.owner_id,
        )
        await db.commit()
    except (FulfillmentOperationsError, FulfillmentCryptoError) as error:
        await db.rollback()
        _raise_operations_error(error)
    return {"status": "success", "job_id": str(job.id)}


@router.post(
    "/stores/{store_id}/fulfillment/jobs/{job_id}/customer-fields/{field_key}/reveal",
    response_model=CustomerFieldRevealResponse,
)
async def seller_reveal_customer_field(
    job_id: UUID,
    field_key: str,
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    job = await _owned_job(db, store_id=store.id, job_id=job_id, lock=True)
    try:
        value = await reveal_customer_field(
            db,
            job=job,
            field_key=field_key.strip().lower(),
            actor_id=store.owner_id,
        )
        revealed_at = utc_now()
        await db.commit()
    except (FulfillmentOperationsError, FulfillmentCryptoError) as error:
        await db.rollback()
        _raise_operations_error(error)
    return {"field_key": field_key.strip().lower(), "value": value, "revealed_at": revealed_at}


@router.post("/stores/{store_id}/fulfillment/jobs/{job_id}/customer-information/request")
async def seller_request_customer_information(
    job_id: UUID,
    payload: CustomerInformationRequest,
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    job = await _owned_job(db, store_id=store.id, job_id=job_id, lock=True)
    try:
        requested_count = await request_customer_information(
            db,
            job=job,
            field_keys=payload.field_keys,
            message=payload.message,
            actor_id=store.owner_id,
        )
        await db.commit()
    except FulfillmentOperationsError as error:
        await db.rollback()
        _raise_operations_error(error)
    return {
        "status": "success",
        "job_id": str(job.id),
        "requested_count": requested_count,
    }


@router.post("/stores/{store_id}/fulfillment/jobs/{job_id}/audit-notes")
async def seller_add_internal_note(
    job_id: UUID,
    payload: InternalAuditNoteRequest,
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    job = await _owned_job(db, store_id=store.id, job_id=job_id, lock=True)
    try:
        await add_internal_audit_note(
            db,
            job=job,
            note=payload.note,
            actor_id=store.owner_id,
        )
        await db.commit()
    except FulfillmentOperationsError as error:
        await db.rollback()
        _raise_operations_error(error)
    return {"status": "success", "note_count": job.internal_note_count}


@router.get(
    "/stores/{store_id}/fulfillment/alerts",
    response_model=list[FulfillmentAlertResponse],
)
async def seller_fulfillment_alerts(
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    return await build_fulfillment_alerts(db, store_id=store.id)


@router.post("/stores/{store_id}/fulfillment/assisted/expire")
async def seller_expire_assisted_jobs(
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    expired_count = await expire_assisted_jobs(db, store_id=store.id)
    await db.commit()
    return {"expired_count": expired_count}


@router.get(
    "/stores/{store_id}/notifications",
    response_model=list[NotificationResponse],
)
async def seller_notifications(
    status: str | None = None,
    limit: int = Query(default=100, ge=1, le=250),
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    query = (
        select(NotificationOutbox)
        .where(NotificationOutbox.store_id == store.id)
        .order_by(NotificationOutbox.created_at.desc())
        .limit(limit)
    )
    if status:
        query = query.where(NotificationOutbox.status == status)
    return list((await db.execute(query)).scalars().all())


@router.post(
    "/stores/{store_id}/notifications/{notification_id}/retry",
    response_model=NotificationResponse,
)
async def seller_retry_notification(
    notification_id: UUID,
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    try:
        notification = await retry_notification(
            db,
            store_id=store.id,
            notification_id=notification_id,
        )
        await db.commit()
        await db.refresh(notification)
    except NotificationOutboxError as error:
        await db.rollback()
        _raise_operations_error(error)
    return notification


@router.post("/stores/{store_id}/notifications/dispatch-due")
async def seller_dispatch_due_notifications(
    payload: NotificationDispatchRequest,
    store: Store = Depends(require_store_owner),
    db: AsyncSession = Depends(get_db),
):
    result = await dispatch_due_notifications(
        db,
        store_id=store.id,
        limit=payload.limit,
    )
    await db.commit()
    return result


@router.get(
    "/public/fulfillment/delivery/status",
    response_model=PublicFulfillmentStatusResponse,
)
async def public_fulfillment_status(
    request: Request,
    response: Response,
    delivery_token: str = Header(alias="X-Delivery-Token", min_length=32, max_length=200),
    db: AsyncSession = Depends(get_db),
):
    apply_public_no_store_headers(response)
    await enforce_order_tracking_rate_limit(request)
    try:
        jobs = await require_delivery_token_jobs(db, token=delivery_token, lock=False)
        order = (
            await db.execute(
                select(Order).where(
                    Order.id == jobs[0].order_id,
                    Order.store_id == jobs[0].store_id,
                )
            )
        ).scalar_one()
        items = []
        now = datetime.now(timezone.utc)
        for job in jobs:
            fields = await list_customer_fields(
                db,
                job_id=job.id,
                viewer="customer",
                include_non_sensitive_values=False,
            )
            actions: list[str] = []
            if any(field["is_required"] and not field["has_value"] for field in fields):
                actions.append("submit_customer_information")
            if job.workflow_step == "awaiting_sign_in_request":
                actions.append("request_sign_in_code")
            if job.workflow_step == "awaiting_verification_request":
                actions.append("submit_verification_code")
            if (
                job.state in {"prepared", "delivered"}
                or job.workflow_step in {
                    "awaiting_sign_in_request",
                    "awaiting_verification_request",
                }
            ):
                actions.append("reveal_delivery")
            if job.state in {"prepared", "delivered"}:
                actions.append("acknowledge")
            items.append(
                {
                    "job_id": job.id,
                    "mode": job.fulfillment_mode,
                    "state": job.state,
                    "workflow_step": job.workflow_step,
                    "customer_instructions": job.customer_instructions,
                    "delivery_available": bool(
                        job.payment_confirmed
                        and (
                            job.state in {"prepared", "delivered"}
                            or job.workflow_step in {
                                "awaiting_sign_in_request",
                                "awaiting_verification_request",
                            }
                        )
                        and (
                            job.delivery_payload_expires_at is None
                            or job.delivery_payload_expires_at > now
                        )
                    ),
                    "expires_at": job.expires_at,
                    "customer_fields": fields,
                    "actions": actions,
                }
            )
        await db.commit()
    except (FulfillmentError, FulfillmentOperationsError, FulfillmentCryptoError) as error:
        await db.rollback()
        _raise_operations_error(error)
    return {
        "order_number": order.order_number,
        "payment_status": order.payment_status,
        "fulfillment_status": order.fulfillment_status,
        "items": items,
    }


@router.post("/public/fulfillment/delivery/customer-information")
async def public_submit_customer_information(
    payload: CustomerInformationSubmission,
    request: Request,
    response: Response,
    delivery_token: str = Header(alias="X-Delivery-Token", min_length=32, max_length=200),
    db: AsyncSession = Depends(get_db),
):
    apply_public_no_store_headers(response)
    await enforce_order_tracking_rate_limit(request)
    try:
        jobs = await require_delivery_token_jobs(db, token=delivery_token, lock=True)
        job = next((candidate for candidate in jobs if candidate.id == payload.job_id), None)
        if job is None:
            raise FulfillmentOperationsError(
                "delivery_job_invalid",
                "Delivery access is invalid.",
                status_code=404,
            )
        updated_count = await submit_customer_information(
            db,
            jobs=[job],
            values=payload.values,
            actor_type="customer",
            actor_id=None,
        )
        order = (
            await db.execute(
                select(Order)
                .where(
                    Order.id == jobs[0].order_id,
                    Order.store_id == jobs[0].store_id,
                )
                .with_for_update()
            )
        ).scalar_one()
        order.fulfillment_status = await derive_order_fulfillment_status(db, order)
        await db.commit()
    except (FulfillmentError, FulfillmentOperationsError, FulfillmentCryptoError) as error:
        await db.rollback()
        _raise_operations_error(error)
    return {"status": "success", "updated_count": updated_count}
