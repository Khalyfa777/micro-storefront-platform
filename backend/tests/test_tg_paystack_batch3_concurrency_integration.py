import asyncio
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import NotificationOutbox, Order, Store, Transaction, User
from app.services.notification_outbox import enqueue_confirmed_payment_notifications


EXPECTED_TEST_DATABASE = "storefront_platform_test"
EXPECTED_ALEMBIC_HEAD = "9d1f3b5c7e2a"


def validated_test_database_url():
    raw_url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not raw_url:
        pytest.skip("TEST_DATABASE_URL is not configured; approved safety skip.")
    url = make_url(raw_url)
    if url.drivername != "postgresql+asyncpg":
        pytest.fail("Batch 3 concurrency tests require postgresql+asyncpg.")
    if url.database != EXPECTED_TEST_DATABASE:
        pytest.fail(
            "Safety stop: Batch 3 concurrency tests require the disposable "
            "storefront_platform_test database."
        )
    return url


def test_outbox_declares_concurrent_duplicate_suppression():
    constraints = {
        constraint.name for constraint in NotificationOutbox.__table__.constraints
    }
    assert "uq_notification_outbox_event_channel_recipient" in constraints


@pytest.mark.asyncio
async def test_confirmed_payment_notification_is_inserted_once_under_concurrency():
    url = validated_test_database_url()
    engine = create_async_engine(url, pool_pre_ping=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    suffix = uuid4().hex[:12]
    fixture = {}

    try:
        async with engine.connect() as connection:
            assert await connection.scalar(text("SELECT current_database()")) == EXPECTED_TEST_DATABASE
            assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == EXPECTED_ALEMBIC_HEAD

        now = datetime.now(timezone.utc)
        async with sessions() as session:
            seller = User(
                email=f"batch3-outbox-{suffix}@example.com",
                full_name="Batch 3 Outbox Seller",
                password_hash="test-password-hash",
                role="merchant",
                is_active=True,
                is_verified=True,
            )
            session.add(seller)
            await session.flush()
            store = Store(
                owner_id=seller.id,
                slug=f"batch3-outbox-{suffix}",
                name="Batch 3 Outbox Store",
                social_links={},
                theme="default",
                is_active=True,
                is_suspended=False,
                publication_status="published",
                plan_name="business",
                subscription_status="active",
                trial_ends_at=None,
                subscription_ends_at=now + timedelta(days=30),
                monthly_fee=Decimal("80.00"),
            )
            session.add(store)
            await session.flush()
            order = Order(
                store_id=store.id,
                order_number=f"ORD-B3-{suffix.upper()}",
                status="paid",
                payment_status="paid",
                fulfillment_status="awaiting_fulfillment",
                inventory_deducted=True,
                is_oversold=False,
                customer_name="Batch 3 Customer",
                customer_phone="+233200000000",
                customer_email="customer@example.com",
                subtotal=Decimal("25.00"),
                delivery_fee=Decimal("0.00"),
                total=Decimal("25.00"),
                currency="GHS",
                payment_method="paystack",
                paid_at=now,
            )
            session.add(order)
            await session.flush()
            transaction = Transaction(
                order_id=order.id,
                store_id=store.id,
                provider="paystack",
                provider_reference=f"B3-{suffix.upper()}",
                provider_transaction_id=f"B3-PROVIDER-{suffix.upper()}",
                payer_email="customer@example.com",
                amount=order.total,
                currency="GHS",
                status="success",
                confirmation_source="webhook",
                authorization_url="https://checkout.paystack.com/test",
                access_code="test-access-code",
                raw_response={"status": "success"},
                verified_at=now,
            )
            session.add(transaction)
            await session.commit()
            fixture = {
                "seller_id": seller.id,
                "store_id": store.id,
                "order_id": order.id,
                "transaction_id": transaction.id,
            }

        async def enqueue_once():
            async with sessions() as session:
                order = await session.get(Order, fixture["order_id"])
                store = await session.get(Store, fixture["store_id"])
                transaction = await session.get(Transaction, fixture["transaction_id"])
                created = await enqueue_confirmed_payment_notifications(
                    session,
                    order=order,
                    store=store,
                    transaction=transaction,
                )
                await session.commit()
                return created

        created_counts = await asyncio.gather(enqueue_once(), enqueue_once())
        assert sum(created_counts) == 2

        async with sessions() as session:
            count = await session.scalar(
                select(func.count(NotificationOutbox.id)).where(
                    NotificationOutbox.store_id == fixture["store_id"],
                    NotificationOutbox.order_id == fixture["order_id"],
                )
            )
            assert count == 2
    finally:
        if fixture:
            async with sessions() as session:
                await session.execute(
                    delete(NotificationOutbox).where(
                        NotificationOutbox.store_id == fixture["store_id"]
                    )
                )
                await session.execute(
                    delete(Transaction).where(Transaction.id == fixture["transaction_id"])
                )
                await session.execute(delete(Order).where(Order.id == fixture["order_id"]))
                await session.execute(delete(Store).where(Store.id == fixture["store_id"]))
                await session.execute(delete(User).where(User.id == fixture["seller_id"]))
                await session.commit()
        await engine.dispose()
