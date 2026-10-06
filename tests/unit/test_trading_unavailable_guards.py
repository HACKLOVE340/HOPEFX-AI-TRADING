"""Unknown controls/ownership cannot approve an order or another venue book."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from api import trading
from api.auth import TokenPayload


@pytest.mark.asyncio
async def test_unavailable_risk_blocks_order(monkeypatch):
    monkeypatch.setattr(trading, "app_state", SimpleNamespace(risk_manager=None))
    with pytest.raises(HTTPException) as caught:
        await trading._apply_risk_checks(
            trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=1), "alice"
        )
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
        await trading._run_standard_risk_check(
            trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=1), "alice"
        )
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
        await trading.close_position(
            "someone-elses-position", TokenPayload(sub="alice", role="trader")
        )
    assert caught.value.status_code == 403
    assert not calls
