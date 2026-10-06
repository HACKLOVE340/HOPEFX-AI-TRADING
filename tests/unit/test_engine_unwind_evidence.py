"""Unwind acknowledgements must not erase unconfirmed exposure or invent P&L."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from execution.hopefx_engine import HopeFXEngine


def engine_with(reply):
    engine = HopeFXEngine.__new__(HopeFXEngine)
    engine._router = SimpleNamespace(route_and_execute=AsyncMock(return_value=reply))
    engine._open_positions = {
        "XAUUSD": {
            "direction": "long",
            "entry_price": 2000.0,
            "quantity": 2.0,
            "signal_id": "entry-signal",
        }
    }
    engine._unwind_inflight = set()
    engine._current_equity = 10000.0
    engine._intra_monitor = SimpleNamespace(on_close=Mock())
    engine._post_analyzer = SimpleNamespace(record_fill=Mock())
    engine._dd_tracker = SimpleNamespace(update=Mock(), record_fill=Mock())
    engine._shadow = SimpleNamespace(on_live_close=Mock())
    engine._standby = None
    return engine


def unwind():
    return SimpleNamespace(symbol="XAUUSD", position_id="position", reason="test stop")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply",
    [
        {"status": "rejected"},
        {"status": "unknown"},
        {"status": "algo_submitted"},
        {"status": "filled", "quantity": 2.0, "order_id": "close"},
        {"status": "filled", "fill_price": float("nan"), "quantity": 2.0, "order_id": "close"},
        {"status": "filled", "fill_price": 2010.0, "quantity": 1.0, "order_id": "close"},
        {"status": "filled", "fill_price": 2010.0, "quantity": 3.0, "order_id": "close"},
        {"status": "filled", "fill_price": 2010.0, "quantity": 2.0},
    ],
)
async def test_unconfirmed_close_preserves_exposure_and_equity(reply):
    engine = engine_with(reply)
    await engine._close_position_for_unwind(unwind())
    assert "XAUUSD" in engine._open_positions
    assert engine._current_equity == 10000.0
    engine._intra_monitor.on_close.assert_not_called()
    engine._dd_tracker.record_fill.assert_not_called()


@pytest.mark.asyncio
async def test_confirmed_full_close_uses_measured_price_and_records_once(monkeypatch):
    clock = SimpleNamespace(record_fill=Mock())
    monkeypatch.setattr("brokers.oanda_paper_clock.get_clock", lambda: clock)
    engine = engine_with(
        {"status": "filled", "fill_price": 2010.0, "quantity": 2.0, "order_id": "close"}
    )
    await engine._close_position_for_unwind(unwind())
    await engine._close_position_for_unwind(unwind())
    assert engine._open_positions == {}
    assert engine._current_equity == 12000.0
    clock.record_fill.assert_called_once_with(trade_return=0.005, symbol="XAUUSD")


@pytest.mark.asyncio
async def test_unknown_close_cannot_be_blindly_resubmitted():
    engine = engine_with({"status": "unknown", "reason": "timeout"})
    await engine._close_position_for_unwind(unwind())
    await engine._close_position_for_unwind(unwind())
    assert "XAUUSD" in engine._open_positions
    assert engine._router.route_and_execute.await_count == 1


@pytest.mark.asyncio
async def test_cancelled_submission_requires_reconciliation():
    engine = engine_with({})
    entered = asyncio.Event()

    async def route(request):
        entered.set()
        await asyncio.Event().wait()

    engine._router.route_and_execute.side_effect = route
    task = asyncio.create_task(engine._close_position_for_unwind(unwind()))
    await asyncio.wait_for(entered.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await engine._close_position_for_unwind(unwind())
    assert engine._router.route_and_execute.await_count == 1
    assert engine._open_positions["XAUUSD"]["unwind_reconciliation_required"]
    assert not engine._unwind_inflight
    assert engine._current_equity == 10000.0


@pytest.mark.asyncio
async def test_rejection_allows_retry_without_false_accounting():
    engine = engine_with({"status": "rejected"})
    await engine._close_position_for_unwind(unwind())
    await engine._close_position_for_unwind(unwind())
    assert engine._router.route_and_execute.await_count == 2
    assert not engine._open_positions["XAUUSD"]["unwind_reconciliation_required"]
    engine._post_analyzer.record_fill.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field,value",
    [("fill_price", True), ("quantity", True), ("fill_price", float("inf")), ("quantity", 0.0)],
)
async def test_invalid_measurements_require_reconciliation(field, value):
    reply = {"status": "filled", "fill_price": 2010.0, "quantity": 2.0, "order_id": "close"}
    reply[field] = value
    engine = engine_with(reply)
    await engine._close_position_for_unwind(unwind())
    await engine._close_position_for_unwind(unwind())
    assert engine._open_positions["XAUUSD"]["unwind_reconciliation_required"]
    assert engine._current_equity == 10000.0
    assert engine._router.route_and_execute.await_count == 1


@pytest.mark.asyncio
async def test_overflow_close_cannot_mutate_accounting():
    engine = engine_with(
        {"status": "filled", "fill_price": 1e308, "quantity": 2.0, "order_id": "close"}
    )
    await engine._close_position_for_unwind(unwind())
    assert engine._open_positions["XAUUSD"]["unwind_reconciliation_required"]
    assert engine._current_equity == 10000.0
    engine._dd_tracker.record_fill.assert_not_called()


@pytest.mark.asyncio
async def test_overlapping_unwinds_submit_only_one_close():
    engine = engine_with({})
    entered, release = asyncio.Event(), asyncio.Event()

    async def route(request):
        entered.set()
        await release.wait()
        return {"status": "rejected"}

    engine._router.route_and_execute.side_effect = route
    first = asyncio.create_task(engine._close_position_for_unwind(unwind()))
    try:
        await asyncio.wait_for(entered.wait(), 1)
        await asyncio.wait_for(engine._close_position_for_unwind(unwind()), 0.1)
    finally:
        release.set()
        await first
    assert engine._router.route_and_execute.await_count == 1
