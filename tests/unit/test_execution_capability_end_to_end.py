"""Risk-approved, durable single-use capabilities for the direct paper path."""

import asyncio
import time
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from brokers.paper_trading import PaperTradingBroker
from database.models import RiskDecision
from execution.engine import ExecutionEngine, ExecutionRequest, ExecutionStatus
from execution.paper_authorization import paper_account_scope
from finance.execution_authorization import intent_from_request
from finance.risk_decision import RiskDecisionService
from finance.risk_enforcement import RiskEnforcementError, RiskEnforcementService

pytestmark = pytest.mark.unit


class Gate:
    def __init__(self, answer=True):
        self.answer = answer
        self.received = []

    def evaluate(self, order):
        self.received.append(order)
        return self.answer


@pytest.fixture
def setup(tmp_path, monkeypatch):
    import finance.risk_decision as module

    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    monkeypatch.setenv("PAPER_RAISE_ON_STALE", "false")
    db = create_engine(f"sqlite:///{tmp_path / 'decisions.db'}", connect_args={"timeout": 10})
    RiskDecision.__table__.create(db)
    service = RiskDecisionService(session_factory=sessionmaker(bind=db))
    monkeypatch.setattr(module, "risk_decision_service", service)
    paper = PaperTradingBroker({"slippage_model": "zero"}, user_id="alice")
    paper.connected = True
    paper.update_market_price("XAUUSD", 2000)
    engine = ExecutionEngine(paper, None)
    engine._running = True
    engine._write_ahead_intent = AsyncMock(return_value=None)
    engine._handle_fill_success = AsyncMock()
    gate = Gate()
    request = ExecutionRequest(
        symbol="XAUUSD",
        side="BUY",
        quantity=1,
        price=2000,
        account_id="alice",
        broker_account_scope=paper_account_scope(paper),
        request_id="order-1",
        strategy_id="strategy",
    )
    yield service, paper, engine, gate, request
    db.dispose()


def authorize(gate, request):
    return RiskEnforcementService(gatekeeper=gate).authorize_execution(intent_from_request(request))


@pytest.mark.asyncio
async def test_approved_order_reaches_paper_once_and_survives_service_restart(setup, monkeypatch):
    service, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    assert approved.approval_token not in repr(approved)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    assert approved.approval_token not in repr(request)
    assert gate.received == [intent_from_request(request)]
    import finance.risk_decision as module

    monkeypatch.setattr(module, "risk_decision_service", RiskDecisionService(session_factory=service._session_factory))
    report = await engine._submit_to_broker(request, time.monotonic())
    assert report.status in (ExecutionStatus.SUBMITTED, ExecutionStatus.FILLED)
    again = await engine._submit_to_broker(request, time.monotonic())
    assert again.status == ExecutionStatus.BLOCKED
    assert len(paper.orders) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "changes",
    [
        {"account_id": "bob"},
        {"request_id": "other"},
        {"symbol": "EURUSD"},
        {"side": "SELL"},
        {"quantity": 2},
        {"order_type": "LIMIT"},
        {"price": 2001},
        {"stop_price": 1900},
        {"stop_loss": 1900},
        {"take_profit": 2100},
        {"strategy_id": "other"},
        {"metadata": {"model_version": "other"}},
        {"approval_token": "forged"},
    ],
)
async def test_modified_order_or_forged_token_cannot_consume(setup, changes):
    _, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    result = await engine._submit_to_broker(replace(request, **changes), time.monotonic())
    assert result.status == ExecutionStatus.BLOCKED
    assert len(paper.orders) == 0
    assert (await engine._submit_to_broker(request, time.monotonic())).status in (
        ExecutionStatus.FILLED,
        ExecutionStatus.SUBMITTED,
    )


@pytest.mark.asyncio
async def test_competing_submissions_only_send_one(setup):
    _, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    reports = await asyncio.gather(
        *(engine._submit_to_broker(request, time.monotonic()) for _ in range(8)), return_exceptions=True
    )
    # With a shared Redis paper store, the consistency lock serializes losers.
    # Five authorization refusals can open the real broker breaker, so later
    # calls may be refused at the breaker instead of returning BLOCKED.
    accepted = [r for r in reports if not isinstance(r, BaseException)]
    refused = [r for r in reports if isinstance(r, BaseException)]
    assert all(isinstance(r, RuntimeError) and "circuit breaker OPEN" in str(r) for r in refused), reports
    assert sum(r.status in (ExecutionStatus.SUBMITTED, ExecutionStatus.FILLED) for r in accepted) == 1
    assert all(
        r.status in (ExecutionStatus.SUBMITTED, ExecutionStatus.FILLED, ExecutionStatus.BLOCKED) for r in accepted
    )
    assert len(paper.orders) == 1


