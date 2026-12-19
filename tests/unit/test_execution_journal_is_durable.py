"""EXEC-004 / EXEC-004e / EXEC-007: order intents and fills are written to a durable SQL journal.

Before: the engine's only post-fill record was `redis.setex(key, 604800, ...)`
(gone after 7 days, gone on a Redis flush, best effort), and the REST order
route's "write-ahead" intent was a spawned task that might not finish before
the broker was called -- or at all.
"""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.unit


def _factory(path):
    from finance.order_journal import _private_session_factory

    return _private_session_factory(f"sqlite:///{path}")


def test_an_intent_and_a_fill_survive_a_new_connection(tmp_path):
    from finance.order_journal import ExecutionJournal

    path = tmp_path / "j.sqlite3"
    j = ExecutionJournal(_factory(path))
    j.record_intent("cid-1", source="test", symbol="XAUUSD", side="BUY", quantity=1.0)
    j.record_fill("ord-1", intent_id="cid-1", symbol="XAUUSD", side="BUY", quantity=0.4, price=2000.5)
    j.mark_intent("cid-1", "filled")

    again = ExecutionJournal(_factory(path))
    assert again.intent("cid-1")["state"] == "filled"
    fills = again.fills_for("cid-1")
    assert len(fills) == 1 and fills[0]["quantity"] == 0.4 and fills[0]["price"] == 2000.5


def test_a_replayed_fill_is_recorded_once(tmp_path):
    from finance.order_journal import ExecutionJournal

    j = ExecutionJournal(_factory(tmp_path / "j.sqlite3"))
    j.record_intent("cid-1", source="test", symbol="XAUUSD", side="BUY", quantity=1.0)
    for _ in range(3):
        j.record_fill("ord-1", intent_id="cid-1", symbol="XAUUSD", side="BUY", quantity=1.0, price=2000.0)
    assert len(j.fills_for("cid-1")) == 1


def test_an_unreachable_database_raises():
    from finance.order_journal import ExecutionJournal, JournalUnavailable

    def broken():
        raise OSError("db down")

    with pytest.raises(JournalUnavailable):
        ExecutionJournal(broken).record_intent("c", source="t", symbol="XAUUSD", side="BUY", quantity=1.0)


def test_an_intent_without_a_side_or_size_is_refused(tmp_path):
    from finance.order_journal import ExecutionJournal, JournalUnavailable

    j = ExecutionJournal(_factory(tmp_path / "j.sqlite3"))
    with pytest.raises(JournalUnavailable):
        j.record_intent("c", source="t", symbol="XAUUSD", side=None, quantity=1.0)


def test_it_writes_the_existing_orders_table_not_a_new_store(tmp_path):
    from database.models import Order
    from finance.order_journal import ExecutionJournal

    factory = _factory(tmp_path / "j.sqlite3")
    ExecutionJournal(factory).record_intent("cid-7", source="t", symbol="XAUUSD", side="SELL", quantity=2.0)
    session = factory()
    row = session.query(Order).filter(Order.client_order_id == "cid-7").one()
    assert row.status == "pending" and row.quantity == 2.0


# ── the engine ──────────────────────────────────────────────────────────────


class _Risk:
    def check_pre_trade(self, *_a, **_k):
        return True, ""


def _engine(journal):
    from execution.engine import ExecutionEngine

    engine = ExecutionEngine(broker_manager=None, risk_manager=_Risk())
    engine._execution_journal = journal
    return engine


def _req():
    from execution.engine import ExecutionRequest

    return ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0, order_type="MARKET", price=1950.0)


def test_the_engine_records_a_fill_in_the_sql_journal_not_only_redis(tmp_path):
    from execution.engine import ExecutionReport, ExecutionStatus
    from finance.order_journal import ExecutionJournal

    journal = ExecutionJournal(_factory(tmp_path / "j.sqlite3"))
    engine = _engine(journal)
    req = _req()
    assert asyncio.run(engine._write_ahead_intent(req, 0.0)) is None
    report = ExecutionReport(
        request_id=req.request_id,
        order_id="ord-9",
        status=ExecutionStatus.FILLED,
        filled_quantity=1.0,
        average_price=1950.25,
    )
    asyncio.run(engine._record_fill_durably(req, report))
    rows = journal.fills_for(req.request_id)
    assert len(rows) == 1 and rows[0]["order_id"] == "ord-9" and rows[0]["price"] == 1950.25


def test_the_engine_refuses_to_submit_when_the_intent_cannot_be_written(tmp_path):
    from finance.order_journal import JournalUnavailable

    class Broken:
        def record_intent(self, *a, **k):
            raise JournalUnavailable("disk full")

    sent = []

    class Broker:
        async def place_order(self, **kw):
            sent.append(kw)

    engine = _engine(Broken())
    engine._broker = Broker()
    report = asyncio.run(engine._write_ahead_intent(_req(), 0.0))
    assert report is not None  # a blocked report
    assert sent == []


