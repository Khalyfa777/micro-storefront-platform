import ast
import importlib.util
from pathlib import Path

from app.models import (
    FulfillmentCustomerField,
    FulfillmentDeliveryToken,
    FulfillmentInternalNote,
    FulfillmentJob,
    NotificationOutbox,
    ProductOrderField,
)


EXPECTED_REVISION = "9d1f3b5c7e2a"
EXPECTED_PARENT = "7c9e2a4d6f8b"
VERSIONS_DIRECTORY = Path(__file__).resolve().parents[1] / "alembic" / "versions"
MIGRATION_PATH = VERSIONS_DIRECTORY / "9d1f3b5c7e2a_add_batch3_fulfillment_operations.py"
ROOT = Path(__file__).resolve().parents[1]


def assignment_value(tree: ast.Module, name: str):
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        if any(isinstance(target, ast.Name) and target.id == name for target in targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"Missing migration assignment: {name}")


def migration_graph():
    revisions = {}
    for path in VERSIONS_DIRECTORY.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        revisions[assignment_value(tree, "revision")] = assignment_value(tree, "down_revision")
    parents = {
        parent
        for value in revisions.values()
        for parent in (value if isinstance(value, tuple) else (value,))
        if parent is not None
    }
    return revisions, set(revisions) - parents


def load_migration():
    spec = importlib.util.spec_from_file_location("batch3_fulfillment_migration", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def model_constraint_names(*tables):
    return {
        constraint.name
        for table in tables
        for constraint in table.constraints
        if constraint.name
    }


def test_migration_has_exact_revision_parent_and_one_head():
    module = load_migration()
    revisions, heads = migration_graph()
    assert module.revision == EXPECTED_REVISION
    assert module.down_revision == EXPECTED_PARENT
    assert revisions[EXPECTED_REVISION] == EXPECTED_PARENT
    assert heads == {EXPECTED_REVISION}


def test_migration_contains_complete_batch_three_schema():
    source = MIGRATION_PATH.read_text(encoding="utf-8")
    for token in {
        "fulfillment_customer_fields",
        "fulfillment_internal_notes",
        "fulfillment_delivery_tokens",
        "notification_outbox",
        "collection_phase",
        "customer_visible",
        "seller_visible",
        "action_due_at",
        "expires_at",
        "delivery_payload_expires_at",
        "failure_reason",
        "internal_note_count",
        "uq_notification_outbox_event_channel_recipient",
        "fk_fulfillment_customer_fields_job_order_item_store",
        "fk_fulfillment_delivery_tokens_order_store",
    }:
        assert token in source


def test_models_and_migration_agree_on_security_constraints():
    names = model_constraint_names(
        ProductOrderField.__table__,
        FulfillmentJob.__table__,
        FulfillmentCustomerField.__table__,
        FulfillmentInternalNote.__table__,
        FulfillmentDeliveryToken.__table__,
        NotificationOutbox.__table__,
    )
    source = MIGRATION_PATH.read_text(encoding="utf-8")
    for name in {
        "ck_product_order_fields_collection_phase_valid",
        "ck_product_order_fields_visibility_valid",
        "ck_fulfillment_jobs_internal_note_count_non_negative",
        "ck_fulfillment_customer_fields_value_shape",
        "ck_fulfillment_internal_notes_key_version_positive",
        "ck_fulfillment_delivery_tokens_hash_format",
        "ck_notification_outbox_status_valid",
        "uq_notification_outbox_event_channel_recipient",
    }:
        assert name in names
        assert name in source


def test_downgrade_removes_only_batch_three_objects_and_columns():
    source = MIGRATION_PATH.read_text(encoding="utf-8")
    downgrade = source.split("def downgrade() -> None:", 1)[1]
    for table in {
        "notification_outbox",
        "fulfillment_delivery_tokens",
        "fulfillment_internal_notes",
        "fulfillment_customer_fields",
    }:
        assert f'op.drop_table("{table}")' in downgrade
    assert 'op.drop_table("fulfillment_jobs")' not in downgrade
    assert 'op.drop_table("transactions")' not in downgrade
    assert 'op.drop_column("orders", "payment_status")' not in downgrade


def test_core_fulfillment_remains_provider_neutral_and_not_product_named():
    paths = [
        ROOT / "app" / "models" / "fulfillment_operations.py",
        ROOT / "app" / "services" / "fulfillment.py",
        ROOT / "app" / "services" / "fulfillment_operations.py",
        ROOT / "app" / "api" / "v1" / "fulfillment_operations.py",
    ]
    combined = "\n".join(path.read_text(encoding="utf-8") for path in paths).lower()
    for product_name in {
        "apple music",
        "youtube premium",
        "netflix",
        "amazon prime",
        "wassce",
        "bece",
        "spotify",
        "telegram",
        "whatsapp",
    }:
        assert product_name not in combined


def test_batch_three_routes_are_narrowly_scoped_and_not_slug_authorized():
    source = (ROOT / "app" / "api" / "v1" / "fulfillment_operations.py").read_text()
    for route in {
        "/fulfillment/queue",
        "/operations",
        "/inventory/assign",
        "/customer-information/request",
        "/customer-information",
        "/delivery/status",
        "/notifications/{notification_id}/retry",
        "/fulfillment/alerts",
    }:
        assert route in source
    assert "require_store_owner" in source
    assert "store_slug" not in source


def test_migration_source_is_statically_parseable_and_has_upgrade_downgrade():
    tree = ast.parse(MIGRATION_PATH.read_text(encoding="utf-8"), filename=str(MIGRATION_PATH))
    functions = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
    assert {"upgrade", "downgrade"} <= functions
