"""Unknown controls/ownership cannot approve an order or another venue book."""

from __future__ import annotations

import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from api import trading
from api.auth import TokenPayload


@pytest.mark.asyncio
@pytest.mark.parametrize("state", [None, SimpleNamespace(risk_manager=None)])
async def test_unavailable_risk_blocks_order(monkeypatch, state):
    monkeypatch.setattr(trading, "app_state", state)
    with pytest.raises(HTTPException) as caught:
        await trading._apply_risk_checks(trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=1), "alice")
    assert caught.value.status_code == 503


@pytest.mark.asyncio
async def test_standard_risk_check_fails_closed_without_app_state(monkeypatch):
    monkeypatch.setattr(trading, "app_state", None)
    monkeypatch.setattr(trading, "_user_broker_call", AsyncMock(return_value={}))
    monkeypatch.setattr(trading, "_resolve_account", AsyncMock(return_value=SimpleNamespace(isolated=False)))

    with pytest.raises(HTTPException) as caught:
        await trading._run_standard_risk_check(trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=1), "alice")
    assert caught.value.status_code == 503


@pytest.mark.asyncio
async def test_cvar_gate_fails_closed_without_app_state(monkeypatch):
    monkeypatch.setattr(trading, "app_state", None)

    with pytest.raises(HTTPException) as caught:
        await trading._run_cvar_gate("alice")
    assert caught.value.status_code == 503


@pytest.mark.asyncio
async def test_shared_broker_call_fails_closed_without_app_state(monkeypatch):
    monkeypatch.setattr(trading, "app_state", None)

    with pytest.raises(HTTPException) as caught:
        await trading._broker_call("get_positions")
    assert caught.value.status_code == 503


def test_unavailable_kill_switch_blocks_order(monkeypatch):
    monkeypatch.setattr(trading, "_get_kill_switch", lambda: None)
    with pytest.raises(HTTPException) as caught:
        trading._check_kill_switch()
    assert caught.value.status_code == 503


def test_kill_switch_resolution_uses_module_when_app_import_unavailable(monkeypatch):
    import kill_switch

    monkeypatch.setattr(trading, "_kill_switch_instance", None)
    monkeypatch.setitem(sys.modules, "app", None)
    assert trading._get_kill_switch() is kill_switch.kill_switch


@pytest.mark.asyncio
async def test_missing_reference_price_cannot_skip_position_risk(monkeypatch):
    from risk.manager import RiskManager

    async def account():
        return {"equity": 10000, "balance": 10000}

    async def positions():
        return []

    broker = SimpleNamespace(get_account_info=account, get_positions=positions)
    monkeypatch.setattr(
        trading,
        "app_state",
        SimpleNamespace(broker=broker, risk_manager=RiskManager(initial_balance=10000)),
    )
    monkeypatch.setattr(trading, "_order_reference_price", lambda symbol: 0)

    async def resolve(user_id):
        return SimpleNamespace(broker=broker, isolated=False)

    monkeypatch.setattr(trading, "_resolve_account", resolve)
    with pytest.raises(HTTPException) as caught:
        await trading._run_standard_risk_check(trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=1), "alice")
    assert caught.value.status_code == 503


@pytest.mark.asyncio
@pytest.mark.parametrize("factory", [None, "broken"])
async def test_shared_close_refuses_unmeasured_ownership(monkeypatch, factory):
    calls = []

    async def close_position(position_id):
        calls.append(position_id)
        return True

    def broken_factory():
        raise RuntimeError("database unavailable")

    broker = SimpleNamespace(close_position=close_position)
    monkeypatch.setattr(
        trading,
        "app_state",
        SimpleNamespace(broker=broker, db_session_factory=broken_factory if factory else None),
    )

    async def resolve(user_id):
        return SimpleNamespace(broker=broker, isolated=False)

    monkeypatch.setattr(trading, "_resolve_account", resolve)
    with pytest.raises(HTTPException) as caught:
        await trading.close_position("someone-elses-position", TokenPayload(sub="alice", role="trader"))
    assert caught.value.status_code == 403
    assert not calls


@pytest.mark.asyncio
async def test_hedge_route_builds_a_complete_market_order_request(monkeypatch):
    async def broker_call(_user_id, operation):
        assert operation == "get_positions"
        return [SimpleNamespace(id="position-1", side="long", quantity=1.25, symbol="XAUUSD")]

    # A confirmed fill, as ``place_market_order`` returns one. A bare
    # ``{"order_id": ...}`` (no status, no executed quantity or price) is not a
    # shape any adapter returns, and the hedge route now refuses to call it a fill.
    route = AsyncMock(
        return_value={
            "order_id": "hedge-1",
            "status": "filled",
            "filled_quantity": 1.25,
            "average_fill_price": 2000.0,
        }
    )
    monkeypatch.setattr(trading, "_notify_paper_gate_and_online_learner", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_check_kill_switch", lambda: None)
    monkeypatch.setattr(trading, "app_state", SimpleNamespace(broker=object()))
    monkeypatch.setattr(trading, "_resolve_account", AsyncMock(return_value=SimpleNamespace(isolated=True)))
    monkeypatch.setattr(trading, "_user_broker_call", broker_call)
    monkeypatch.setattr(trading, "_route_to_broker", route)
    # The hedge now runs the same pre-trade gate stack as POST /orders, so every
    # gate is permitted here; this test is about the OrderRequest the route
    # builds, and the gates have their own tests. The safety kernel is patched
    # because a live order requires an idempotency key that this test does not
    # send — the refusal path is covered by
    # test_hedge_route_requires_confirmation.py.
    monkeypatch.setattr(trading, "_check_subscription_gate", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_check_trading_paused", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_check_synthetic_data_source", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_check_live_deployment_gates", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_check_authority_ladder", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_admit_order_safety", AsyncMock(return_value=None))
    monkeypatch.setattr(trading, "_validate_order", AsyncMock(return_value=None))
    monkeypatch.setattr(trading, "_apply_risk_checks", AsyncMock(return_value=None))
    monkeypatch.setattr(trading, "_record_decision", lambda *a, **k: "dec-1")
    monkeypatch.setattr(trading, "_log_compliance", lambda *a, **k: None)

    await trading.hedge_position("position-1", TokenPayload(sub="alice", role="trader"), idempotency_key=None)

    request = route.await_args.args[0]
    assert isinstance(request, trading.OrderRequest)
    assert (request.symbol, request.side, request.quantity, request.order_type) == ("XAUUSD", "sell", 1.25, "market")
    assert (request.price, request.stop_price, request.stop_loss, request.take_profit) == (None, None, None, None)
    assert request.trailing_distance is None
    assert request.comment is None