@pytest.mark.asyncio
async def test_another_local_paper_ledger_cannot_spend_the_capability(setup, monkeypatch):
    _, original, engine, gate, request = setup
    # Force genuinely separate in-memory ledgers even when CI has Redis.
    monkeypatch.setattr(original, "_redis_state", None)
    replacement = PaperTradingBroker({"slippage_model": "zero"}, user_id="alice")
    monkeypatch.setattr(replacement, "_redis_state", None)
    replacement.connected = True
    replacement.update_market_price("XAUUSD", 2000)
    request.broker_account_scope = paper_account_scope(original)
    assert original._redis_namespace == replacement._redis_namespace
    assert paper_account_scope(original) != paper_account_scope(replacement)
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    engine._broker = replacement
    denied = await engine._submit_to_broker(request, time.monotonic())
    assert denied.status == ExecutionStatus.BLOCKED
    assert not replacement.orders
    engine._broker = original
    accepted = await engine._submit_to_broker(request, time.monotonic())
    assert accepted.status in (ExecutionStatus.FILLED, ExecutionStatus.SUBMITTED)
    assert len(original.orders) == 1


def test_risk_denial_or_missing_full_gate_never_mints(setup):
    service, _, _, _, request = setup
    for gate in (None, Gate(False), Gate(1)):
        with pytest.raises(RiskEnforcementError):
            authorize(gate, request)
    with service._session() as session:
        assert session.query(RiskDecision).count() == 0


@pytest.mark.asyncio
async def test_wrong_paper_account_and_live_targets_fail_closed(setup):
    _, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    paper._user_id = "bob"
    assert (await engine._submit_to_broker(request, time.monotonic())).status == ExecutionStatus.BLOCKED
    engine._broker = object()
    assert (await engine._submit_to_broker(request, time.monotonic())).status == ExecutionStatus.BLOCKED


@pytest.mark.asyncio
async def test_real_execute_path_spends_capability_and_rejects_replay(setup, monkeypatch):
    from types import SimpleNamespace

    _, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    engine._kill_switch = SimpleNamespace(is_active=lambda: False)
    engine._enrich_price_from_data_layer = AsyncMock(side_effect=lambda req, _: req)
    engine._check_spread_spike = AsyncMock(return_value=None)
    engine._run_pre_trade_gate = AsyncMock(return_value=None)
    engine._check_self_trade = lambda req: None
    engine._check_margin = AsyncMock(return_value=None)
    engine._check_leverage = AsyncMock(return_value=None)
    engine._check_sharpe_circuit_breaker = AsyncMock(return_value=None)
    engine._journal = lambda: SimpleNamespace(mark_intent=lambda *args: None)
    first = await engine.execute(request)
    assert first.status in (ExecutionStatus.SUBMITTED, ExecutionStatus.FILLED)
    second = await engine.execute(request)
    assert second.status == ExecutionStatus.BLOCKED
    assert len(paper.orders) == 1


@pytest.mark.asyncio
async def test_legacy_secret_and_public_decision_id_cannot_mint_v1_authority(setup):
    service, paper, engine, _, request = setup
    record = service.record_decision(
        account_id="alice",
        order_id="order-1",
        decision="approved",
        policy_version="v1",
        symbol="XAUUSD",
        side="BUY",
        quantity=1,
        decision_ttl_minutes=2,
    )
    request.decision_id = record["decision_id"]
    request.approval_token = service._issue_execution_capability(request.decision_id)
    assert (await engine._submit_to_broker(request, time.monotonic())).status == ExecutionStatus.BLOCKED
    assert len(paper.orders) == 0


def test_rejected_or_mutating_gate_never_issue(setup):
    service, _, _, _, request = setup

    class MutatingGate:
        def evaluate(self, value):
            value["quantity"] = True
            return True

    for invalid in (RiskEnforcementService(gatekeeper=MutatingGate()), RiskEnforcementService(gatekeeper=Gate(False))):
        with pytest.raises(RiskEnforcementError):
            invalid.authorize_execution(intent_from_request(request))
    with service._session() as session:
        assert session.query(RiskDecision).count() == 0


