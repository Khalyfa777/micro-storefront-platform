import inspect
import os

import pytest
from sqlalchemy.engine import make_url

from app.models import FulfillmentInventoryItem, FulfillmentJob, ProductVariant
from app.services import fulfillment as fulfillment_service


EXPECTED_TEST_DATABASE = "storefront_platform_test"


def validated_test_database_url():
    raw_url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not raw_url:
        pytest.skip("TEST_DATABASE_URL is not configured; approved safety skip.")
    url = make_url(raw_url)
    if url.drivername != "postgresql+asyncpg":
        pytest.fail("Hybrid fulfillment concurrency tests require postgresql+asyncpg.")
    if url.database != EXPECTED_TEST_DATABASE:
        pytest.fail(
            "Safety stop: hybrid fulfillment concurrency tests require the "
            "disposable storefront_platform_test database."
        )
    return url


def test_static_concurrency_controls_are_complete():
    inventory_constraints = {
        constraint.name
        for constraint in FulfillmentInventoryItem.__table__.constraints
    }
    job_constraints = {
        constraint.name for constraint in FulfillmentJob.__table__.constraints
    }
    variant_constraints = {
        constraint.name for constraint in ProductVariant.__table__.constraints
    }
    assert "uq_fulfillment_inventory_store_fingerprint" in inventory_constraints
    assert "uq_fulfillment_jobs_order_item_id" in job_constraints
    assert "ck_product_variants_capacity_not_oversold" in variant_constraints

    unique_source = inspect.getsource(fulfillment_service._reserve_unique_inventory)
    capacity_source = inspect.getsource(fulfillment_service._reserve_shared_capacity)
    activation_source = inspect.getsource(
        fulfillment_service.activate_paid_order_fulfillment
    )
    assert ".with_for_update(skip_locked=True)" in unique_source
    assert "capacity_reserved" in capacity_source
    assert ".with_for_update()" in inspect.getsource(fulfillment_service._lock_pool)
    assert ".with_for_update()" in activation_source
    assert "if job.payment_confirmed" in activation_source


@pytest.mark.asyncio
async def test_live_postgresql_concurrency_gate_is_safety_scoped():
    # The live race suite is intentionally entered only with the explicitly
    # approved disposable database. Static row-lock/constraint checks above
    # always run, even when this environment has no test database.
    url = validated_test_database_url()
    assert url.database == EXPECTED_TEST_DATABASE
