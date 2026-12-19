"""Downgrades permit empty history only while holding a database write lock."""

import importlib.util
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import OperationalError

from database.capability_migration_guard import require_empty_capability_history

pytestmark = pytest.mark.unit

VERSIONS = Path(__file__).resolve().parents[2] / "alembic" / "versions"
FILES = (
    "c4b1d7a930ef_risk_capability_storage.py",
    "d02c7e49b815_capability_revocation.py",
    "e31f92a7c5b4_unique_execution_intent.py",
)
COLUMNS = (
    "capability_digest",
    "capability_binding_digest",
    "capability_consumed_at",
    "capability_revoked_at",
    "capability_order_key",
)


def _modules():
    for index, filename in enumerate(FILES):
        spec = importlib.util.spec_from_file_location(f"test_migration_guard_{index}", VERSIONS / filename)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        yield module


@pytest.fixture
def migrated_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'risk.db'}", connect_args={"timeout": 0.2})
    modules = list(_modules())
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE risk_decisions (id INTEGER PRIMARY KEY, note TEXT)"))
        conn.execute(text("INSERT INTO risk_decisions (id, note) VALUES (1, 'legacy')"))
        with Operations.context(MigrationContext.configure(conn)):
            for module in modules:
                module.upgrade()
    yield engine, modules
    engine.dispose()


def test_empty_history_can_downgrade_and_reupgrade_without_losing_legacy_data(migrated_db):
    engine, modules = migrated_db
    with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        for module in reversed(modules):
            module.downgrade()
        assert {column["name"] for column in inspect(conn).get_columns("risk_decisions")} == {"id", "note"}
        assert conn.execute(text("SELECT note FROM risk_decisions WHERE id = 1")).scalar_one() == "legacy"
        for module in modules:
            module.upgrade()
        assert set(COLUMNS) <= {column["name"] for column in inspect(conn).get_columns("risk_decisions")}


@pytest.mark.parametrize("column", COLUMNS)
def test_any_capability_history_blocks_reservation_downgrade(migrated_db, column):
    engine, modules = migrated_db
    with engine.begin() as conn:
        # Column is selected from the fixed module-level list above.
        conn.execute(text(f"UPDATE risk_decisions SET {column} = 'present' WHERE id = 1"))
        with Operations.context(MigrationContext.configure(conn)), pytest.raises(RuntimeError, match="history exists"):
            modules[2].downgrade()
        assert column in {item["name"] for item in inspect(conn).get_columns("risk_decisions")}


@pytest.mark.parametrize("index,column", [(1, c) for c in COLUMNS[:4]] + [(0, c) for c in COLUMNS[:3]])
def test_each_older_migration_also_preserves_its_history(migrated_db, index, column):
    engine, modules = migrated_db
    with engine.begin() as conn:
        conn.execute(text(f"UPDATE risk_decisions SET {column} = 'present' WHERE id = 1"))
        with Operations.context(MigrationContext.configure(conn)), pytest.raises(RuntimeError, match="history exists"):
            modules[index].downgrade()


def test_sqlite_guard_blocks_concurrent_writer_until_transaction_ends(migrated_db):
    engine, _ = migrated_db
    with engine.connect() as first, ThreadPoolExecutor(max_workers=1) as executor:
        transaction = first.begin()
        require_empty_capability_history(first, COLUMNS)

        def write():
            with engine.begin() as second:
                second.execute(text("UPDATE risk_decisions SET capability_digest = 'issued' WHERE id = 1"))

        with pytest.raises(OperationalError, match="locked"):
            executor.submit(write).result(timeout=5)
        transaction.rollback()
        executor.submit(write).result(timeout=5)


def test_guard_rejects_unknown_dialects_and_untransactional_calls():
    with pytest.raises(RuntimeError, match="requires a transaction"):
        require_empty_capability_history(SimpleNamespace(in_transaction=lambda: False), COLUMNS)
    conn = SimpleNamespace(in_transaction=lambda: True, dialect=SimpleNamespace(name="mysql"))
    with pytest.raises(RuntimeError, match="unsupported capability downgrade database dialect"):
        require_empty_capability_history(conn, COLUMNS)


def test_guard_refuses_unknown_or_absent_history_columns(tmp_path):
    with pytest.raises(RuntimeError, match="unsupported capability history check"):
        require_empty_capability_history(None, ("capability_digest; DROP TABLE risk_decisions",))
    engine = create_engine(f"sqlite:///{tmp_path / 'missing.db'}")
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE risk_decisions (capability_digest TEXT)"))
            with pytest.raises(RuntimeError, match="missing history columns"):
                require_empty_capability_history(conn, COLUMNS)
    finally:
        engine.dispose()


def test_postgres_branch_requires_fresh_isolation_and_locks_before_read(monkeypatch):
    import database.capability_migration_guard as guard

    class Connection:
        dialect = SimpleNamespace(name="postgresql")

        def __init__(self, isolation):
            self.isolation = isolation
            self.statements = []

        def in_transaction(self):
            return True

        def get_isolation_level(self):
            return self.isolation

        def execute(self, statement):
            self.statements.append(str(statement))
            return SimpleNamespace(first=lambda: None)

    stale = Connection("REPEATABLE READ")
    with pytest.raises(RuntimeError, match="READ COMMITTED"):
        require_empty_capability_history(stale, COLUMNS)
    assert not stale.statements
    current = Connection("READ COMMITTED")
    monkeypatch.setattr(
        guard.sa, "inspect", lambda conn: SimpleNamespace(get_columns=lambda table: [{"name": c} for c in COLUMNS])
    )
    require_empty_capability_history(current, COLUMNS)
    assert current.statements[0] == "LOCK TABLE risk_decisions IN ACCESS EXCLUSIVE MODE"
    assert "SELECT 1 FROM risk_decisions WHERE" in current.statements[1]


def test_empty_downgrade_preserves_legacy_constraints(tmp_path):
    from sqlalchemy.exc import IntegrityError

    engine = create_engine(f"sqlite:///{tmp_path / 'constraints.db'}")
    modules = list(_modules())
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE TABLE risk_decisions (id INTEGER PRIMARY KEY, decision_id TEXT UNIQUE, "
                    "decision TEXT NOT NULL CONSTRAINT ck_decision CHECK (decision IN ('approved', 'rejected')))"
                )
            )
            conn.execute(text("INSERT INTO risk_decisions VALUES (1, 'one', 'approved')"))
            with Operations.context(MigrationContext.configure(conn)):
                for module in modules:
                    module.upgrade()
                for module in reversed(modules):
                    module.downgrade()
            assert any(item["name"] == "ck_decision" for item in inspect(conn).get_check_constraints("risk_decisions"))
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(text("INSERT INTO risk_decisions VALUES (2, 'one', 'approved')"))
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(text("INSERT INTO risk_decisions VALUES (2, 'two', 'invalid')"))
    finally:
        engine.dispose()
