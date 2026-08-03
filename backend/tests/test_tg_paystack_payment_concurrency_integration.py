import asyncio
import inspect
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings
from app.models import (
    Order,
    OrderItem,
    Product,
    Store,
    Transaction,
    User,
)
from app.services.payment_confirmation import (
    PaymentConfirmation,
    confirm_payment,
)


EXPECTED_ALEMBIC_HEAD = "9d1f3b5c7e2a"
EXPECTED_TEST_DATABASE = "storefront_platform_test"
CONCURRENCY_TIMEOUT_SECONDS = 15


def test_concurrency_guards_are_declared_in_model():
    indexes = {
        index.name: index
        for index in Transaction.__table__.indexes
    }
    active_index = indexes[
        "uq_transactions_active_order_provider"
    ]
    provider_identity_index = indexes[
        "uq_transactions_provider_transaction_id"
    ]

    assert active_index.unique is True
    assert [
        column.name
        for column in active_index.columns
    ] == ["order_id", "provider"]
    assert "pending" in str(
        active_index.dialect_options[
            "postgresql"
        ]["where"]
    )
    assert "success" in str(
        active_index.dialect_options[
            "postgresql"
        ]["where"]
    )
    assert provider_identity_index.unique is True


def test_confirmation_locks_payment_order_and_inventory_rows():
    source = inspect.getsource(confirm_payment)

    assert source.count(".with_for_update()") >= 2
    assert "_deduct_inventory_once" in source
    assert "already_confirmed=True" in source


def validated_test_database_url() -> URL:
    raw_url = os.environ.get(
        "TEST_DATABASE_URL",
        "",
    ).strip()

    if not raw_url:
        pytest.skip(
            "TEST_DATABASE_URL is not configured."
        )

    url = make_url(raw_url)

    if url.drivername != "postgresql+asyncpg":
        pytest.fail(
            "Payment concurrency tests require "
            "postgresql+asyncpg."
        )

    if url.database != EXPECTED_TEST_DATABASE:
        pytest.fail(
            "Safety stop: payment concurrency tests require the "
            "disposable storefront_platform_test database."
        )

    return url


@pytest_asyncio.fixture
async def test_database():
    url = validated_test_database_url()
    engine = create_async_engine(
        url,
        echo=False,
        pool_pre_ping=True,
    )
    sessions = async_sessionmaker(
        engine,
        expire_on_commit=False,
        class_=AsyncSession,
    )

    try:
        async with engine.connect() as connection:
            database_name = await connection.scalar(
                text("SELECT current_database()")
            )
            revision = await connection.scalar(
                text(
                    "SELECT version_num FROM alembic_version"
                )
            )

        assert database_name == EXPECTED_TEST_DATABASE
        assert revision == EXPECTED_ALEMBIC_HEAD

        yield sessions
    finally:
        await engine.dispose()


async def create_fixture(sessions):
    suffix = uuid4().hex[:12]
    now = datetime.now(timezone.utc)

    async with sessions() as session:
        seller = User(
            email=(
                f"tg-paystack-concurrency-{suffix}@example.com"
            ),
            full_name="TG Paystack Concurrency Seller",
            password_hash="test-password-hash",
            role="merchant",
            is_active=True,
            is_verified=True,
        )
        session.add(seller)
        await session.flush()

        store = Store(
            owner_id=seller.id,
            slug=f"tg-paystack-concurrency-{suffix}",
            name="TG Paystack Concurrency Store",
            social_links={},
            theme="default",
            is_active=True,
            is_suspended=False,
            publication_status="published",
            plan_name="business",
            subscription_status="active",
            trial_ends_at=None,
            subscription_ends_at=(
                now + timedelta(days=30)
            ),
            monthly_fee=Decimal("80.00"),
        )
        session.add(store)
        await session.flush()

        product = Product(
            store_id=store.id,
            name="Payment Concurrency Product",
            slug=f"payment-concurrency-{suffix}",
            product_type="physical",
            price=Decimal("25.00"),
            stock_quantity=5,
            is_active=True,
            is_featured=False,
        )
        session.add(product)
        await session.flush()

        order = Order(
            store_id=store.id,
            order_number=f"ORD-PAY-{suffix.upper()}",
            status="pending",
            payment_status="pending",
            fulfillment_status="not_started",
            inventory_deducted=False,
            is_oversold=False,
            customer_name="Payment Test Customer",
            customer_phone="+233200000000",
            customer_email="customer@example.com",
            subtotal=Decimal("50.00"),
            delivery_fee=Decimal("0.00"),
            total=Decimal("50.00"),
            currency="GHS",
        )
        session.add(order)
        await session.flush()

        item = OrderItem(
            store_id=store.id,
            order_id=order.id,
            product_id=product.id,
            product_name=product.name,
            product_type=product.product_type,
            selected_options={},
            configuration_snapshot=[],
            unit_price=Decimal("25.00"),
            quantity=2,
            line_total=Decimal("50.00"),
        )
        transaction = Transaction(
            order_id=order.id,
            store_id=store.id,
            provider="paystack",
            provider_reference=f"MSF-{suffix.upper()}",
            payer_email="customer@example.com",
            amount=order.total,
            currency="GHS",
            status="pending",
            authorization_url=(
                "https://checkout.paystack.com/test"
            ),
            access_code="test-access-code",
            raw_response={"operation": "initialize"},
        )
        session.add_all([item, transaction])
        await session.commit()

        return {
            "seller_id": seller.id,
            "store_id": store.id,
            "product_id": product.id,
            "order_id": order.id,
            "transaction_id": transaction.id,
            "reference": transaction.provider_reference,
        }


