# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Control outages must never authorize broker work (issue #329)."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest

from tests.unit.test_router_authorization_gate import _order, _router_with_broker

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _allow_clean_durable_fill_store(monkeypatch):
    from execution import unreconciled_fills

    monkeypatch.setattr(unreconciled_fills, "ensure_symbol_unblocked", lambda _symbol: None)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["off", "monitor", "enforce"])
@pytest.mark.parametrize("error", [RuntimeError, ImportError, AttributeError])
async def test_router_authorization_exception_never_submits(monkeypatch, mode, error):
    from invariants import enforcement

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    check = Mock(side_effect=error("injected control outage"))
    monkeypatch.setattr(enforcement, "enforce_order_authorization", check)
    router = _router_with_broker()

    result = await router.route_and_execute(_order(risk_approval_token="rat-1", decision_id="dec-1"))

    check.assert_called_once()
    assert result == {"status": "rejected", "reason": "unauthorized:check_failed", "broker": "none"}
    router._brokers["b1"].place_order.assert_not_awaited()
    assert router._total_filled == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["off", "monitor", "enforce"])
@pytest.mark.parametrize("control", ["enforce_order_authorization", "enforce_human_approval"])
@pytest.mark.parametrize("error", [RuntimeError, ImportError, AttributeError])
async def test_oms_control_exception_preserves_created_order(monkeypatch, mode, control, error):
    import kill_switch
    from execution.oms import OrderLifecycleManager, OrderStatus
    from invariants import enforcement

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    monkeypatch.setattr(kill_switch, "KillSwitch", lambda: Mock(is_active=lambda: False))
    # The token must be one sizing issued for this order (RISK-AUD-04).
    from risk import approval_tokens

    approval_tokens.issue("rat-1", "XAUUSD", "BUY", 1.0)
    check = Mock(side_effect=error("injected control outage"))
    monkeypatch.setattr(enforcement, control, check)
    oms = OrderLifecycleManager()
    broker = Mock(place_order=AsyncMock(return_value={"status": "accepted"}))
    oms._broker = broker
    submit = AsyncMock(wraps=oms._async_submit)
    monkeypatch.setattr(oms, "_async_submit", submit)
    order = oms.create_order(
        symbol="XAUUSD",
        side="BUY",
        order_type="MARKET",
        quantity=Decimal("1"),
        risk_approval_token="rat-1",
        decision_id="dec-1",
    )
    updated_at = order.updated_at

    assert oms.submit_order(order.id) is False
    await asyncio.sleep(0)

    check.assert_called_once_with(order)
    assert order.status is OrderStatus.CREATED
    assert order.updated_at == updated_at
    assert order.id not in oms.active_orders
    submit.assert_not_called()
    broker.place_order.assert_not_awaited()
