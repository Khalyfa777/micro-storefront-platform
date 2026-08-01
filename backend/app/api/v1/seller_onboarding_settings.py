import logging
from datetime import datetime, timezone

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_platform_admin
from app.db.session import get_db
from app.models import (
    SellerOnboardingSettings,
    SellerOnboardingSettingsEvent,
    SubscriptionPlan,
    User,
)
from app.schemas.seller_onboarding_settings import (
    AdminSellerOnboardingSettingsResponse,
    AdminSellerOnboardingSettingsUpdate,
)
from app.services.subscription import (
    PAID_SUBSCRIPTION_DAYS,
    SELLER_ONBOARDING_SETTINGS_ID,
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/admin/seller-onboarding-settings",
    tags=["admin-seller-onboarding-settings"],
)


def _to_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def _timestamps_match(
    current: datetime,
    expected: datetime,
) -> bool:
    return (
        _to_aware(current)
        == _to_aware(expected)
    )


def _settings_unavailable() -> HTTPException:
    return HTTPException(
        status_code=(
            status.HTTP_503_SERVICE_UNAVAILABLE
        ),
        detail=(
            "Seller onboarding defaults are "
            "temporarily unavailable."
        ),
    )


def _to_response(
    settings: SellerOnboardingSettings,
) -> AdminSellerOnboardingSettingsResponse:
    return AdminSellerOnboardingSettingsResponse(
        id=SELLER_ONBOARDING_SETTINGS_ID,
        free_trial_enabled=(
            settings.free_trial_enabled
        ),
        trial_days=settings.trial_days,
        paid_subscription_days=(
            PAID_SUBSCRIPTION_DAYS
        ),
        updated_at=settings.updated_at,
    )


@router.get(
    "",
    response_model=(
        AdminSellerOnboardingSettingsResponse
    ),
)
async def get_seller_onboarding_settings(
    current_admin: User = Depends(
        require_platform_admin
    ),
    db: AsyncSession = Depends(get_db),
) -> AdminSellerOnboardingSettingsResponse:
    del current_admin

    result = await db.execute(
        select(SellerOnboardingSettings).where(
            SellerOnboardingSettings.id
            == SELLER_ONBOARDING_SETTINGS_ID
        )
    )
    settings = result.scalar_one_or_none()

    if settings is None:
        raise _settings_unavailable()

    return _to_response(settings)


async def _require_immediate_paid_plan(
    db: AsyncSession,
) -> None:
    result = await db.execute(
        select(SubscriptionPlan.id)
        .where(
            SubscriptionPlan.is_active.is_(True),
            SubscriptionPlan.is_quote_only.is_(False),
            SubscriptionPlan.monthly_fee > 0,
        )
        .order_by(SubscriptionPlan.name.asc())
        .limit(1)
        .with_for_update()
    )

    if result.scalar_one_or_none() is None:
        await db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Keep at least one active plan with "
                "a price above GHS 0 before turning "
                "off free trials."
            ),
        )


@router.patch(
    "",
    response_model=(
        AdminSellerOnboardingSettingsResponse
    ),
)
async def update_seller_onboarding_settings(
    payload: AdminSellerOnboardingSettingsUpdate,
    current_admin: User = Depends(
        require_platform_admin
    ),
    db: AsyncSession = Depends(get_db),
) -> AdminSellerOnboardingSettingsResponse:
    try:
        result = await db.execute(
            select(SellerOnboardingSettings)
            .where(
                SellerOnboardingSettings.id
                == SELLER_ONBOARDING_SETTINGS_ID
            )
            .with_for_update()
        )
        settings = result.scalar_one_or_none()

        if settings is None:
            await db.rollback()
            raise _settings_unavailable()

        if not _timestamps_match(
            settings.updated_at,
            payload.expected_updated_at,
        ):
            await db.rollback()

            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Seller onboarding defaults "
                    "changed. Refresh and try again."
                ),
            )

        if not payload.free_trial_enabled:
            await _require_immediate_paid_plan(db)

        previous_free_trial_enabled = (
            settings.free_trial_enabled
        )
        previous_trial_days = (
            settings.trial_days
        )

        if (
            previous_free_trial_enabled
            == payload.free_trial_enabled
            and previous_trial_days
            == payload.trial_days
        ):
            response = _to_response(settings)
            await db.commit()
            return response

        changed_at = datetime.now(timezone.utc)

        settings.free_trial_enabled = (
            payload.free_trial_enabled
        )
        settings.trial_days = payload.trial_days
        settings.updated_by_user_id = (
            current_admin.id
        )
        settings.updated_at = changed_at

        event = SellerOnboardingSettingsEvent(
            settings_id=(
                SELLER_ONBOARDING_SETTINGS_ID
            ),
            actor_user_id=current_admin.id,
            actor_role=current_admin.role,
            previous_free_trial_enabled=(
                previous_free_trial_enabled
            ),
            new_free_trial_enabled=(
                payload.free_trial_enabled
            ),
            previous_trial_days=(
                previous_trial_days
            ),
            new_trial_days=payload.trial_days,
            created_at=changed_at,
        )

        db.add(event)
        await db.flush()
        await db.commit()
        await db.refresh(settings)

        logger.info(
            (
                "Admin %s changed seller onboarding "
                "defaults: free_trial_enabled=%s, "
                "trial_days=%s."
            ),
            current_admin.id,
            settings.free_trial_enabled,
            settings.trial_days,
        )

        return _to_response(settings)

    except HTTPException:
        raise
    except Exception:
        await db.rollback()
        raise
