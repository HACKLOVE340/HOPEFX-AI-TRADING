"""The shared-broker REST chokepoint enforces the durable fill barrier."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException


@pytest.fixture
def trading_gate(monkeypatch):
    from api import trading

    monkeypatch.setattr(trading, "app_state", SimpleNamespace(risk_manager=object()))

    async def broker_call(_user_id, method, *_args, **_kwargs):
        return {"equity": 100_000} if method == "get_account_info" else []

    risk_manager = SimpleNamespace()
    resolution = SimpleNamespace(isolated=False, broker=object())
    monkeypatch.setattr(trading, "_user_broker_call", broker_call)
    monkeypatch.setattr(trading, "_resolve_account", lambda _user: _async_value(resolution))
    monkeypatch.setattr(trading, "_risk_authority_for", lambda _resolution, _gates: _async_value(risk_manager))
    return trading


async def _async_value(value):
    return value


@pytest.mark.unit
@pytest.mark.asyncio
async def test_shared_rest_route_refuses_symbol_with_unreconciled_fill(trading_gate, monkeypatch):
    from execution import unreconciled_fills

    def blocked(_symbol):
        raise unreconciled_fills.UnreconciledFillBlocked("XAU_USD has unresolved fill ord-1")

    monkeypatch.setattr(unreconciled_fills, "ensure_symbol_unblocked", blocked)
    order = trading_gate.OrderRequest(symbol="XAU_USD", side="buy", quantity=0.1)
    gates = []
    with pytest.raises(HTTPException) as exc:
        await trading_gate._apply_risk_checks(order, "user-1", gates)
    assert exc.value.status_code == 403
    assert "ord-1" in str(exc.value.detail)
    assert gates[-1]["gate"] == "unreconciled_fill"
    assert gates[-1]["decision"] == "refuse"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_shared_rest_route_fails_closed_when_store_is_unavailable(trading_gate, monkeypatch):
    from execution import unreconciled_fills

    def unavailable(_symbol):
        raise unreconciled_fills.UnreconciledFillStoreUnavailable("store unavailable")

    monkeypatch.setattr(unreconciled_fills, "ensure_symbol_unblocked", unavailable)
    order = trading_gate.OrderRequest(symbol="XAU_USD", side="buy", quantity=0.1)
    with pytest.raises(HTTPException) as exc:
        await trading_gate._apply_risk_checks(order, "user-1", [])
    assert exc.value.status_code == 503
