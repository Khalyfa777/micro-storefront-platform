import ast
import importlib.util
from pathlib import Path

from app.models import Order, Transaction


EXPECTED_REVISION = "5a7c9e1b3d6f"
EXPECTED_PARENT = "0b2c4d6e8f1a"
EXPECTED_BATCH_2_REVISION = "7c9e2a4d6f8b"
EXPECTED_GRAPH_HEAD = "9d1f3b5c7e2a"
VERSIONS_DIRECTORY = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
)
MIGRATION_PATH = (
    VERSIONS_DIRECTORY
    / (
        "5a7c9e1b3d6f_"
        "add_tg_paystack_payment_foundation.py"
    )
)


def load_migration_module():
    spec = importlib.util.spec_from_file_location(
        "tg_paystack_payment_foundation_migration",
        MIGRATION_PATH,
    )

    assert spec is not None
    assert spec.loader is not None

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def assignment_value(tree: ast.Module, name: str):
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue

        if any(
            isinstance(target, ast.Name)
            and target.id == name
            for target in targets
        ):
            return ast.literal_eval(node.value)

    raise AssertionError(f"Missing migration assignment: {name}")


def migration_graph():
    revisions = {}

    for path in VERSIONS_DIRECTORY.glob("*.py"):
        tree = ast.parse(
            path.read_text(encoding="utf-8-sig"),
            filename=str(path),
        )
        revision = assignment_value(tree, "revision")
        parent = assignment_value(tree, "down_revision")
        revisions[revision] = parent

    parents = {
        parent
        for value in revisions.values()
        for parent in (
            value
            if isinstance(value, tuple)
            else (value,)
        )
        if parent is not None
    }

    return revisions, set(revisions) - parents


def test_migration_has_exact_revision_and_parent():
    migration = load_migration_module()

    assert migration.revision == EXPECTED_REVISION
    assert migration.down_revision == EXPECTED_PARENT


def test_migration_graph_has_one_expected_head():
    revisions, heads = migration_graph()

    assert revisions[EXPECTED_REVISION] == EXPECTED_PARENT
    assert revisions[EXPECTED_BATCH_2_REVISION] == EXPECTED_REVISION
    assert revisions[EXPECTED_GRAPH_HEAD] == EXPECTED_BATCH_2_REVISION
    assert heads == {EXPECTED_GRAPH_HEAD}


def test_integrity_preflight_occurs_before_schema_mutation():
    source = MIGRATION_PATH.read_text(encoding="utf-8")
    upgrade_source = source.split(
        "def upgrade() -> None:",
        maxsplit=1,
    )[1].split(
        "def downgrade() -> None:",
        maxsplit=1,
    )[0]

    assert upgrade_source.index(
        "_assert_existing_payment_integrity()"
    ) < upgrade_source.index("op.add_column(")
    assert "transaction.store_id <> customer_order.store_id" in source
    assert "HAVING count(*) > 1" in source
    assert "UPDATE transactions" not in source
    assert "DELETE FROM transactions" not in source


def test_migration_contains_exact_database_guards():
    source = MIGRATION_PATH.read_text(encoding="utf-8")

    required_names = {
        "ck_orders_payment_status_valid",
        "ck_orders_fulfillment_status_valid",
        "uq_orders_id_store_id",
        "fk_transactions_order_store",
        "uq_transactions_provider_transaction_id",
        "uq_transactions_active_order_provider",
    }

    for name in required_names:
        assert name in source

    assert "status IN ('pending', 'success')" in source
    assert "provider_transaction_id IS NOT NULL" in source


def test_models_match_migration_constraints_and_indexes():
    order_constraint_names = {
        constraint.name
        for constraint in Order.__table__.constraints
    }
    transaction_constraint_names = {
        constraint.name
        for constraint in Transaction.__table__.constraints
    }
    transaction_index_names = {
        index.name
        for index in Transaction.__table__.indexes
    }

    assert {
        "ck_orders_payment_status_valid",
        "ck_orders_fulfillment_status_valid",
        "uq_orders_id_store_id",
    }.issubset(order_constraint_names)
    assert "fk_transactions_order_store" in (
        transaction_constraint_names
    )
    assert {
        "uq_transactions_provider_transaction_id",
        "uq_transactions_active_order_provider",
    }.issubset(transaction_index_names)


def test_downgrade_removes_only_batch_one_schema():
    source = MIGRATION_PATH.read_text(encoding="utf-8")
    downgrade_source = source.split(
        "def downgrade() -> None:",
        maxsplit=1,
    )[1]

    assert "drop_table" not in downgrade_source
    assert "drop_column(\"orders\", \"payment_status\")" in (
        downgrade_source
    )
    assert (
        "drop_column(\"transactions\", "
        "\"provider_transaction_id\")"
    ) in downgrade_source
