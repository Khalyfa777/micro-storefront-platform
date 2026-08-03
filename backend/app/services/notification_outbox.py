from __future__ import annotations

import asyncio
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Callable
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import NotificationOutbox, Order, Store, Transaction, User


class NotificationOutboxError(Exception):
    def __init__(self, code: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _safe_email(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return validate_email(value, check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        return None


def _notification_payload(order: Order, store: Store) -> dict[str, object]:
    return {
        "event": "payment_confirmed",
        "store_id": str(store.id),
        "store_name": store.name,
        "order_id": str(order.id),
        "order_number": order.order_number,
        "amount": format(order.total, ".2f"),
        "currency": order.currency,
        "payment_status": order.payment_status,
        "fulfillment_status": order.fulfillment_status,
        "customer_name": order.customer_name,
        "dashboard_path": "/#fulfillment",
    }


async def enqueue_confirmed_payment_notifications(
    db: AsyncSession,
    *,
    order: Order,
    store: Store,
    transaction: Transaction,
) -> int:
    """Insert durable, duplicate-safe notification rows without provider I/O."""
    if order.payment_status != "paid" or transaction.status != "success":
        raise NotificationOutboxError(
            "payment_not_confirmed",
            "Seller notification cannot be created before confirmed payment.",
            status_code=409,
        )

    owner_result = await db.execute(select(User).where(User.id == store.owner_id))
    owner = owner_result.scalar_one_or_none()
    payload = _notification_payload(order, store)
    event_key = f"payment_confirmed:{transaction.id}"
    now = utc_now()
    rows = [
        {
            "store_id": store.id,
            "order_id": order.id,
            "transaction_id": transaction.id,
            "payment_reference": transaction.provider_reference,
            "event_key": event_key,
            "channel": "dashboard",
            "recipient": str(store.owner_id),
            "template_key": "seller_payment_confirmed",
            "payload": payload,
            "status": "delivered",
            "attempt_count": 1,
            "max_attempts": settings.NOTIFICATION_MAX_ATTEMPTS,
            "next_attempt_at": now,
            "last_attempt_at": now,
            "delivered_at": now,
        }
    ]
    owner_email = _safe_email(owner.email if owner else None)
    if owner_email:
        rows.append(
            {
                "store_id": store.id,
                "order_id": order.id,
                "transaction_id": transaction.id,
                "payment_reference": transaction.provider_reference,
                "event_key": event_key,
                "channel": "email",
                "recipient": owner_email,
                "template_key": "seller_payment_confirmed",
                "payload": payload,
                "status": "pending",
                "attempt_count": 0,
                "max_attempts": settings.NOTIFICATION_MAX_ATTEMPTS,
                "next_attempt_at": now,
            }
        )

    created = 0
    for row in rows:
        statement = (
            insert(NotificationOutbox)
            .values(**row)
            .on_conflict_do_nothing(
                constraint="uq_notification_outbox_event_channel_recipient"
            )
            .returning(NotificationOutbox.id)
        )
        result = await db.execute(statement)
        if result.scalar_one_or_none() is not None:
            created += 1
    return created


def _render_email(notification: NotificationOutbox) -> EmailMessage:
    payload = dict(notification.payload or {})
    order_number = str(payload.get("order_number") or "")
    store_name = str(payload.get("store_name") or "your store")
    amount = str(payload.get("amount") or "")
    currency = str(payload.get("currency") or "")
    customer_name = str(payload.get("customer_name") or "Customer")

    message = EmailMessage()
    message["From"] = settings.NOTIFICATION_FROM_EMAIL
    message["To"] = notification.recipient
    message["Subject"] = f"Payment confirmed for order {order_number}"
    message.set_content(
        "\n".join(
            [
                f"A payment has been confirmed for {store_name}.",
                f"Order: {order_number}",
                f"Customer: {customer_name}",
                f"Amount: {currency} {amount}",
                "Open the StorePlug fulfilment workspace to continue delivery.",
            ]
        )
    )
    return message


def _send_email_sync(message: EmailMessage) -> None:
    if not settings.NOTIFICATION_SMTP_HOST or not settings.NOTIFICATION_FROM_EMAIL:
        raise RuntimeError("Email notification provider is not configured.")
    with smtplib.SMTP(
        settings.NOTIFICATION_SMTP_HOST,
        settings.NOTIFICATION_SMTP_PORT,
        timeout=settings.NOTIFICATION_SMTP_TIMEOUT_SECONDS,
    ) as client:
        if settings.NOTIFICATION_SMTP_USE_TLS:
            client.starttls()
        if settings.NOTIFICATION_SMTP_USERNAME:
            client.login(
                settings.NOTIFICATION_SMTP_USERNAME,
                settings.NOTIFICATION_SMTP_PASSWORD,
            )
        client.send_message(message)


async def _deliver(notification: NotificationOutbox) -> None:
    if notification.channel == "dashboard":
        return
    if notification.channel == "email":
        message = _render_email(notification)
        await asyncio.to_thread(_send_email_sync, message)
        return
    raise RuntimeError("Unsupported notification channel.")


def _retry_delay(attempt_count: int) -> timedelta:
    seconds = min(
        settings.NOTIFICATION_RETRY_BASE_SECONDS * (2 ** max(attempt_count - 1, 0)),
        settings.NOTIFICATION_RETRY_MAX_SECONDS,
    )
    return timedelta(seconds=seconds)


async def dispatch_due_notifications(
    db: AsyncSession,
    *,
    store_id: UUID,
    limit: int,
    deliverer: Callable[[NotificationOutbox], object] | None = None,
) -> dict[str, int]:
    now = utc_now()
    result = await db.execute(
        select(NotificationOutbox)
        .where(
            NotificationOutbox.store_id == store_id,
            NotificationOutbox.status.in_(["pending", "retry"]),
            NotificationOutbox.next_attempt_at <= now,
        )
        .order_by(NotificationOutbox.next_attempt_at, NotificationOutbox.created_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    notifications = list(result.scalars().all())
    delivered_count = 0
    retry_count = 0
    dead_letter_count = 0

    for notification in notifications:
        notification.status = "processing"
        notification.attempt_count += 1
        notification.last_attempt_at = now
        try:
            if deliverer is None:
                await _deliver(notification)
            else:
                outcome = deliverer(notification)
                if hasattr(outcome, "__await__"):
                    await outcome
            notification.status = "delivered"
            notification.delivered_at = utc_now()
            notification.failure_reason = None
            notification.dead_lettered_at = None
            delivered_count += 1
        except Exception as error:
            # Provider failures are stored as sanitized operational state only.
            failure = f"{error.__class__.__name__}: notification provider delivery failed"
            notification.failure_reason = failure[:1000]
            if notification.attempt_count >= notification.max_attempts:
                notification.status = "dead_letter"
                notification.dead_lettered_at = utc_now()
                dead_letter_count += 1
            else:
                notification.status = "retry"
                notification.next_attempt_at = utc_now() + _retry_delay(
                    notification.attempt_count
                )
                retry_count += 1

    return {
        "selected_count": len(notifications),
        "delivered_count": delivered_count,
        "retry_count": retry_count,
        "dead_letter_count": dead_letter_count,
    }


async def retry_notification(
    db: AsyncSession,
    *,
    store_id: UUID,
    notification_id: UUID,
) -> NotificationOutbox:
    result = await db.execute(
        select(NotificationOutbox)
        .where(
            NotificationOutbox.id == notification_id,
            NotificationOutbox.store_id == store_id,
        )
        .with_for_update()
    )
    notification = result.scalar_one_or_none()
    if notification is None:
        raise NotificationOutboxError(
            "notification_not_found", "Notification not found.", status_code=404
        )
    if notification.status == "delivered":
        raise NotificationOutboxError(
            "notification_already_delivered",
            "Notification has already been delivered.",
            status_code=409,
        )
    notification.status = "pending"
    notification.next_attempt_at = utc_now()
    notification.failure_reason = None
    notification.dead_lettered_at = None
    return notification
