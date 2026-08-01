from datetime import (
    datetime,
    timedelta,
    timezone,
)
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import app.api.v1.seller_onboarding_settings as settings_api
import app.api.v1.sellers as sellers_api
from app.models import (
    SellerInvitation,
    SellerOnboardingSettings,
    SellerOnboardingSettingsEvent,
    Store,
    SubscriptionPlan,
    User,
)
from app.schemas.seller import (
    AdminSellerCreateRequest,
)
from app.schemas.seller_onboarding_settings import (
    AdminSellerOnboardingSettingsUpdate,
)
from app.services.subscription import (
    PAID_SUBSCRIPTION_DAYS,
    build_seller_onboarding_subscription_terms,
    plan_can_start_paid_access,
)


class FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class FakeSession:
    def __init__(self, results=()):
        self.results = list(results)
        self.added = []
        self.commit_count = 0
        self.rollback_count = 0
        self.flush_count = 0
        self.refresh_count = 0

    async def execute(self, statement):
        del statement

        if not self.results:
            raise AssertionError(
                "Unexpected database execute call."
            )

        return FakeResult(
            self.results.pop(0)
        )

    def add(self, value):
        self.added.append(value)

    async def flush(self):
        self.flush_count += 1

        for value in self.added:
            if getattr(value, "id", None) is None:
                value.id = uuid4()

    async def commit(self):
        self.commit_count += 1

    async def rollback(self):
        self.rollback_count += 1

    async def refresh(self, value):
        del value
        self.refresh_count += 1


def make_plan(
    *,
    name="starter",
    monthly_fee=Decimal("30.00"),
):
    return SubscriptionPlan(
        id=uuid4(),
        name=name,
        display_name=name.title(),
        monthly_fee=monthly_fee,
        is_quote_only=False,
        product_limit=10,
        can_upload_images=True,
        can_use_custom_domain=False,
        can_receive_online_payments=False,
        is_active=True,
    )


def make_settings(
    *,
    free_trial_enabled,
    trial_days=14,
    updated_at=None,
):
    return SellerOnboardingSettings(
        id=1,
        free_trial_enabled=free_trial_enabled,
        trial_days=trial_days,
        updated_at=(
            updated_at
            or datetime.now(timezone.utc)
        ),
    )


def make_admin():
    return SimpleNamespace(
        id=uuid4(),
        role="platform_admin",
        email="admin@storeplughq.com",
    )


def make_payload(
    *,
    email="new-seller@example.com",
    slug="new-seller-store",
):
    return AdminSellerCreateRequest(
        full_name="New Seller",
        email=email,
        phone_number="0544494613",
        store_name="New Seller Store",
        store_slug=slug,
        plan_name="starter",
    )


@pytest.mark.parametrize(
    ("trial_days", "valid"),
    [
        (1, True),
        (14, True),
        (365, True),
        (0, False),
        (366, False),
    ],
)
def test_onboarding_settings_schema_bounds(
    trial_days,
    valid,
):
    values = {
        "expected_updated_at": (
            datetime.now(timezone.utc)
        ),
        "free_trial_enabled": True,
        "trial_days": trial_days,
    }

    if valid:
        payload = (
            AdminSellerOnboardingSettingsUpdate(
                **values
            )
        )
        assert payload.trial_days == trial_days
        return

    with pytest.raises(ValidationError):
        AdminSellerOnboardingSettingsUpdate(
            **values
        )


@pytest.mark.asyncio
async def test_get_settings_returns_authoritative_defaults():
    updated_at = datetime(
        2026,
        7,
        18,
        12,
        0,
        tzinfo=timezone.utc,
    )
    session = FakeSession(
        [
            make_settings(
                free_trial_enabled=True,
                trial_days=25,
                updated_at=updated_at,
            )
        ]
    )

    response = (
        await settings_api
        .get_seller_onboarding_settings(
            make_admin(),
            session,
        )
    )

    assert response.id == 1
    assert response.free_trial_enabled is True
    assert response.trial_days == 25
    assert (
        response.paid_subscription_days
        == PAID_SUBSCRIPTION_DAYS
    )
    assert response.updated_at == updated_at
    assert session.commit_count == 0
    assert session.rollback_count == 0


@pytest.mark.asyncio
async def test_settings_noop_creates_no_audit_event():
    updated_at = datetime(
        2026,
        7,
        18,
        12,
        0,
        tzinfo=timezone.utc,
    )
    onboarding_settings = make_settings(
        free_trial_enabled=True,
        trial_days=14,
        updated_at=updated_at,
    )
    session = FakeSession(
        [onboarding_settings]
    )

    response = (
        await settings_api
        .update_seller_onboarding_settings(
            AdminSellerOnboardingSettingsUpdate(
                expected_updated_at=updated_at,
                free_trial_enabled=True,
                trial_days=14,
            ),
            make_admin(),
            session,
        )
    )

    assert response.free_trial_enabled is True
    assert response.trial_days == 14
    assert session.added == []
    assert session.flush_count == 0
    assert session.commit_count == 1
    assert session.rollback_count == 0
    assert session.refresh_count == 0


