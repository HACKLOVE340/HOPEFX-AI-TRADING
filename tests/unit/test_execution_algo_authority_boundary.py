"""Algorithm children must not bypass the canonical execution authorization."""

import time
from unittest.mock import AsyncMock

import pytest

from execution.algo_orders import AlgoOrderManager
from execution.engine import ExecutionEngine, ExecutionRequest, ExecutionStatus

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
@pytest.mark.parametrize("live,enforce", [(True, False), (False, True), (True, True)])
async def test_unwired_algo_is_refused_before_background_task(monkeypatch, live, enforce):
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1" if enforce else "0")
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._is_live_broker = lambda: live
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=AlgoOrderManager.LARGE_ORDER_THRESHOLD + 1)
    result = await engine._try_algo_routing(request, time.monotonic())
    assert result is not None and result.status is ExecutionStatus.BLOCKED
    assert "ALGO_AUTH" in result.message


@pytest.mark.asyncio
@pytest.mark.parametrize("live,enforce", [(True, False), (False, True), (True, True)])
async def test_stale_callback_cannot_send_an_unauthorized_child(monkeypatch, live, enforce):
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1" if enforce else "0")
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._is_live_broker = lambda: live
    engine._submit_to_broker = AsyncMock()
    child = engine._make_algo_broker_fn()
    result = await child(symbol="XAUUSD", side="BUY", quantity=1.0)
    assert result["success"] is False
    engine._submit_to_broker.assert_not_awaited()


@pytest.mark.asyncio
async def test_small_live_order_continues_through_normal_execution(monkeypatch):
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "0")
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._is_live_broker = lambda: True
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=0.01)
    assert await engine._try_algo_routing(request, time.monotonic()) is None


@pytest.mark.asyncio
async def test_stale_callback_stops_real_twap_as_refused(monkeypatch):
    from execution.algo_orders import AlgoStatus, TWAPOrder

    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "0")
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._is_live_broker = lambda: True
    engine._submit_to_broker = AsyncMock()
    twap = TWAPOrder("XAUUSD", "BUY", 1.0, 1.0, 2, broker_submit_fn=engine._make_algo_broker_fn())
    report = await twap.run()
    assert report.status is AlgoStatus.REFUSED
    assert report.filled_quantity == 0
    assert len(report.child_orders) == 1
    assert "ALGO_AUTH" in report.stop_reason
    engine._submit_to_broker.assert_not_awaited()


@pytest.mark.asyncio
async def test_unreadable_algo_threshold_fails_closed(monkeypatch):
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    monkeypatch.setattr(AlgoOrderManager, "LARGE_ORDER_THRESHOLD", float("nan"))
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._is_live_broker = lambda: False
    result = await engine._try_algo_routing(ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1), time.monotonic())
    assert result is not None and result.status is ExecutionStatus.BLOCKED
    assert "threshold" in result.message
