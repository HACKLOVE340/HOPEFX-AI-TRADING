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
        # A close result must carry an explicit confirmation to be a close at all
        # (HFX-OMS-016 class; ``brokers/cancel_outcome.py::interpret_broker_ack``):
        # a bare ``{"realized_pnl": ...}`` or an object is "outcome unknown" (502).
        {"status": "closed", "realized_pnl": True},
        {"success": True, "realized_pnl": float("nan")},
        {"status": "closed", "realized_pnl": float("inf")},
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

    response = await trading.close_position("position-1", user=SimpleNamespace(sub="user-1", role="trader"))

    assert response["status"] == "success"
    assert response["accounting_state"] == "unconfirmed"
    notify.assert_not_called()


@pytest.mark.parametrize(
    "close_result", [{"status": "closed", "realized_pnl": 0.0}, {"success": True, "realized_pnl": -12.5}]
)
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
    assert notify.call_args.kwargs["realized_pnl"] == close_result["realized_pnl"]


@pytest.mark.asyncio
async def test_position_close_publishes_on_the_shared_event_bus_contract(monkeypatch):
    import asyncio

    from core import strategy_orchestra
    from core.event_bus import CH_SYSTEM

    publish = AsyncMock()
    orchestra = SimpleNamespace(event_bus=SimpleNamespace(publish=publish))
    monkeypatch.setattr(strategy_orchestra, "_get_shared_orchestra", lambda: orchestra)
    monkeypatch.setattr(trading, "app_state", SimpleNamespace(broker=object()), raising=False)
    monkeypatch.setattr(
        trading,
        "_resolve_account",
        AsyncMock(return_value=SimpleNamespace(isolated=True)),
    )
    monkeypatch.setattr(trading, "_user_broker_call", AsyncMock(return_value=True))

    await trading.close_position("position-1", user=SimpleNamespace(sub="user-1", role="trader"))
    await asyncio.sleep(0)

    publish.assert_awaited_once_with(
        CH_SYSTEM,
        {"type": "POSITION_CLOSED", "source": "trading_api", "position_id": "position-1", "user_id": "user-1"},
    )


@pytest.mark.asyncio
async def test_a_close_result_without_confirmation_is_unknown_and_does_not_train(monkeypatch):
    """A P&L figure is not evidence the venue closed the position."""
    from fastapi import HTTPException

    from core import signal_engine

    notify = Mock()
    monkeypatch.setattr(signal_engine, "notify_trade_close", notify)
    monkeypatch.setattr(trading, "app_state", SimpleNamespace(broker=object()), raising=False)
    monkeypatch.setattr(trading, "_resolve_account", AsyncMock(return_value=SimpleNamespace(isolated=True)))
    monkeypatch.setattr(trading, "_user_broker_call", AsyncMock(return_value=SimpleNamespace(realized_pnl=-12.5)))

    with pytest.raises(HTTPException) as caught:
        await trading.close_position("position-1", user=SimpleNamespace(sub="user-1", role="trader"))

    assert caught.value.status_code == 502
    notify.assert_not_called()
