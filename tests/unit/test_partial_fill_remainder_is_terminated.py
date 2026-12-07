"""EXEC-011: a partial market fill's remainder is terminated or the book is marked unknown.

`TradeExecutor._execute_open` only logged "remainder NOT resubmitted" for a partial
fill. Nothing checked whether the remainder was still working at the venue, so a
late fill of it was exposure nobody had approved or booked.
"""

from __future__ import annotations

import asyncio
import inspect
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

pytestmark = pytest.mark.unit


def _executor(broker):
    from execution.trade_executor import TradeExecutor

    risk = MagicMock()
    return TradeExecutor(broker, risk, MagicMock()), risk


def _run(executor):
    return asyncio.run(executor._terminate_partial_remainder("ord-1", "XAUUSD", requested=1.0, filled=0.4))


@pytest.mark.parametrize("status", ["cancelled", "canceled", "expired", "filled", "rejected"])
def test_a_remainder_the_venue_reports_terminal_is_not_cancelled_again(status):
    broker = MagicMock(spec=["get_order", "cancel_order"])
    broker.get_order = AsyncMock(return_value=SimpleNamespace(status=SimpleNamespace(value=status)))
    broker.cancel_order = AsyncMock()
    executor, risk = _executor(broker)
    assert _run(executor) == "terminal"
    broker.cancel_order.assert_not_awaited()
    risk.mark_position_state_unknown.assert_not_called()


def test_a_working_remainder_is_cancelled():
    broker = MagicMock(spec=["get_order", "cancel_order"])
    broker.get_order = AsyncMock(return_value=SimpleNamespace(status="partial"))
    broker.cancel_order = AsyncMock(return_value=True)
    executor, risk = _executor(broker)
    assert _run(executor) == "cancelled"
    broker.cancel_order.assert_awaited_once_with("ord-1")
    risk.mark_position_state_unknown.assert_not_called()


@pytest.mark.parametrize("answer", [False, None, {"status": "weird"}, RuntimeError("down")])
def test_an_unconfirmed_cancel_marks_the_position_state_unknown(answer):
    broker = MagicMock(spec=["get_order", "cancel_order"])
    broker.get_order = AsyncMock(return_value=None)
    broker.cancel_order = (
        AsyncMock(side_effect=answer) if isinstance(answer, Exception) else AsyncMock(return_value=answer)
    )
    executor, risk = _executor(broker)
    assert _run(executor) == "unknown"
    risk.mark_position_state_unknown.assert_called_once()


def test_a_broker_with_no_way_to_check_or_cancel_is_unknown():
    executor, risk = _executor(MagicMock(spec=[]))
    assert _run(executor) == "unknown"
    risk.mark_position_state_unknown.assert_called_once()


def test_execute_open_calls_the_terminator_on_a_partial_fill():
    from execution.trade_executor import TradeExecutor

    src = inspect.getsource(TradeExecutor._execute_open)
    assert "_terminate_partial_remainder(" in src
    assert "NOT resubmitted" not in src or "remainder_state" in src
