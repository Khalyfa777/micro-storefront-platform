import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from app.models import (
    SellerOnboardingSettings,
    Store,
    SubscriptionPlan,
)


SELLER_ONBOARDING_SETTINGS_ID = 1
PAID_SUBSCRIPTION_DAYS = 30


def plan_can_start_paid_access(
    plan: SubscriptionPlan,
) -> bool:
    """Return whether a plan can begin immediate paid access."""

    return (
        plan.is_active is True
        and plan.is_quote_only is False
        and Decimal(plan.monthly_fee) > Decimal("0.00")
    )


@dataclass(frozen=True)
class SellerOnboardingSubscriptionTerms:
    subscription_status: str
    monthly_fee: Decimal
    trial_ends_at: datetime | None
    subscription_ends_at: datetime | None


def _to_aware(value):
    if value is None:
        return None

    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value


def build_seller_onboarding_subscription_terms(
    *,
    onboarding_settings: SellerOnboardingSettings,
    plan: SubscriptionPlan,
    now: datetime,
) -> SellerOnboardingSubscriptionTerms:
    """Resolve an immutable billing snapshot for one new seller.

    The platform setting is read and locked by the onboarding endpoint.
    Existing stores are never recalculated when the setting changes.
    """

    current_time = _to_aware(now)

    if current_time is None:
        raise ValueError(
            "Seller onboarding time is required."
        )

    if (
        onboarding_settings.id
        != SELLER_ONBOARDING_SETTINGS_ID
    ):
        raise ValueError(
            "Seller onboarding settings are inconsistent."
        )

    trial_days = int(
        onboarding_settings.trial_days
    )

    if not 1 <= trial_days <= 365:
        raise ValueError(
            "Seller onboarding trial duration is invalid."
        )

    if onboarding_settings.free_trial_enabled:
        return SellerOnboardingSubscriptionTerms(
            subscription_status="trial",
            monthly_fee=Decimal("0.00"),
            trial_ends_at=(
                current_time
                + timedelta(days=trial_days)
            ),
            subscription_ends_at=None,
        )

    if not plan_can_start_paid_access(plan):
        raise ValueError(
            "Immediate paid access requires an active priced plan."
        )

    return SellerOnboardingSubscriptionTerms(
        subscription_status="active",
        monthly_fee=Decimal(plan.monthly_fee),
        trial_ends_at=None,
        subscription_ends_at=(
            current_time
            + timedelta(
                days=PAID_SUBSCRIPTION_DAYS
            )
        ),
    )


def _normalize_optional_text(
    value: str | None,
) -> str | None:
    if value is None:
        return None

    normalized = value.strip()
    return normalized or None


def build_subscription_request_fingerprint(
    *,
    store_id: UUID,
    approved_by_user_id: UUID,
    plan_name: str | None,
    amount_paid: Decimal | None,
    extend_days: int,
    payment_method: str,
    payment_reference: str | None,
    note: str | None,
    mark_active: bool,
) -> str:
    """Return a deterministic fingerprint for a paid-subscription request."""

    canonical_payload = {
        "amount_paid": (
            format(
                amount_paid.quantize(
                    Decimal("0.01")
                ),
                "f",
            )
            if amount_paid is not None
            else None
        ),
        "approved_by_user_id": str(
            approved_by_user_id
        ),
        "extend_days": int(extend_days),
        "mark_active": bool(mark_active),
        "note": _normalize_optional_text(
            note
        ),
        "payment_method": (
            payment_method.lower().strip()
        ),
        "payment_reference": (
            _normalize_optional_text(
                payment_reference
            )
        ),
        "plan_name": (
            plan_name.lower().strip()
            if plan_name is not None
            else None
        ),
        "store_id": str(store_id),
    }

    encoded_payload = json.dumps(
        canonical_payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    return hashlib.sha256(
        encoded_payload
    ).hexdigest()


def get_store_access_error(store: Store) -> str | None:
    if not store.is_active:
        return "This store is temporarily unavailable."

    if store.is_suspended:
        return "This store is temporarily unavailable."

    status = (store.subscription_status or "trial").lower()
    now = datetime.now(timezone.utc)

    if status == "suspended":
        return "This store is temporarily unavailable."

    if status == "expired":
        return "This store is temporarily unavailable."

    if status == "trial":
        trial_ends_at = _to_aware(store.trial_ends_at)

        if (
            trial_ends_at is None
            or trial_ends_at <= now
        ):
            return "This store is temporarily unavailable."

    if status == "active":
        subscription_ends_at = _to_aware(store.subscription_ends_at)

        if (
            subscription_ends_at is None
            or subscription_ends_at <= now
        ):
            return "This store is temporarily unavailable."

    return None


def get_subscription_status_after_unsuspension(
    store: Store,
    now: datetime | None = None,
) -> str:
    """Restore access state from valid dates without granting unpaid time."""

    current_status = (
        store.subscription_status
        or "expired"
    ).lower().strip()
    current_time = _to_aware(
        now
    ) or datetime.now(timezone.utc)
    subscription_end = _to_aware(
        store.subscription_ends_at
    )
    trial_end = _to_aware(
        store.trial_ends_at
    )

    has_paid_time = bool(
        subscription_end is not None
        and subscription_end > current_time
    )
    has_trial_time = bool(
        trial_end is not None
        and trial_end > current_time
    )

    if current_status == "active":
        return (
            "active"
            if has_paid_time
            else "expired"
        )

    if current_status == "trial":
        return (
            "trial"
            if has_trial_time
            else "expired"
        )

    if current_status == "suspended":
        if has_paid_time:
            return "active"

        if has_trial_time:
            return "trial"

    return "expired"


def get_subscription_extension_base(
    store: Store,
    now: datetime,
) -> datetime:
    """Return the date from which a paid extension should begin.

    Active paid time is preserved. When a seller converts during a valid
    trial, the paid period starts after the remaining trial so no time is
    lost. Expired or invalid dates fall back to ``now``.
    """

    current_time = _to_aware(now) or datetime.now(timezone.utc)
    candidates = [current_time]

    subscription_end = _to_aware(
        store.subscription_ends_at
    )

    if subscription_end and subscription_end > current_time:
        candidates.append(subscription_end)

    if (store.subscription_status or "trial").lower() == "trial":
        trial_end = _to_aware(store.trial_ends_at)

        if trial_end and trial_end > current_time:
            candidates.append(trial_end)

    return max(candidates)
