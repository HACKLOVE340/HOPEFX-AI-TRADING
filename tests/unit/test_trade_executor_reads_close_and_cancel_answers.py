"""``TradeExecutor`` closes and cancels only what the broker confirmed.

``execution/trade_executor.py`` is the ExecutionEngine's executor. Two of its
broker calls were read by truthiness (found 2026-11-11):

* ``_execute_close``: ``success = await broker.close_position(id)`` then
  ``if success:``. OANDA's refusal ``{"status": "rejected", ...}`` is truthy, so a
  rejected close removed the position from the tracker, booked realised P&L
  into the risk manager's equity, moved the loss streak and returned
  ``status=FILLED, message="Position closed"`` — with the position still open.
* ``cancel_all_pending``: ``if success:`` on ``cancel_order``; MT5's
  ``{"success": False, ...}`` is truthy, so a refused cancel was reported
  cancelled and the order dropped from ``_pending_orders`` while still working.

Both now read the answer with ``brokers.cancel_outcome`` (close / cancel
vocabularies), the rule the REST routes already use.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

pytestmark = pytest.mark.unit


def _executor(broker):
    from execution.trade_executor import TradeExecutor

    position = SimpleNamespace(
        id="pos-1", symbol="XAUUSD", side="BUY", quantity=1.0, current_price=2000.0, commission=0.0
    )
    tracker = MagicMock()
    tracker.get_position.return_value = position
    tracker.close_position = AsyncMock(
        return_value=SimpleNamespace(realized_pnl=-5.0, symbol="XAUUSD", commission=0.0, entry_price=2005.0)
    )
    risk = MagicMock()
    risk.current_balance = 10_000.0
    executor = TradeExecutor(broker, risk, tracker)
    # The post-close drawdown breaker has its own tests; here it would read
    # MagicMock attributes as numbers.
    executor._trigger_drawdown_halt_if_needed = lambda: None
    return executor, tracker, risk


class TestARefusedCloseIsNotBooked:
    @pytest.mark.parametrize(
        "answer",
        [False, None, {"status": "rejected", "reason": "MARKET_HALTED"}, {"success": False}],
    )
    def test_the_position_stays_tracked_and_nothing_is_booked(self, answer):
        broker = MagicMock()
        broker.close_position = AsyncMock(return_value=answer)
        executor, tracker, risk = _executor(broker)

        result = asyncio.run(executor._execute_close({"position_id": "pos-1"}))

        assert result.success is False, f"close answered {answer!r} and the executor reported success"
        assert result.message != "Position closed"
        tracker.close_position.assert_not_awaited()
        risk.update_equity.assert_not_called()
        risk.notify_position_closed.assert_not_called()

    @pytest.mark.parametrize("answer", [True, {"status": "closed"}])
    def test_a_confirmed_close_is_booked(self, answer):
        broker = MagicMock(spec=["close_position"])
        broker.close_position = AsyncMock(return_value=answer)
        executor, tracker, risk = _executor(broker)

        result = asyncio.run(executor._execute_close({"position_id": "pos-1"}))

        assert result.success is True
        tracker.close_position.assert_awaited_once()
        risk.update_equity.assert_called_once()


class TestARefusedCancelStaysPending:
    @pytest.mark.parametrize("answer", [False, None, {"success": False, "retcode": 10013}, {"status": "rejected"}])
    def test_the_order_is_still_pending(self, answer):
        broker = MagicMock()
        broker.cancel_order = AsyncMock(return_value=answer)
        executor, _, _ = _executor(broker)
        executor._pending_orders["ord-1"] = object()

        cancelled = asyncio.run(executor.cancel_all_pending())

        assert cancelled == [], f"cancel answered {answer!r} and was reported cancelled"
        assert "ord-1" in executor._pending_orders

    @pytest.mark.parametrize("answer", [True, {"status": "cancelled"}, {"success": True}])
    def test_a_confirmed_cancel_is_removed(self, answer):
        broker = MagicMock()
        broker.cancel_order = AsyncMock(return_value=answer)
        executor, _, _ = _executor(broker)
        executor._pending_orders["ord-1"] = object()

        assert asyncio.run(executor.cancel_all_pending()) == ["ord-1"]
        assert "ord-1" not in executor._pending_orders