def test_trial_terms_use_configured_duration():
    now = datetime(
        2026,
        7,
        18,
        12,
        0,
        tzinfo=timezone.utc,
    )
    plan = make_plan()
    onboarding_settings = make_settings(
        free_trial_enabled=True,
        trial_days=21,
    )

    result = (
        build_seller_onboarding_subscription_terms(
            onboarding_settings=(
                onboarding_settings
            ),
            plan=plan,
            now=now,
        )
    )

    assert result.subscription_status == "trial"
    assert result.monthly_fee == Decimal("0.00")
    assert (
        result.trial_ends_at
        == now + timedelta(days=21)
    )
    assert result.subscription_ends_at is None


def test_trial_terms_allow_quote_only_plan():
    now = datetime(
        2026,
        7,
        18,
        12,
        0,
        tzinfo=timezone.utc,
    )
    plan = make_plan(monthly_fee=Decimal("0.00"))
    plan.is_quote_only = True
    onboarding_settings = make_settings(
        free_trial_enabled=True,
        trial_days=14,
    )

    result = (
        build_seller_onboarding_subscription_terms(
            onboarding_settings=onboarding_settings,
            plan=plan,
            now=now,
        )
    )

    assert result.subscription_status == "trial"
    assert result.monthly_fee == Decimal("0.00")
    assert result.trial_ends_at == (
        now + timedelta(days=14)
    )
    assert result.subscription_ends_at is None


def test_paid_terms_start_immediately_for_one_period():
    now = datetime(
        2026,
        7,
        18,
        12,
        0,
        tzinfo=timezone.utc,
    )
    plan = make_plan(
        monthly_fee=Decimal("80.00"),
    )
    onboarding_settings = make_settings(
        free_trial_enabled=False,
        trial_days=45,
    )

    result = (
        build_seller_onboarding_subscription_terms(
            onboarding_settings=(
                onboarding_settings
            ),
            plan=plan,
            now=now,
        )
    )

    assert result.subscription_status == "active"
    assert result.monthly_fee == Decimal("80.00")
    assert result.trial_ends_at is None
    assert (
        result.subscription_ends_at
        == now
        + timedelta(
            days=PAID_SUBSCRIPTION_DAYS
        )
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    (
        "free_trial_enabled",
        "expected_status",
        "expected_fee",
    ),
    [
        (
            True,
            "trial",
            Decimal("0.00"),
        ),
        (
            False,
            "active",
            Decimal("30.00"),
        ),
    ],
)
async def test_seller_creation_snapshots_current_defaults(
    monkeypatch,
    free_trial_enabled,
    expected_status,
    expected_fee,
):
    plan = make_plan()
    onboarding_settings = make_settings(
        free_trial_enabled=(
            free_trial_enabled
        ),
        trial_days=18,
    )
    session = FakeSession(
        [
            onboarding_settings,
            plan,
            None,
            None,
        ]
    )
    admin = make_admin()

    monkeypatch.setattr(
        sellers_api,
        "generate_invitation_token",
        lambda: "fixed-invitation-token",
    )
    monkeypatch.setattr(
        sellers_api,
        "hash_invitation_token",
        lambda value: f"hashed:{value}",
    )
    monkeypatch.setattr(
        sellers_api,
        "build_invitation_url",
        lambda value: (
            "https://dashboard.storeplughq.com/"
            f"accept-invite?token={value}"
        ),
    )
    monkeypatch.setattr(
        sellers_api,
        "get_invitation_expiry",
        lambda now: (
            now + timedelta(hours=72)
        ),
    )

    response = await sellers_api.create_admin_seller(
        make_payload(),
        admin,
        session,
    )

    stores = [
        value
        for value in session.added
        if isinstance(value, Store)
    ]
    sellers = [
        value
        for value in session.added
        if isinstance(value, User)
    ]
    invitations = [
        value
        for value in session.added
        if isinstance(
            value,
            SellerInvitation,
        )
    ]

    assert len(stores) == 1
    assert len(sellers) == 1
    assert len(invitations) == 1

    store = stores[0]

    assert response.subscription_status == (
        expected_status
    )
    assert response.monthly_fee == expected_fee
    assert store.subscription_status == (
        expected_status
    )
    assert store.monthly_fee == expected_fee
    assert response.access_period_days == (
        18
        if free_trial_enabled
        else PAID_SUBSCRIPTION_DAYS
    )
    assert response.access_starts_at.tzinfo is not None

    if free_trial_enabled:
        assert store.trial_ends_at is not None
        assert store.subscription_ends_at is None
    else:
        assert store.trial_ends_at is None
        assert store.subscription_ends_at is not None

    assert store.publication_status == "draft"
    assert sellers[0].is_active is False
    assert sellers[0].is_verified is False
    assert session.commit_count == 1
    assert session.rollback_count == 0


@pytest.mark.asyncio
async def test_seller_creation_fails_closed_without_defaults():
    session = FakeSession([None])

    with pytest.raises(HTTPException) as error:
        await sellers_api.create_admin_seller(
            make_payload(),
            make_admin(),
            session,
        )

    assert error.value.status_code == 503
    assert (
        error.value.detail
        == (
            "Seller onboarding defaults are "
            "temporarily unavailable."
        )
    )
    assert session.added == []
    assert session.commit_count == 0
    assert session.rollback_count == 1


