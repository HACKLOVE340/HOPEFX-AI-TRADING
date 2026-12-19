"""A future durable decision capability must be consumed atomically.

This tests the storage primitive, not a live execution authorization path.
"""

from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, update
from sqlalchemy.orm import sessionmaker

from database.models import RiskDecision
from finance.risk_decision import RiskDecisionService

pytestmark = pytest.mark.unit


@pytest.fixture
def storage(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'risk.db'}", connect_args={"timeout": 10})
    RiskDecision.__table__.create(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    service = RiskDecisionService(session_factory=sessions)
    yield service, sessions
    engine.dispose()


def decision(service, **overrides):
    args = dict(
        account_id="acct",
        order_id="order-1",
        decision="approved",
        policy_version="v1",
        symbol="XAU_USD",
        side="BUY",
        quantity=1.0,
        decision_ttl_minutes=5,
    )
    args.update(overrides)
    return service.record_decision(**args)["decision_id"]


def consume(service, decision_id, token, **changes):
    bound = dict(account_id="acct", order_id="order-1", symbol="XAU_USD", side="BUY", quantity=1.0)
    bound.update(changes)
    return service._consume_execution_capability(decision_id, token, **bound)


def test_secret_is_stored_as_digest_and_consumed_once_after_restart(storage):
    service, sessions = storage
    key = decision(service)
    token = service._issue_execution_capability(key)
    assert isinstance(token, str) and len(token) >= 40
    with sessions() as session:
        row = session.query(RiskDecision).filter_by(decision_id=key).one()
        assert row.capability_digest and token not in row.capability_digest
        assert row.capability_consumed_at is None
    fresh_service = RiskDecisionService(session_factory=sessions)
    assert consume(fresh_service, key, token) is True
    assert consume(service, key, token) is False
    assert service._issue_execution_capability(key) is None


@pytest.mark.parametrize(
    "change",
    [
        dict(account_id="other"),
        dict(order_id="other"),
        dict(symbol="XAUUSD"),
        dict(side="SELL"),
        dict(quantity=2),
        dict(quantity=Decimal("1.0000000000000000001")),
    ],
)
def test_forged_or_mismatched_capability_never_consumes(storage, change):
    service, _ = storage
    key = decision(service)
    token = service._issue_execution_capability(key)
    assert consume(service, key, "forged") is False
    assert consume(service, key, token, **change) is False
    assert consume(service, key, token) is True


@pytest.mark.parametrize(
    "overrides",
    [
        dict(decision="rejected"),
        dict(order_id=None),
        dict(account_id=""),
        dict(symbol=None),
        dict(side=None),
        dict(quantity=None),
        dict(decision_ttl_minutes=0),
    ],
)
def test_unsafe_or_unbound_decision_cannot_receive_a_capability(storage, overrides):
    service, _ = storage
    key = decision(service, **overrides)
    assert service._issue_execution_capability(key) is None


def test_revoked_or_expired_decision_cannot_be_consumed(storage):
    service, sessions = storage
    key = decision(service)
    token = service._issue_execution_capability(key)
    with sessions.begin() as session:
        session.execute(update(RiskDecision).where(RiskDecision.decision_id == key).values(decision="suspended"))
    assert consume(service, key, token) is False
    key2 = decision(service)
    token2 = service._issue_execution_capability(key2)
    with sessions.begin() as session:
        session.execute(
            update(RiskDecision)
            .where(RiskDecision.decision_id == key2)
            .values(decision_expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
    assert consume(service, key2, token2) is False


def test_concurrent_workers_can_consume_only_once(storage):
    service, sessions = storage
    key = decision(service)
    token = service._issue_execution_capability(key)
    with ThreadPoolExecutor(max_workers=12) as pool:
        outcomes = list(
            pool.map(lambda _: consume(RiskDecisionService(session_factory=sessions), key, token), range(24))
        )
    assert outcomes.count(True) == 1
    assert outcomes.count(False) == 23


@pytest.mark.parametrize(
    "change",
    [
        dict(account_id="other"),
        dict(symbol="EUR_USD"),
        dict(quantity=2.0),
        dict(policy_version="v2"),
        dict(inputs_json='{"changed":true}'),
        dict(order_id="order-2"),
    ],
)
def test_a_mutated_decision_cannot_rebind_an_issued_token(storage, change):
    service, sessions = storage
    key = decision(service)
    token = service._issue_execution_capability(key)
    with sessions.begin() as session:
        session.execute(update(RiskDecision).where(RiskDecision.decision_id == key).values(**change))
    candidate = {k: v for k, v in change.items() if k in {"account_id", "symbol", "quantity", "order_id"}}
    assert consume(service, key, token, **candidate) is False


def test_schema_upgrade_preserves_legacy_rows_and_is_create_all_tolerant(tmp_path):
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect, text

    path = Path(__file__).resolve().parents[2] / "alembic/versions/c4b1d7a930ef_risk_capability_storage.py"
    spec = importlib.util.spec_from_file_location("risk_capability_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine(f"sqlite:///{tmp_path / 'migration.db'}")
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE risk_decisions (id INTEGER PRIMARY KEY, decision_id TEXT)"))
            conn.execute(text("INSERT INTO risk_decisions (id, decision_id) VALUES (1, 'legacy')"))
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                migration.upgrade()
            assert {"capability_digest", "capability_binding_digest", "capability_consumed_at"} <= {
                col["name"] for col in inspect(conn).get_columns("risk_decisions")
            }
            row = conn.execute(
                text(
                    "SELECT decision_id, capability_digest, capability_binding_digest, capability_consumed_at FROM risk_decisions"
                )
            ).one()
            assert tuple(row) == ("legacy", None, None, None)
    finally:
        engine.dispose()


def _consume_in_process(args):
    database_url, key, token = args
    engine = create_engine(database_url, connect_args={"timeout": 10})
    try:
        return consume(RiskDecisionService(session_factory=sessionmaker(bind=engine)), key, token)
    finally:
        engine.dispose()


def test_separate_processes_can_consume_only_once(storage):
    service, sessions = storage
    key = decision(service)
    token = service._issue_execution_capability(key)
    url = str(sessions.kw["bind"].url)
    with ProcessPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(_consume_in_process, [(url, key, token)] * 8))
    assert outcomes.count(True) == 1
    assert outcomes.count(False) == 7


def test_competing_issuers_return_only_one_capability(storage):
    service, sessions = storage
    key = decision(service)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(
            pool.map(
                lambda _: RiskDecisionService(session_factory=sessions)._issue_execution_capability(key), range(16)
            )
        )
    tokens = [item for item in results if item is not None]
    assert len(tokens) == 1
    assert consume(service, key, tokens[0]) is True


def test_old_schema_refuses_reads_until_migrated_without_losing_decision(tmp_path):
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import text

    from finance.risk_decision import RiskDecisionStoreUnreadable

    url = f"sqlite:///{tmp_path / 'old-schema.db'}"
    engine = create_engine(url)
    RiskDecision.__table__.create(engine)
    service = RiskDecisionService(session_factory=sessionmaker(bind=engine))
    key = decision(service)
    migration_path = Path(__file__).resolve().parents[2] / "alembic/versions/c4b1d7a930ef_risk_capability_storage.py"
    spec = importlib.util.spec_from_file_location("capability_upgrade", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    revocation_path = migration_path.with_name("d02c7e49b815_capability_revocation.py")
    revocation_spec = importlib.util.spec_from_file_location("revocation_upgrade", revocation_path)
    revocation_migration = importlib.util.module_from_spec(revocation_spec)
    revocation_spec.loader.exec_module(revocation_migration)
    try:
        with engine.begin() as conn:
            for column in (
                "capability_digest",
                "capability_binding_digest",
                "capability_consumed_at",
                "capability_revoked_at",
            ):
                conn.execute(text(f"ALTER TABLE risk_decisions DROP COLUMN {column}"))
        with pytest.raises(RiskDecisionStoreUnreadable):
            service.get_decision(key)
        with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            revocation_migration.upgrade()
        assert service.get_decision(key)["account_id"] == "acct"
        assert service.is_decision_valid(key) is True
        assert service._issue_execution_capability(key) is not None
    finally:
        engine.dispose()


def test_change_between_read_and_consume_cannot_authorize_old_snapshot(storage, monkeypatch):
    service, sessions = storage
    key = decision(service)
    token = service._issue_execution_capability(key)
    original_read = service._read

    def read_then_change(decision_id):
        result = original_read(decision_id)
        with sessions.begin() as session:
            session.execute(update(RiskDecision).where(RiskDecision.decision_id == key).values(policy_version="v2"))
        return result

    monkeypatch.setattr(service, "_read", read_then_change)
    assert consume(service, key, token) is False


def test_store_failure_never_reports_success(storage, monkeypatch):
    service, _ = storage
    key = decision(service)
    token = service._issue_execution_capability(key)

    def unreachable():
        raise OSError("database offline")

    monkeypatch.setattr(service, "_session", unreachable)
    from finance.risk_decision import RiskDecisionStoreUnreadable

    with pytest.raises(RiskDecisionStoreUnreadable):
        consume(service, key, token)


def test_subsecond_expiry_never_issues_or_consumes_after_deadline(tmp_path):
    from sqlalchemy import event

    clock = ["2030-01-01 12:00:00"]
    engine = create_engine(f"sqlite:///{tmp_path / 'clock.db'}")

    @event.listens_for(engine, "connect")
    def fixed_db_clock(connection, _):
        connection.create_function("current_timestamp", 0, lambda: clock[0])

    RiskDecision.__table__.create(engine)
    sessions = sessionmaker(bind=engine)
    service = RiskDecisionService(session_factory=sessions)
    try:
        expired = decision(service)
        with sessions.begin() as session:
            session.execute(
                update(RiskDecision)
                .where(RiskDecision.decision_id == expired)
                .values(decision_expires_at=datetime(2030, 1, 1, 12, 0, 0, 100000, tzinfo=UTC))
            )
        # Simulated actual time is 12:00:00.900; SQLite CURRENT_TIMESTAMP
        # truncates it to 12:00:00.  A conservative test must refuse.
        assert service._issue_execution_capability(expired) is None

        clock[0] = "2030-01-01 11:59:58"
        key = decision(service)
        with sessions.begin() as session:
            session.execute(
                update(RiskDecision)
                .where(RiskDecision.decision_id == key)
                .values(decision_expires_at=datetime(2030, 1, 1, 12, 0, 0, 100000, tzinfo=UTC))
            )
        token = service._issue_execution_capability(key)
        assert token is not None
        clock[0] = "2030-01-01 12:00:00"
        assert consume(service, key, token) is False
    finally:
        engine.dispose()


def test_only_reviewed_dialects_have_a_deadline_clock():
    from types import SimpleNamespace

    from sqlalchemy.dialects import postgresql, sqlite

    from finance.risk_decision import RiskDecisionError, _capability_deadline_clock

    def session_for(name):
        return SimpleNamespace(get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name=name)))

    sqlite_clock = str(_capability_deadline_clock(session_for("sqlite")).compile(dialect=sqlite.dialect()))
    pg_clock = str(_capability_deadline_clock(session_for("postgresql")).compile(dialect=postgresql.dialect()))
    assert "CURRENT_TIMESTAMP" in sqlite_clock
    assert "clock_timestamp()" in pg_clock
    with pytest.raises(RiskDecisionError, match="unsupported capability database dialect"):
        _capability_deadline_clock(session_for("mysql"))


def test_suspension_permanently_invalidates_previously_issued_capability(storage):
    service, sessions = storage
    key = decision(service)
    token = service._issue_execution_capability(key)
    assert service._suspend_decision_and_capability(key) is True
    assert service.is_decision_valid(key) is False
    assert consume(service, key, token) is False
    assert service._suspend_decision_and_capability(key) is False
    # An accidental restoration of the approved value cannot resurrect the
    # capability or allow a replacement for this same decision.
    with sessions.begin() as session:
        session.execute(update(RiskDecision).where(RiskDecision.decision_id == key).values(decision="approved"))
    assert consume(service, key, token) is False
    assert service.is_decision_valid(key) is False
    assert service._issue_execution_capability(key) is None


def test_suspension_before_issuance_prevents_later_issue_even_after_restore(storage):
    service, sessions = storage
    key = decision(service)
    assert service._suspend_decision_and_capability(key) is True
    with sessions.begin() as session:
        session.execute(update(RiskDecision).where(RiskDecision.decision_id == key).values(decision="approved"))
    assert service._issue_execution_capability(key) is None


def test_suspension_unknown_and_invalid_decisions_fail_closed(storage):
    service, _ = storage
    rejected = decision(service, decision="rejected")
    assert service._suspend_decision_and_capability(rejected) is False
    assert service._suspend_decision_and_capability("unknown") is False
    assert service._suspend_decision_and_capability("") is False


def test_suspension_after_consumption_blocks_decision_and_reissue(storage):
    service, _ = storage
    key = decision(service)
    token = service._issue_execution_capability(key)
    assert consume(service, key, token) is True
    assert service._suspend_decision_and_capability(key) is True
    assert service.is_decision_valid(key) is False
    assert service._issue_execution_capability(key) is None


def test_revocation_migration_retains_capability_data_and_forbids_downgrade(tmp_path):
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect, text

    path = Path(__file__).resolve().parents[2] / "alembic/versions/d02c7e49b815_capability_revocation.py"
    spec = importlib.util.spec_from_file_location("capability_revocation_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine(f"sqlite:///{tmp_path / 'revocation-migration.db'}")
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE TABLE risk_decisions (id INTEGER PRIMARY KEY, capability_digest TEXT, "
                    "capability_binding_digest TEXT, capability_consumed_at DATETIME)"
                )
            )
            conn.execute(text("INSERT INTO risk_decisions (id, capability_digest) VALUES (1, 'existing-digest')"))
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                migration.upgrade()
                with pytest.raises(RuntimeError, match="capability history exists"):
                    migration.downgrade()
            assert "capability_revoked_at" in {col["name"] for col in inspect(conn).get_columns("risk_decisions")}
            row = conn.execute(text("SELECT capability_digest, capability_revoked_at FROM risk_decisions")).one()
            assert tuple(row) == ("existing-digest", None)
    finally:
        engine.dispose()


def test_concurrent_suspension_and_consumption_leave_revoked_state(storage):
    from threading import Barrier

    service, sessions = storage
    key = decision(service)
    token = service._issue_execution_capability(key)
    barrier = Barrier(9)

    def competitor(index):
        worker = RiskDecisionService(session_factory=sessions)
        barrier.wait(timeout=10)
        return worker._suspend_decision_and_capability(key) if index == 0 else consume(worker, key, token)

    with ThreadPoolExecutor(max_workers=9) as pool:
        results = list(pool.map(competitor, range(9)))
    assert results[0] is True
    # A consume may win the database race before suspension commits, but not
    # more than once. Suspension is not a retroactive cancellation.
    assert sum(results[1:]) <= 1
    assert consume(service, key, token) is False
    assert service.is_decision_valid(key) is False
    with sessions() as session:
        record = session.query(RiskDecision).filter_by(decision_id=key).one()
        assert record.decision == "suspended"
        assert record.capability_revoked_at is not None


def test_suspension_store_failure_is_not_reported_as_success(storage, monkeypatch):
    from finance.risk_decision import RiskDecisionError

    service, sessions = storage
    key = decision(service)
    token = service._issue_execution_capability(key)

    class FailingSession:
        def execute(self, statement):
            raise OSError("store unavailable")

        def rollback(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(service, "_session", lambda: FailingSession())
    with pytest.raises(RiskDecisionError, match="suspension failed"):
        service._suspend_decision_and_capability(key)
    # The failure means revocation is unknown, not that it occurred.
    assert consume(RiskDecisionService(session_factory=sessions), key, token) is True


def test_concurrent_suspension_and_issuance_never_leave_a_usable_token(storage):
    from threading import Barrier

    service, sessions = storage
    key = decision(service)
    barrier = Barrier(2)

    def issue():
        barrier.wait(timeout=10)
        return RiskDecisionService(session_factory=sessions)._issue_execution_capability(key)

    def suspend():
        barrier.wait(timeout=10)
        return RiskDecisionService(session_factory=sessions)._suspend_decision_and_capability(key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        issued = pool.submit(issue)
        suspended = pool.submit(suspend)
        token = issued.result()
        assert suspended.result() is True
    if token is not None:
        assert consume(service, key, token) is False
    assert service._issue_execution_capability(key) is None
    assert service.is_decision_valid(key) is False


def test_revocation_is_seen_by_a_fresh_process(storage):
    service, sessions = storage
    key = decision(service)
    token = service._issue_execution_capability(key)
    assert service._suspend_decision_and_capability(key) is True
    url = str(sessions.kw["bind"].url)
    with ProcessPoolExecutor(max_workers=1) as pool:
        assert pool.submit(_consume_in_process, (url, key, token)).result(timeout=10) is False