@pytest.mark.asyncio
async def test_store_outage_refuses_before_send(setup, monkeypatch):
    service, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    monkeypatch.setattr(
        service, "_consume_execution_capability", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("offline"))
    )
    assert (await engine._submit_to_broker(request, time.monotonic())).status == ExecutionStatus.BLOCKED
    assert not paper.orders


@pytest.mark.asyncio
async def test_unverified_live_target_is_blocked_even_with_confirmation_and_enforcement(setup, monkeypatch):
    from unittest.mock import AsyncMock

    _, _, engine, _, request = setup
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    broker = type("Live", (), {})()
    broker.place_order = AsyncMock()
    engine._broker = broker
    engine._live_mode_confirmed = True
    result = await engine._submit_to_broker(request, time.monotonic())
    assert result.status == ExecutionStatus.BLOCKED
    assert "identity is not verified" in result.message
    broker.place_order.assert_not_awaited()


def _paper_send_in_process(args):
    import os
    import time

    import finance.risk_decision as module

    url, request = args
    os.environ["EXECUTION_REQUIRE_RISK_DECISION"] = "1"
    os.environ["PAPER_RAISE_ON_STALE"] = "false"
    db = create_engine(url, connect_args={"timeout": 10})
    module.risk_decision_service = RiskDecisionService(session_factory=sessionmaker(bind=db))
    paper = PaperTradingBroker({"slippage_model": "zero"}, user_id="alice")
    paper.connected = True
    paper.update_market_price("XAUUSD", 2000)
    engine = ExecutionEngine(paper, None)
    try:
        report = asyncio.run(engine._submit_to_broker(request, time.monotonic()))
        return report.status.value, len(paper.orders)
    finally:
        db.dispose()


@pytest.mark.asyncio
async def test_restart_and_concurrent_processes_send_at_most_once(setup):
    from concurrent.futures import ProcessPoolExecutor

    service, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    url = str(service._session_factory.kw["bind"].url)
    with ProcessPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_paper_send_in_process, [(url, request)] * 8))
    # Every process can load the same persisted paper snapshot from Redis, so
    # summing snapshot sizes counts the same order repeatedly. The reports
    # identify independently successful submissions; no snapshot may hold two.
    assert all(count in (0, 1) for _, count in results), results
    winners = sum(status in ("filled", "submitted") for status, _ in results)
    assert all(status in ("filled", "submitted", "blocked") for status, _ in results), results
    if paper._redis_state is None:
        # Separate worker-local ledgers are NOT the account that was approved.
        assert winners == 0, results
        original = await engine._submit_to_broker(request, time.monotonic())
        assert original.status in (ExecutionStatus.FILLED, ExecutionStatus.SUBMITTED)
        assert len(paper.orders) == 1
    else:
        assert winners == 1, results


