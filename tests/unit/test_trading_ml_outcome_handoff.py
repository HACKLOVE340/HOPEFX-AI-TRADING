from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from api import trading

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "close_result",
    [
        True,
        {"status": "closed"},
        SimpleNamespace(realized_pnl=True),
        SimpleNamespace(realized_pnl=float("nan")),
        {"realized_pnl": float("inf")},
    ],
    ids=["boolean-success", "missing-pnl", "boolean-pnl", "nan-pnl", "infinite-pnl"],
)
@pytest.mark.asyncio
async def test_close_without_finite_numeric_realized_pnl_does_not_train(monkeypatch, close_result):
    from core import signal_engine

    notify = Mock()
    monkeypatch.setattr(signal_engine, "notify_trade_close", notify)
    monkeypatch.setattr(trading, "app_state", SimpleNamespace(broker=object()), raising=False)
    monkeypatch.setattr(
        trading,
        "_resolve_account",
        AsyncMock(return_value=SimpleNamespace(isolated=True)),
    )
    monkeypatch.setattr(trading, "_user_broker_call", AsyncMock(return_value=close_result))

    await trading.close_position("position-1", user=SimpleNamespace(sub="user-1", role="trader"))

    notify.assert_not_called()


@pytest.mark.parametrize("close_result", [{"realized_pnl": 0.0}, SimpleNamespace(realized_pnl=-12.5)])
@pytest.mark.asyncio
async def test_close_with_finite_numeric_realized_pnl_notifies_learner(monkeypatch, close_result):
    from core import signal_engine

    notify = Mock()
    monkeypatch.setattr(signal_engine, "notify_trade_close", notify)
    monkeypatch.setattr(trading, "app_state", SimpleNamespace(broker=object()), raising=False)
    monkeypatch.setattr(
        trading,
        "_resolve_account",
        AsyncMock(return_value=SimpleNamespace(isolated=True)),
    )
    monkeypatch.setattr(trading, "_user_broker_call", AsyncMock(return_value=close_result))

    await trading.close_position("position-1", user=SimpleNamespace(sub="user-1", role="trader"))

    notify.assert_called_once()
    assert notify.call_args.kwargs["realized_pnl"] == (
        close_result["realized_pnl"] if isinstance(close_result, dict) else close_result.realized_pnl
    )