def test_submit_to_broker_writes_the_intent_first(tmp_path):
    from execution.engine import ExecutionReport, ExecutionStatus
    from finance.order_journal import ExecutionJournal

    journal = ExecutionJournal(_factory(tmp_path / "j.sqlite3"))
    engine = _engine(journal)
    request = _req()
    seen = []

    async def submit(req, _t0):
        # Read through a real connection while submission is in progress: the
        # write must already be committed, not merely scheduled as a task.
        seen.append(journal.intent(req.request_id))
        return ExecutionReport(request_id=req.request_id, status=ExecutionStatus.REJECTED)

    engine._submit_to_broker = submit
    asyncio.run(engine._submit_and_process(request, 0.0))
    assert len(seen) == 1 and seen[0]["state"] == "pending"


# ── the REST order route ────────────────────────────────────────────────────


def test_rest_intent_is_written_before_return_and_failure_raises(tmp_path, monkeypatch):
    import api.trading as t
    from finance.order_journal import ExecutionJournal

    journal = ExecutionJournal(_factory(tmp_path / "j.sqlite3"))
    monkeypatch.setattr(t, "_execution_journal", lambda: journal)
    t._journal_write_order_intent(
        "user-1", {"client_order_id": "hopefx-abc", "symbol": "XAUUSD", "side": "BUY", "quantity": 1.0}
    )
    assert journal.intent("hopefx-abc")["state"] == "pending"

    class Broken:
        def record_intent(self, *a, **k):
            from finance.order_journal import JournalUnavailable

            raise JournalUnavailable("ro fs")

    monkeypatch.setattr(t, "_execution_journal", lambda: Broken())
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        t._journal_write_order_intent("user-1", {"client_order_id": "hopefx-def"})
    assert exc.value.status_code == 503


def test_marking_or_filling_an_unrecorded_intent_raises(tmp_path):
    from finance.order_journal import ExecutionJournal, JournalUnavailable

    j = ExecutionJournal(_factory(tmp_path / "j.sqlite3"))
    with pytest.raises(JournalUnavailable):
        j.mark_intent("nope", "filled")
    with pytest.raises(JournalUnavailable):
        j.record_fill("o", intent_id="nope", symbol="XAUUSD", side="BUY", quantity=1.0, price=1.0)
    with pytest.raises(JournalUnavailable):
        j.record_intent("", source="t")
    assert j.intent("nope") is None
    assert j.fills_for("nope") == []


def test_a_later_cumulative_fill_updates_the_row_once(tmp_path):
    from finance.order_journal import ExecutionJournal

    j = ExecutionJournal(_factory(tmp_path / "j.sqlite3"))
    j.record_intent("c", source="t", symbol="XAUUSD", side="buy", quantity=1.0, order_type="LIMIT", price="1990")
    assert j.record_fill("o", intent_id="c", symbol="XAUUSD", side="BUY", quantity=0.4, price=2000.0, status="partial")
    assert j.record_fill("o", intent_id="c", symbol="XAUUSD", side="BUY", quantity=1.0, price=2000.5, commission=1)
    assert not j.record_fill("o", intent_id="c", symbol="XAUUSD", side="BUY", quantity=1.0, price=2000.5)
    assert j.intent("c")["state"] == "filled"
    assert j.fills_for("c")[0]["quantity"] == 1.0


def test_the_process_journal_follows_the_configured_url(tmp_path, monkeypatch):
    from finance import order_journal

    monkeypatch.setenv("HOPEFX_EXECUTION_JOURNAL_URL", f"sqlite:///{tmp_path / 'a.sqlite3'}")
    a = order_journal.get_execution_journal()
    assert order_journal.get_execution_journal() is a
    monkeypatch.setenv("HOPEFX_EXECUTION_JOURNAL_URL", f"sqlite:///{tmp_path / 'b.sqlite3'}")
    assert order_journal.get_execution_journal() is not a


def test_full_submission_records_fill_in_durable_journal(tmp_path):
    from unittest.mock import AsyncMock

    from execution.engine import ExecutionReport, ExecutionStatus
    from finance.order_journal import ExecutionJournal

    journal = ExecutionJournal(_factory(tmp_path / "j.sqlite3"))
    engine = _engine(journal)
    request = _req()

    async def submit(req, _t0):
        assert journal.intent(req.request_id)["state"] == "pending"
        return ExecutionReport(
            request_id=req.request_id,
            order_id="venue-fill",
            status=ExecutionStatus.FILLED,
            filled_quantity=1.0,
            average_price=1950.0,
        )

    engine._submit_to_broker = submit
    engine._persist_to_redis = AsyncMock()
    engine._record_tca = AsyncMock()
    engine._record_paper_clock_fill = AsyncMock()
    engine._notify_callbacks = AsyncMock()
    engine._update_sharpe_circuit_breaker = lambda *_args: None
    report = asyncio.run(engine._submit_and_process(request, 0.0))
    assert report.status == ExecutionStatus.FILLED
    assert journal.intent(request.request_id)["state"] == "filled"
    assert journal.fills_for(request.request_id)[0]["order_id"] == "venue-fill"