@pytest.mark.asyncio
async def test_settings_update_is_audited_atomically():
    current_time = datetime(
        2026,
        7,
        18,
        12,
        0,
        tzinfo=timezone.utc,
    )
    onboarding_settings = make_settings(
        free_trial_enabled=True,
        trial_days=14,
        updated_at=current_time,
    )
    session = FakeSession(
        [
            onboarding_settings,
            make_plan().id,
        ]
    )
    admin = make_admin()

    response = (
        await settings_api
        .update_seller_onboarding_settings(
            AdminSellerOnboardingSettingsUpdate(
                expected_updated_at=current_time,
                free_trial_enabled=False,
                trial_days=21,
            ),
            admin,
            session,
        )
    )

    events = [
        value
        for value in session.added
        if isinstance(
            value,
            SellerOnboardingSettingsEvent,
        )
    ]

    assert response.free_trial_enabled is False
    assert response.trial_days == 21
    assert (
        response.paid_subscription_days
        == PAID_SUBSCRIPTION_DAYS
    )
    assert len(events) == 1
    assert (
        events[0]
        .previous_free_trial_enabled
        is True
    )
    assert (
        events[0]
        .new_free_trial_enabled
        is False
    )
    assert events[0].previous_trial_days == 14
    assert events[0].new_trial_days == 21
    assert session.flush_count == 1
    assert session.commit_count == 1
    assert session.rollback_count == 0
    assert session.refresh_count == 1


@pytest.mark.asyncio
async def test_settings_update_rejects_stale_snapshot():
    stored_time = datetime(
        2026,
        7,
        18,
        12,
        0,
        tzinfo=timezone.utc,
    )
    onboarding_settings = make_settings(
        free_trial_enabled=True,
        trial_days=14,
        updated_at=stored_time,
    )
    session = FakeSession(
        [onboarding_settings]
    )

    with pytest.raises(HTTPException) as error:
        await settings_api.update_seller_onboarding_settings(
            AdminSellerOnboardingSettingsUpdate(
                expected_updated_at=(
                    stored_time
                    - timedelta(seconds=1)
                ),
                free_trial_enabled=False,
                trial_days=30,
            ),
            make_admin(),
            session,
        )

    assert error.value.status_code == 409
    assert session.added == []
    assert session.commit_count == 0
    assert session.rollback_count == 1


def test_immediate_paid_access_rejects_quote_only_plan():
    now = datetime(
        2026,
        7,
        18,
        12,
        0,
        tzinfo=timezone.utc,
    )
    plan = make_plan(monthly_fee=Decimal("0.00"))
    plan.is_quote_only = True
    onboarding_settings = make_settings(
        free_trial_enabled=False,
    )

    assert plan_can_start_paid_access(plan) is False

    with pytest.raises(
        ValueError,
        match="active priced plan",
    ):
        build_seller_onboarding_subscription_terms(
            onboarding_settings=onboarding_settings,
            plan=plan,
            now=now,
        )


def test_immediate_paid_access_requires_positive_price():
    plan = make_plan(monthly_fee=Decimal("0.00"))

    assert plan_can_start_paid_access(plan) is False


@pytest.mark.asyncio
async def test_settings_update_rejects_no_priced_plan():
    current_time = datetime(
        2026,
        7,
        18,
        12,
        0,
        tzinfo=timezone.utc,
    )
    onboarding_settings = make_settings(
        free_trial_enabled=True,
        trial_days=14,
        updated_at=current_time,
    )
    session = FakeSession(
        [
            onboarding_settings,
            None,
        ]
    )

    with pytest.raises(HTTPException) as error:
        await settings_api.update_seller_onboarding_settings(
            AdminSellerOnboardingSettingsUpdate(
                expected_updated_at=current_time,
                free_trial_enabled=False,
                trial_days=14,
            ),
            make_admin(),
            session,
        )

    assert error.value.status_code == 409
    assert (
        error.value.detail
        == (
            "Keep at least one active plan with "
            "a price above GHS 0 before turning "
            "off free trials."
        )
    )
    assert session.added == []
    assert session.commit_count == 0
    assert session.rollback_count == 1


@pytest.mark.asyncio
async def test_seller_creation_rejects_quote_only_paid_start():
    onboarding_settings = make_settings(
        free_trial_enabled=False,
    )
    plan = make_plan(monthly_fee=Decimal("0.00"))
    plan.is_quote_only = True
    session = FakeSession(
        [
            onboarding_settings,
            plan,
            None,
            None,
        ]
    )

    with pytest.raises(HTTPException) as error:
        await sellers_api.create_admin_seller(
            make_payload(),
            make_admin(),
            session,
        )

    assert error.value.status_code == 400
    assert (
        error.value.detail
        == (
            "Immediate paid access requires "
            "an active priced plan."
        )
    )
    assert session.added == []
    assert session.commit_count == 0
    assert session.rollback_count == 1
