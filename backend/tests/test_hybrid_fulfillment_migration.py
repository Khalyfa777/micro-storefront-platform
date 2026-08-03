import ast
import importlib.util
from pathlib import Path

from app.models import (
    FulfillmentInventoryItem,
    FulfillmentJob,
    InventoryPool,
    OrderItem,
    ProductVariant,
)


EXPECTED_REVISION = "7c9e2a4d6f8b"
EXPECTED_PARENT = "5a7c9e1b3d6f"
EXPECTED_GRAPH_HEAD = "9d1f3b5c7e2a"
VERSIONS_DIRECTORY = Path(__file__).resolve().parents[1] / "alembic" / "versions"
MIGRATION_PATH = (
    VERSIONS_DIRECTORY
    / "7c9e2a4d6f8b_add_hybrid_fulfillment_engine.py"
)


def assignment_value(tree: ast.Module, name: str):
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        if any(
            isinstance(target, ast.Name) and target.id == name
            for target in targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError(f"Missing migration assignment: {name}")


def migration_graph():
    revisions = {}
    for path in VERSIONS_DIRECTORY.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        revisions[assignment_value(tree, "revision")] = assignment_value(
            tree, "down_revision"
        )
    parents = {
        parent
        for value in revisions.values()
        for parent in (value if isinstance(value, tuple) else (value,))
        if parent is not None
    }
    return revisions, set(revisions) - parents


def load_migration():
    spec = importlib.util.spec_from_file_location("hybrid_fulfillment_migration", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_has_exact_revision_parent_and_one_head():
    module = load_migration()
    revisions, heads = migration_graph()
    assert module.revision == EXPECTED_REVISION
    assert module.down_revision == EXPECTED_PARENT
    assert revisions[EXPECTED_REVISION] == EXPECTED_PARENT
    assert revisions[EXPECTED_GRAPH_HEAD] == EXPECTED_REVISION
    assert heads == {EXPECTED_GRAPH_HEAD}


def test_integrity_preflight_fails_before_schema_mutation():
    source = MIGRATION_PATH.read_text(encoding="utf-8")
    upgrade = source.split("def upgrade() -> None:", 1)[1].split(
        "def downgrade() -> None:", 1
    )[0]
    assert upgrade.index("_assert_existing_order_item_integrity()") < upgrade.index(
        "op.create_unique_constraint("
    )
    assert "customer_order.store_id <> product.store_id" in source
    assert "UPDATE products" not in source
    assert "DELETE FROM order_items" not in source


def test_migration_contains_complete_store_scoped_schema():
    source = MIGRATION_PATH.read_text(encoding="utf-8")
    required = {
        "inventory_pools",
        "product_variants",
        "fulfillment_inventory_items",
        "fulfillment_jobs",
        "fulfillment_events",
        "fk_order_items_variant_product_store",
        "fk_fulfillment_jobs_order_item_order_store",
        "fk_fulfillment_jobs_order_item_variant_store",
        "fk_fulfillment_events_job_order_item_store",
        "uq_fulfillment_inventory_store_fingerprint",
        "uq_fulfillment_jobs_order_item_id",
        "ck_fulfillment_jobs_capacity_binding",
        "trg_fulfillment_events_append_only",
    }
    for token in required:
        assert token in source


def test_append_only_trigger_rejects_update_and_delete():
    source = MIGRATION_PATH.read_text(encoding="utf-8")
    assert "BEFORE UPDATE OR DELETE ON fulfillment_events" in source
    assert "RAISE EXCEPTION 'fulfillment_events is append-only'" in source


def test_models_and_migration_agree_on_core_constraints():
    tables = [
        InventoryPool.__table__,
        ProductVariant.__table__,
        OrderItem.__table__,
        FulfillmentInventoryItem.__table__,
        FulfillmentJob.__table__,
    ]
    model_names = {
        constraint.name
        for table in tables
        for constraint in table.constraints
        if constraint.name
    }
    source = MIGRATION_PATH.read_text(encoding="utf-8")
    for name in {
        "uq_inventory_pools_id_store_id",
        "uq_product_variants_id_product_store",
        "fk_order_items_variant_product_store",
        "ck_fulfillment_inventory_exactly_one_target",
        "ck_fulfillment_jobs_capacity_binding",
    }:
        assert name in model_names
        assert name in source


def test_downgrade_removes_only_batch_two_objects():
    source = MIGRATION_PATH.read_text(encoding="utf-8")
    downgrade = source.split("def downgrade() -> None:", 1)[1]
    assert 'op.drop_table("fulfillment_events")' in downgrade
    assert 'op.drop_table("product_variants")' in downgrade
    assert 'op.drop_column("orders", "payment_status")' not in downgrade
    assert 'op.drop_table("transactions")' not in downgrade