@pytest.mark.parametrize("side,quantity", [("BUY", 1.0), ("SELL", 2.0)])
def test_duplicate_intent_id_refuses_even_if_fields_match(tmp_path, side, quantity):
    from finance.order_journal import ExecutionJournal, JournalUnavailable

    journal = ExecutionJournal(_factory(tmp_path / "j.sqlite3"))
    journal.record_intent("cid", source="test", symbol="XAUUSD", side="BUY", quantity=1.0)
    with pytest.raises(JournalUnavailable, match="already recorded"):
        journal.record_intent("cid", source="test", symbol="XAUUSD", side=side, quantity=quantity)
    assert journal.intent("cid")["state"] == "pending"


def test_same_request_id_cannot_reach_engine_submission_twice(tmp_path):
    from execution.engine import ExecutionReport, ExecutionStatus
    from finance.order_journal import ExecutionJournal

    journal = ExecutionJournal(_factory(tmp_path / "j.sqlite3"))
    engine = _engine(journal)
    request = _req()
    calls = []

    async def submit(req, _t0):
        calls.append(req.request_id)
        return ExecutionReport(request_id=req.request_id, status=ExecutionStatus.REJECTED)

    engine._submit_to_broker = submit

    async def run():
        first = await engine._submit_and_process(request, 0.0)
        second = await engine._submit_and_process(request, 0.0)
        return first, second

    first, second = asyncio.run(run())
    assert first.status == ExecutionStatus.REJECTED
    assert second.status == ExecutionStatus.BLOCKED
    assert calls == [request.request_id]


def test_rest_duplicate_journal_id_refuses_before_submission(tmp_path, monkeypatch):
    from fastapi import HTTPException

    from api import trading
    from finance.order_journal import ExecutionJournal

    journal = ExecutionJournal(_factory(tmp_path / "j.sqlite3"))
    monkeypatch.setattr(trading, "_execution_journal", lambda: journal)
    intent = {"client_order_id": "cid", "symbol": "XAUUSD", "side": "BUY", "quantity": 1.0}
    trading._journal_write_order_intent("alice", intent)
    with pytest.raises(HTTPException) as caught:
        trading._journal_write_order_intent("alice", intent)
    assert caught.value.status_code == 409
    assert "reconcil" in caught.value.detail.lower()
    assert journal.intent("cid")["state"] == "pending"


def test_concurrent_journal_claims_have_only_one_winner_on_sqlite(tmp_path):
    import concurrent.futures
    import threading

    from finance.order_journal import ExecutionJournal, JournalUnavailable

    factory = _factory(tmp_path / "j.sqlite3")
    barrier = threading.Barrier(8)

    def claim(_):
        barrier.wait(timeout=5)
        try:
            ExecutionJournal(factory).record_intent("same-id", source="test", symbol="XAUUSD", side="BUY", quantity=1)
        except JournalUnavailable:
            return "refused"
        return "recorded"

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(claim, range(8)))
    assert results.count("recorded") == 1
    assert results.count("refused") == 7


def test_journal_duplicate_reservation_on_alembic_migrated_sqlite(tmp_path):
    import concurrent.futures
    import threading

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from finance.order_journal import ExecutionJournal, JournalUnavailable
    from tests.unit._migrated_database import copy_migrated_database

    url = f"sqlite:///{tmp_path / 'migrated.sqlite3'}"
    copy_migrated_database(url)
    engine = create_engine(url)
    factory = sessionmaker(bind=engine)
    barrier = threading.Barrier(6)

    def claim(_):
        barrier.wait(timeout=5)
        try:
            ExecutionJournal(factory).record_intent(
                "migrated-id", source="test", symbol="XAUUSD", side="BUY", quantity=1
            )
        except JournalUnavailable:
            return "refused"
        return "recorded"

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            outcomes = list(pool.map(claim, range(6)))
        assert outcomes.count("recorded") == 1
        assert outcomes.count("refused") == 5
    finally:
        engine.dispose()


@pytest.mark.parametrize("state", ["pending", "blocked", "rejected", "filled", "unknown"])
def test_all_recorded_states_require_reconciliation_for_same_id(tmp_path, state):
    from finance.order_journal import ExecutionJournal, JournalIntentAlreadyRecorded

    journal = ExecutionJournal(_factory(tmp_path / "j.sqlite3"))
    journal.record_intent("cid", source="test", symbol="XAUUSD", side="BUY", quantity=1)
    journal.mark_intent("cid", state)
    with pytest.raises(JournalIntentAlreadyRecorded):
        journal.record_intent("cid", source="other", symbol="XAUUSD", side="BUY", quantity=1)
    assert journal.intent("cid")["state"] == state
