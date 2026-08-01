from importlib.util import (
    module_from_spec,
    spec_from_file_location,
)
from pathlib import Path


MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / (
        "0b2c4d6e8f1a_"
        "add_seller_onboarding_settings.py"
    )
)


def load_migration():
    spec = spec_from_file_location(
        "seller_onboarding_settings_migration",
        MIGRATION_PATH,
    )

    assert spec is not None
    assert spec.loader is not None

    module = module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


class FakeOp:
    def __init__(self):
        self.created_tables = []
        self.created_indexes = []
        self.executed = []
        self.dropped_indexes = []
        self.dropped_tables = []

    def create_table(self, name, *items):
        self.created_tables.append(
            (name, items)
        )

    def execute(self, statement):
        self.executed.append(
            " ".join(str(statement).split())
        )

    def create_index(
        self,
        name,
        table_name,
        columns,
        unique=False,
    ):
        self.created_indexes.append(
            (
                name,
                table_name,
                tuple(columns),
                unique,
            )
        )

    def drop_index(
        self,
        name,
        table_name=None,
    ):
        self.dropped_indexes.append(
            (name, table_name)
        )

    def drop_table(self, name):
        self.dropped_tables.append(name)


def test_migration_chain_targets_current_head():
    migration = load_migration()

    assert migration.revision == "0b2c4d6e8f1a"
    assert (
        migration.down_revision
        == "f0a2b4d6e8c1"
    )


def test_upgrade_creates_and_seeds_singleton():
    migration = load_migration()
    fake_op = FakeOp()
    migration.op = fake_op

    migration.upgrade()

    assert [
        name
        for name, _ in fake_op.created_tables
    ] == [
        "seller_onboarding_settings",
        "seller_onboarding_settings_events",
    ]

    assert any(
        (
            "INSERT INTO "
            "seller_onboarding_settings"
        )
        in statement
        and "VALUES (1, true, 14)"
        in statement
        for statement in fake_op.executed
    )

    assert fake_op.created_indexes == [
        (
            (
                "ix_seller_onboarding_settings_"
                "events_created_at_id"
            ),
            (
                "seller_onboarding_settings_"
                "events"
            ),
            ("created_at", "id"),
            False,
        )
    ]


def test_downgrade_removes_event_table_first():
    migration = load_migration()
    fake_op = FakeOp()
    migration.op = fake_op

    migration.downgrade()

    assert fake_op.dropped_indexes == [
        (
            (
                "ix_seller_onboarding_settings_"
                "events_created_at_id"
            ),
            (
                "seller_onboarding_settings_"
                "events"
            ),
        )
    ]
    assert fake_op.dropped_tables == [
        "seller_onboarding_settings_events",
        "seller_onboarding_settings",
    ]