async def cleanup_fixture(sessions, fixture):
    async with sessions() as session:
        await session.execute(
            delete(Transaction).where(
                Transaction.order_id == fixture["order_id"]
            )
        )
        await session.execute(
            delete(OrderItem).where(
                OrderItem.order_id == fixture["order_id"]
            )
        )
        await session.execute(
            delete(Order).where(
                Order.id == fixture["order_id"]
            )
        )
        await session.execute(
            delete(Product).where(
                Product.id == fixture["product_id"]
            )
        )
        await session.execute(
            delete(Store).where(
                Store.id == fixture["store_id"]
            )
        )
        await session.execute(
            delete(User).where(
                User.id == fixture["seller_id"]
            )
        )
        await session.commit()


async def run_confirmation(
    sessions,
    *,
    confirmation,
    source,
):
    async with sessions() as session:
        return await confirm_payment(
            session,
            confirmation=confirmation,
            source=source,
        )


@pytest.mark.asyncio
async def test_redirect_webhook_race_confirms_and_deducts_once(
    test_database,
    monkeypatch,
):
    sessions = test_database
    fixture = await create_fixture(sessions)
    monkeypatch.setattr(settings, "PAYMENTS_ENABLED", True)
    monkeypatch.setattr(
        settings,
        "TG_DIGITAL_HUB_PAYSTACK_ENABLED",
        True,
    )
    monkeypatch.setattr(
        settings,
        "TG_DIGITAL_HUB_STORE_ID",
        fixture["store_id"],
    )
    monkeypatch.setattr(
        settings,
        "PAYSTACK_SECRET_KEY",
        "sk_test_secret",
    )
    confirmation = PaymentConfirmation(
        provider="paystack",
        provider_transaction_id="4099260516",
        reference=fixture["reference"],
        status="success",
        amount_minor=5000,
        currency="GHS",
        metadata_order_id=fixture["order_id"],
        metadata_store_id=fixture["store_id"],
        paid_at=datetime.now(timezone.utc),
        evidence={
            "provider": "paystack",
            "operation": "verify",
            "reference": fixture["reference"],
        },
    )

    try:
        results = await asyncio.wait_for(
            asyncio.gather(
                run_confirmation(
                    sessions,
                    confirmation=confirmation,
                    source="redirect_verify",
                ),
                run_confirmation(
                    sessions,
                    confirmation=confirmation,
                    source="webhook",
                ),
            ),
            timeout=CONCURRENCY_TIMEOUT_SECONDS,
        )

        assert sorted(
            result.already_confirmed
            for result in results
        ) == [False, True]

        async with sessions() as session:
            order = await session.scalar(
                select(Order).where(
                    Order.id == fixture["order_id"]
                )
            )
            product = await session.scalar(
                select(Product).where(
                    Product.id == fixture["product_id"]
                )
            )
            transaction = await session.scalar(
                select(Transaction).where(
                    Transaction.id
                    == fixture["transaction_id"]
                )
            )

            assert order.payment_status == "paid"
            assert (
                order.fulfillment_status
                == "awaiting_fulfillment"
            )
            assert order.inventory_deducted is True
            assert product.stock_quantity == 3
            assert transaction.status == "success"
            assert (
                transaction.provider_transaction_id
                == "4099260516"
            )

        async with sessions() as session:
            duplicate = Transaction(
                order_id=fixture["order_id"],
                store_id=fixture["store_id"],
                provider="paystack",
                provider_reference=(
                    f"{fixture['reference']}-DUPLICATE"
                ),
                payer_email="customer@example.com",
                amount=Decimal("50.00"),
                currency="GHS",
                status="pending",
            )
            session.add(duplicate)

            with pytest.raises(IntegrityError):
                await session.commit()

            await session.rollback()

        async with sessions() as session:
            transaction_count = await session.scalar(
                select(func.count(Transaction.id)).where(
                    Transaction.order_id
                    == fixture["order_id"]
                )
            )

            assert transaction_count == 1
    finally:
        await cleanup_fixture(sessions, fixture)