@pytest.mark.asyncio
async def test_revocation_and_expiry_prevent_send(setup):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    service, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    assert service._suspend_decision_and_capability(request.decision_id)
    assert (await engine._submit_to_broker(request, time.monotonic())).status == ExecutionStatus.BLOCKED
    request.request_id = "order-2"
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    with service._session_factory.begin() as session:
        session.execute(
            update(RiskDecision)
            .where(RiskDecision.decision_id == request.decision_id)
            .values(decision_expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
    assert (await engine._submit_to_broker(request, time.monotonic())).status == ExecutionStatus.BLOCKED
    assert not paper.orders


@pytest.mark.asyncio
async def test_approved_paper_brackets_are_forwarded_not_silently_dropped(setup):
    _, paper, engine, gate, request = setup
    request.stop_loss = 1900
    request.take_profit = 2100
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    report = await engine._submit_to_broker(request, time.monotonic())
    assert report.status == ExecutionStatus.FILLED
    order = paper.orders[report.order_id]
    assert order.brackets_requested is True and order.brackets_applied is True
    assert paper.positions["XAUUSD"].stop_loss == 1900
    assert paper.positions["XAUUSD"].take_profit == 2100


def test_same_account_and_order_cannot_be_issued_twice_even_if_revoked(setup):
    service, _, _, gate, request = setup
    first = authorize(gate, request)
    with pytest.raises(RiskEnforcementError):
        authorize(gate, request)
    assert service._suspend_decision_and_capability(first.decision_id)
    with pytest.raises(RiskEnforcementError):
        authorize(gate, request)
    # A fresh explicit order identity can be considered independently.
    assert authorize(gate, replace(request, request_id="new-order")).approved


def test_concurrent_issuers_reserve_order_exactly_once(setup):
    from concurrent.futures import ThreadPoolExecutor

    _, _, _, gate, request = setup

    def issue(_):
        try:
            return authorize(gate, request)
        except RiskEnforcementError:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(issue, range(12)))
    assert sum(result is not None for result in results) == 1


@pytest.mark.asyncio
async def test_injected_policy_authorizes_execute_and_same_order_cannot_be_reissued(setup):
    from types import SimpleNamespace

    _, paper, engine, gate, request = setup
    engine._risk_authorizer = RiskEnforcementService(gatekeeper=gate)
    engine._kill_switch = SimpleNamespace(is_active=lambda: False)
    engine._enrich_price_from_data_layer = AsyncMock(side_effect=lambda req, _: req)
    engine._check_spread_spike = AsyncMock(return_value=None)
    engine._run_pre_trade_gate = AsyncMock(return_value=None)
    engine._check_self_trade = lambda req: None
    engine._check_margin = AsyncMock(return_value=None)
    engine._check_leverage = AsyncMock(return_value=None)
    engine._check_sharpe_circuit_breaker = AsyncMock(return_value=None)
    first = await engine.execute(request)
    assert first.status in (ExecutionStatus.SUBMITTED, ExecutionStatus.FILLED)
    assert not request.decision_id and not request.approval_token
    assert (await engine.execute(request)).status == ExecutionStatus.BLOCKED
    assert len(paper.orders) == 1


@pytest.mark.asyncio
async def test_injected_policy_cannot_auto_authorize_another_paper_account(setup):
    _, paper, engine, gate, request = setup
    engine._risk_authorizer = RiskEnforcementService(gatekeeper=gate)
    request.account_id = "bob"
    result = await engine._authorize_paper_request_if_configured(request, time.monotonic())
    assert result.status == ExecutionStatus.BLOCKED
    assert gate.received == []
    assert not paper.orders


@pytest.mark.asyncio
async def test_same_user_different_paper_namespace_cannot_consume(setup):
    _, _, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    other = PaperTradingBroker({"slippage_model": "zero"}, user_id="alice", namespace="other-account")
    other.connected = True
    engine._broker = other
    assert (await engine._submit_to_broker(request, time.monotonic())).status == ExecutionStatus.BLOCKED
    assert not other.orders


def test_pending_orders_with_brackets_are_not_authorized(setup):
    _, _, _, gate, request = setup
    with pytest.raises(ValueError, match="pending paper orders"):
        authorize(gate, replace(request, order_type="LIMIT", stop_loss=1900))
    assert gate.received == []


def test_order_reservation_migration_preserves_legacy_rows_and_enforces_uniqueness(tmp_path):
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect, text
    from sqlalchemy.exc import IntegrityError

    path = Path(__file__).resolve().parents[2] / "alembic/versions/e31f92a7c5b4_unique_execution_intent.py"
    spec = importlib.util.spec_from_file_location("order_key_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    db = create_engine(f"sqlite:///{tmp_path / 'migration.db'}")
    try:
        with db.begin() as conn:
            conn.execute(
                text(
                    "CREATE TABLE risk_decisions (id INTEGER PRIMARY KEY, decision_id TEXT, "
                    "capability_digest TEXT, capability_binding_digest TEXT, capability_consumed_at DATETIME, "
                    "capability_revoked_at DATETIME)"
                )
            )
            conn.execute(text("INSERT INTO risk_decisions (id, decision_id) VALUES (1, 'legacy')"))
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                migration.upgrade()
            assert "capability_order_key" in {col["name"] for col in inspect(conn).get_columns("risk_decisions")}
            assert conn.execute(text("SELECT decision_id, capability_order_key FROM risk_decisions")).one() == (
                "legacy",
                None,
            )
            conn.execute(text("INSERT INTO risk_decisions (id, capability_order_key) VALUES (2, 'key')"))
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(text("INSERT INTO risk_decisions (id, capability_order_key) VALUES (3, 'key')"))
            with Operations.context(MigrationContext.configure(conn)):
                with pytest.raises(RuntimeError, match="capability history exists"):
                    migration.downgrade()
    finally:
        db.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("mutation", ["namespace", "broker"])
async def test_account_change_after_consume_is_refused_at_send(setup, monkeypatch, mutation):
    service, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    consume = service._consume_execution_capability

    def change_after_consume(*args, **kwargs):
        result = consume(*args, **kwargs)
        if mutation == "namespace":
            paper._redis_namespace = "changed"
        else:
            engine._broker = object()
        return result

    monkeypatch.setattr(service, "_consume_execution_capability", change_after_consume)
    assert (await engine._submit_to_broker(request, time.monotonic())).status == ExecutionStatus.BLOCKED
    assert not paper.orders
    with service._session() as session:
        assert session.query(RiskDecision).filter_by(decision_id=request.decision_id).one().capability_consumed_at


@pytest.mark.asyncio
async def test_cancellation_during_consumption_can_still_send_but_cannot_replay(setup, monkeypatch):
    import threading

    service, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    consumed, release, finished, placed = (threading.Event() for _ in range(4))

    class TrackingOrders(dict):
        def __setitem__(self, key, value):
            super().__setitem__(key, value)
            placed.set()

    paper.orders = TrackingOrders()
    original = service._consume_execution_capability

    def pause_after_commit(*args, **kwargs):
        try:
            result = original(*args, **kwargs)
            consumed.set()
            assert release.wait(5)
            return result
        finally:
            finished.set()

    monkeypatch.setattr(service, "_consume_execution_capability", pause_after_commit)
    task = asyncio.create_task(engine._submit_to_broker(request, time.monotonic()))
    try:
        assert await asyncio.to_thread(consumed.wait, 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        release.set()
        assert await asyncio.to_thread(finished.wait, 5)
    assert await asyncio.to_thread(placed.wait, 5)
    monkeypatch.setattr(service, "_consume_execution_capability", original)
    assert len(paper.orders) == 1
    assert (await engine._submit_to_broker(request, time.monotonic())).status == ExecutionStatus.BLOCKED


def test_reservation_migration_does_not_trust_partial_unique_index(tmp_path):
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    path = Path(__file__).resolve().parents[2] / "alembic/versions/e31f92a7c5b4_unique_execution_intent.py"
    spec = importlib.util.spec_from_file_location("partial_index_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    db = create_engine(f"sqlite:///{tmp_path / 'partial.db'}")
    try:
        with db.begin() as conn:
            conn.execute(text("CREATE TABLE risk_decisions (id INTEGER PRIMARY KEY, capability_order_key TEXT)"))
            conn.execute(text("CREATE UNIQUE INDEX partial_key ON risk_decisions(capability_order_key) WHERE id < 0"))
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
            conn.execute(text("INSERT INTO risk_decisions VALUES (1, 'same')"))
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(text("INSERT INTO risk_decisions VALUES (2, 'same')"))
    finally:
        db.dispose()


def test_scope_rejects_a_paper_store_for_another_namespace(setup):
    import fakeredis

    from execution.redis_state import RedisStateStore

    _, paper, _, _, _ = setup
    paper._redis_state = RedisStateStore(fakeredis.FakeRedis(), namespace="other")
    with pytest.raises(ValueError, match="namespace does not match"):
        paper_account_scope(paper)
    paper._redis_state = RedisStateStore(fakeredis.FakeRedis(), namespace=paper._redis_namespace)
    assert paper_account_scope(paper).startswith("paper-")


@pytest.mark.asyncio
async def test_capability_submission_with_consistent_redis_paper_store(setup):
    import fakeredis

    from execution.redis_state import RedisStateStore

    _, paper, engine, gate, request = setup
    paper._redis_state = RedisStateStore(fakeredis.FakeRedis(), namespace=paper._redis_namespace, state_ttl=None)
    request.broker_account_scope = paper_account_scope(paper)
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    report = await engine._submit_to_broker(request, time.monotonic())
    assert report.status in (ExecutionStatus.SUBMITTED, ExecutionStatus.FILLED)
    assert len(paper.orders) == 1
    assert (await engine._submit_to_broker(request, time.monotonic())).status == ExecutionStatus.BLOCKED


@pytest.mark.asyncio
async def test_cancelled_public_submission_latches_for_reconciliation(setup, monkeypatch):
    import threading

    service, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    consumed, release, finished, placed = (threading.Event() for _ in range(4))

    class TrackingOrders(dict):
        def __setitem__(self, key, value):
            super().__setitem__(key, value)
            placed.set()

    paper.orders = TrackingOrders()
    original = service._consume_execution_capability

    def pause_after_commit(*args, **kwargs):
        try:
            result = original(*args, **kwargs)
            consumed.set()
            assert release.wait(5)
            return result
        finally:
            finished.set()

    monkeypatch.setattr(service, "_consume_execution_capability", pause_after_commit)
    task = asyncio.create_task(engine._submit_and_process(request, time.monotonic()))
    try:
        assert await asyncio.to_thread(consumed.wait, 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert engine._submission_unknown["request_id"] == request.request_id
        assert "cancelled" in engine._submission_unknown["reason"]
        assert not engine.clear_submission_unknown(request.request_id, operator="ops", reason="not found yet")
        # A subsequent latch must not erase the possible worker continuation.
        engine._latch_submission_unknown(request, "second observation")
        assert not engine.clear_submission_unknown(request.request_id, operator="ops", reason="still not safe")
    finally:
        release.set()
        assert await asyncio.to_thread(finished.wait, 5)
    assert await asyncio.to_thread(placed.wait, 5)
    assert len(paper.orders) == 1
    # The engine does not track worker completion and must not guess it.
    assert not engine.clear_submission_unknown(request.request_id, operator="ops", reason="worker signaled")
    reason = await engine._check_pre_submission_guards(request, time.monotonic())
    assert reason is not None
    assert "SUBMISSION_UNKNOWN" in reason.message


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["revoked", "expired"])
async def test_revocation_or_expiry_while_waiting_for_breaker_prevents_send(setup, monkeypatch, change):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    import resilience.service_circuit_breakers as breaker_module

    service, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    entered, resume = asyncio.Event(), asyncio.Event()

    class DelayedBreaker:
        async def call(self, fn):
            entered.set()
            await resume.wait()
            return await fn()

    monkeypatch.setattr(breaker_module, "broker_breaker", DelayedBreaker())
    task = asyncio.create_task(engine._submit_to_broker(request, time.monotonic()))
    try:
        await asyncio.wait_for(entered.wait(), 5)
        if change == "revoked":
            assert service._suspend_decision_and_capability(request.decision_id)
        else:
            with service._session_factory.begin() as session:
                session.execute(
                    update(RiskDecision)
                    .where(RiskDecision.decision_id == request.decision_id)
                    .values(decision_expires_at=datetime.now(UTC) - timedelta(seconds=1))
                )
    finally:
        resume.set()
    result = await task
    assert result.status == ExecutionStatus.BLOCKED
    assert not paper.orders


@pytest.mark.asyncio
async def test_open_broker_breaker_does_not_consume_paper_capability(setup, monkeypatch):
    import resilience.service_circuit_breakers as breaker_module

    service, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token

    class OpenBreaker:
        async def call(self, fn):
            raise breaker_module.CircuitBreakerOpenError("open")

    monkeypatch.setattr(breaker_module, "broker_breaker", OpenBreaker())
    with pytest.raises(RuntimeError, match="circuit breaker OPEN"):
        await engine._submit_to_broker(request, time.monotonic())
    with service._session() as session:
        assert (
            session.query(RiskDecision).filter_by(decision_id=request.decision_id).one().capability_consumed_at is None
        )
    assert not paper.orders


@pytest.mark.asyncio
async def test_multiple_inflight_unknowns_each_require_reconciliation(setup):
    _, _, engine, _, first = setup
    second = replace(first, request_id="order-2")
    engine._latch_submission_unknown(first, "first may have been sent")
    engine._latch_submission_unknown(second, "second may have been sent")
    assert engine.clear_submission_unknown(first.request_id, operator="ops", reason="first reconciled")
    assert engine.submission_unknown["request_id"] == second.request_id
    blocked = await engine._check_pre_submission_guards(first, time.monotonic())
    assert blocked is not None and "SUBMISSION_UNKNOWN" in blocked.message
    assert engine.clear_submission_unknown(second.request_id, operator="ops", reason="second reconciled")
    assert engine.submission_unknown is None


@pytest.mark.asyncio
async def test_risk_refusal_is_not_counted_as_broker_success(setup, monkeypatch):
    import resilience.service_circuit_breakers as breaker_module

    _, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, "forged"

    class CountingBreaker:
        failures = 0

        async def call(self, fn):
            try:
                return await fn()
            except Exception:
                self.failures += 1
                raise

    breaker = CountingBreaker()
    monkeypatch.setattr(breaker_module, "broker_breaker", breaker)
    assert (await engine._submit_to_broker(request, time.monotonic())).status == ExecutionStatus.BLOCKED
    assert breaker.failures == 1
    assert not paper.orders


@pytest.mark.asyncio
async def test_broker_timeout_latches_even_if_worker_later_sends(setup, monkeypatch):
    import threading

    import resilience.service_circuit_breakers as breaker_module

    service, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    consumed, release, placed = (threading.Event() for _ in range(3))
    original = service._consume_execution_capability

    class TrackingOrders(dict):
        def __setitem__(self, key, value):
            super().__setitem__(key, value)
            placed.set()

    class TimeoutBreaker:
        async def call(self, fn):
            return await asyncio.wait_for(fn(), timeout=0.5)

    def wait_after_consume(*args, **kwargs):
        result = original(*args, **kwargs)
        consumed.set()
        assert release.wait(5)
        return result

    paper.orders = TrackingOrders()
    monkeypatch.setattr(service, "_consume_execution_capability", wait_after_consume)
    monkeypatch.setattr(breaker_module, "broker_breaker", TimeoutBreaker())
    task = asyncio.create_task(engine._submit_and_process(request, time.monotonic()))
    try:
        assert await asyncio.to_thread(consumed.wait, 5)
        report = await task
        assert report.status == ExecutionStatus.UNKNOWN
        assert engine.submission_unknown["request_id"] == request.request_id
        assert not engine.clear_submission_unknown(request.request_id, operator="ops", reason="not found yet")
    finally:
        release.set()
    assert await asyncio.to_thread(placed.wait, 5)
    assert len(paper.orders) == 1


@pytest.mark.asyncio
async def test_cancellation_during_post_fill_latches_successful_broker_effect(setup):
    _, paper, engine, gate, request = setup
    approved = authorize(gate, request)
    request.decision_id, request.approval_token = approved.decision_id, approved.approval_token
    post_fill = asyncio.Event()

    async def paused_post_fill(*args):
        post_fill.set()
        await asyncio.Event().wait()

    engine._handle_fill_success = paused_post_fill
    task = asyncio.create_task(engine._submit_and_process(request, time.monotonic()))
    await asyncio.wait_for(post_fill.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(paper.orders) == 1
    assert engine.submission_unknown["request_id"] == request.request_id


@pytest.mark.asyncio
async def test_async_full_intent_policy_authorizes_real_paper_execution(setup):
    from types import SimpleNamespace

    _, paper, engine, _, request = setup

    class AsyncFullIntentGate:
        received = None

        async def evaluate(self, order):
            await asyncio.sleep(0)
            self.received = order
            return True

    gate = AsyncFullIntentGate()
    engine._risk_authorizer = RiskEnforcementService(gatekeeper=gate)
    engine._kill_switch = SimpleNamespace(is_active=lambda: False)
    engine._enrich_price_from_data_layer = AsyncMock(side_effect=lambda req, _: req)
    engine._check_spread_spike = AsyncMock(return_value=None)
    engine._run_pre_trade_gate = AsyncMock(return_value=None)
    engine._check_self_trade = lambda req: None
    engine._check_margin = AsyncMock(return_value=None)
    engine._check_leverage = AsyncMock(return_value=None)
    engine._check_sharpe_circuit_breaker = AsyncMock(return_value=None)
    report = await engine.execute(request)
    assert report.status in (ExecutionStatus.SUBMITTED, ExecutionStatus.FILLED)
    assert gate.received == intent_from_request(request)
    assert len(paper.orders) == 1
    assert (await engine.execute(request)).status == ExecutionStatus.BLOCKED


@pytest.mark.asyncio
@pytest.mark.parametrize("behavior", ["denied", "truthy", "mutates", "raises", "object_result"])
async def test_async_policy_refusals_do_not_issue_capabilities(setup, behavior):
    service, _, _, _, request = setup

    class AsyncGate:
        async def evaluate(self, order):
            await asyncio.sleep(0)
            if behavior == "mutates":
                order["quantity"] = 2
            if behavior == "raises":
                raise RuntimeError("gate offline")
            if behavior == "denied":
                return False
            if behavior == "truthy":
                return 1
            if behavior == "object_result":
                return type("Result", (), {"passed": True})()
            return True

    with pytest.raises(RiskEnforcementError):
        await RiskEnforcementService(gatekeeper=AsyncGate()).authorize_execution_async(intent_from_request(request))
    with service._session() as session:
        assert session.query(RiskDecision).count() == 0


@pytest.mark.asyncio
async def test_cancellation_while_async_policy_is_pending_does_not_mint(setup):
    service, _, _, _, request = setup
    started = asyncio.Event()

    class PendingGate:
        async def evaluate(self, order):
            started.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(
        RiskEnforcementService(gatekeeper=PendingGate()).authorize_execution_async(intent_from_request(request))
    )
    await asyncio.wait_for(started.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    with service._session() as session:
        assert session.query(RiskDecision).count() == 0


@pytest.mark.asyncio
async def test_cancel_during_async_issuance_reserves_order_without_leaking_token(setup, monkeypatch):
    import threading

    service, paper, engine, _, request = setup
    committed, release, finished = (threading.Event() for _ in range(3))
    original = service._record_authorized_execution

    class AsyncGate:
        async def evaluate(self, order):
            return True

    def pause_after_issue(*args, **kwargs):
        try:
            result = original(*args, **kwargs)
            committed.set()
            assert release.wait(5)
            return result
        finally:
            finished.set()

    monkeypatch.setattr(service, "_record_authorized_execution", pause_after_issue)
    engine._risk_authorizer = RiskEnforcementService(gatekeeper=AsyncGate())
    task = asyncio.create_task(engine._authorize_paper_request_if_configured(request, time.monotonic()))
    try:
        assert await asyncio.to_thread(committed.wait, 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        release.set()
        assert await asyncio.to_thread(finished.wait, 5)
    assert not request.decision_id and not request.approval_token
    assert not paper.orders
    with service._session() as session:
        assert session.query(RiskDecision).count() == 1
    with pytest.raises(RiskEnforcementError):
        await engine._risk_authorizer.authorize_execution_async(intent_from_request(request))


@pytest.mark.asyncio
@pytest.mark.parametrize("risk_verdict", [False, 1, {"approved": 1}, {"approved": False}, None])
async def test_async_policy_does_not_override_risk_manager_refusal(setup, risk_verdict):
    service, paper, _, _, request = setup

    class AsyncGate:
        async def evaluate(self, order):
            return True

    class Risk:
        def check(self, **kwargs):
            return risk_verdict

    with pytest.raises(RiskEnforcementError):
        await RiskEnforcementService(risk_manager=Risk(), gatekeeper=AsyncGate()).authorize_execution_async(
            intent_from_request(request)
        )
    with service._session() as session:
        assert session.query(RiskDecision).count() == 0
    assert not paper.orders


def _report_inherited_paper_scope(paper, pipe):
    try:
        pipe.send(paper_account_scope(paper))
    finally:
        pipe.close()


def test_forked_copy_of_local_paper_ledger_has_a_distinct_scope(setup, monkeypatch):
    import multiprocessing

    if "fork" not in multiprocessing.get_all_start_methods():
        pytest.skip("requires fork")
    _, paper, _, _, _ = setup
    monkeypatch.setattr(paper, "_redis_state", None)
    parent_scope = paper_account_scope(paper)
    ctx = multiprocessing.get_context("fork")
    reader, writer = ctx.Pipe(duplex=False)
    child = ctx.Process(target=_report_inherited_paper_scope, args=(paper, writer))
    child.start()
    writer.close()
    try:
        assert reader.poll(10), "child did not report its scope"
        child_scope = reader.recv()
        child.join(timeout=10)
        assert child.exitcode == 0
        assert child_scope != parent_scope
        assert paper_account_scope(paper) == parent_scope
    finally:
        reader.close()
        if child.is_alive():
            child.terminate()
            child.join(timeout=10)


def test_local_to_redis_transition_changes_authorization_scope(setup, monkeypatch):
    import fakeredis

    from execution.redis_state import RedisStateStore

    _, paper, _, _, _ = setup
    monkeypatch.setattr(paper, "_redis_state", None)
    local_scope = paper_account_scope(paper)
    paper._redis_state = RedisStateStore(fakeredis.FakeRedis(), namespace=paper._redis_namespace)
    assert paper_account_scope(paper) != local_scope


def test_local_paper_scope_refuses_a_missing_instance_identifier(setup, monkeypatch):
    _, paper, _, _, _ = setup
    monkeypatch.setattr(paper, "_redis_state", None)
    monkeypatch.delattr(paper, "_local_authorization_scope")
    with pytest.raises(ValueError, match="local paper instance"):
        paper_account_scope(paper)
