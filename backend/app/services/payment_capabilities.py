from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Store
from app.services.plan_features import (
    ensure_plan_allows_online_payments,
    get_plan_feature_value,
)
from app.services.subscription import get_store_access_error


PAYMENTS_UNAVAILABLE_DETAIL = (
    "Online payments are temporarily unavailable."
)
PAYMENT_NOT_AVAILABLE_DETAIL = (
    "Online payment is not available for this order."
)


def get_configured_tg_store_id() -> UUID | None:
    configured = settings.TG_DIGITAL_HUB_STORE_ID

    if configured is None:
        return None

    if isinstance(configured, UUID):
        return configured

    try:
        return UUID(str(configured))
    except (TypeError, ValueError):
        return None


def tg_paystack_configuration_is_complete() -> bool:
    return bool(
        settings.PAYMENTS_ENABLED
        and settings.TG_DIGITAL_HUB_PAYSTACK_ENABLED
        and get_configured_tg_store_id() is not None
        and settings.PAYSTACK_SECRET_KEY
    )


def store_matches_configured_tg_identity(store: Store) -> bool:
    configured_store_id = get_configured_tg_store_id()

    if configured_store_id is None:
        return False

    try:
        store_id = UUID(str(store.id))
    except (AttributeError, TypeError, ValueError):
        return False

    return store_id == configured_store_id


def store_is_operational_for_payments(store: Store) -> bool:
    if not store_matches_configured_tg_identity(store):
        return False

    if (getattr(store, "publication_status", "draft") or "draft").lower() != "published":
        return False

    return get_store_access_error(store) is None


def get_effective_online_payment_flag(
    store: Store,
    *,
    plan_allows_online_payments: bool,
) -> bool:
    return bool(
        tg_paystack_configuration_is_complete()
        and store_is_operational_for_payments(store)
        and plan_allows_online_payments
    )


async def get_public_online_payment_flag(
    db: AsyncSession,
    store: Store,
) -> bool:
    if not (
        tg_paystack_configuration_is_complete()
        and store_is_operational_for_payments(store)
    ):
        return False

    try:
        plan_allowed = await get_plan_feature_value(
            db,
            store,
            "can_receive_online_payments",
        )
    except HTTPException:
        return False

    return bool(plan_allowed)


async def ensure_store_can_use_tg_paystack(
    db: AsyncSession,
    store: Store,
) -> None:
    if not tg_paystack_configuration_is_complete():
        raise HTTPException(
            status_code=503,
            detail=PAYMENTS_UNAVAILABLE_DETAIL,
        )

    if not store_is_operational_for_payments(store):
        raise HTTPException(
            status_code=404,
            detail=PAYMENT_NOT_AVAILABLE_DETAIL,
        )

    await ensure_plan_allows_online_payments(db, store)
