"""Caller-provided unwind labels cannot grant a risk-control exemption."""

from unittest.mock import AsyncMock

import pytest

from execution.smart_router import SmartRouter, _ALGO_LARGE_THRESHOLD
from risk import approval_tokens

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clean_tokens(monkeypatch):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", "off")
    approval_tokens.reset_for_testing()
    yield
    approval_tokens.reset_for_testing()


def request(**updates):
    order = {
        "symbol": "XAUUSD",
        "direction": "long",
        "quantity": 1.0,
        "mid_price": 2000.0,
        "spread": 0.0,
        "is_unwind": True,
    }
    order.update(updates)
    order.update(decision_id="decision", risk_approval_token="rat-unwind")
    assert approval_tokens.issue("rat-unwind", order["symbol"], order["direction"], order["quantity"])
    return order


@pytest.mark.asyncio
async def test_unverified_unwind_does_not_bypass_blackout():
    router = SmartRouter()
    broker = AsyncMock()
    router.add_broker("live", broker)
    result = await router.route_and_execute(request(sentiment=1.0))
    assert result["status"] == "rejected"
    assert result["reason"].startswith("sentiment_blackout:")
    broker.place_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_unverified_unwind_does_not_bypass_standing_limits(monkeypatch):
    import core.live_order_gate as gate

    check = AsyncMock(return_value="engine_limit:refused")
    monkeypatch.setattr(gate, "engine_order_refusal", check)
    router = SmartRouter()
    broker = AsyncMock()
    router.add_broker("live", broker)
    result = await router.route_and_execute(request())
    assert result["reason"] == "engine_limit:refused"
    check.assert_awaited_once()
    broker.place_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_tagged_order_that_passes_ordinary_controls_can_execute(monkeypatch):
    import core.live_order_gate as gate

    check = AsyncMock(return_value=None)
    monkeypatch.setattr(gate, "engine_order_refusal", check)
    router = SmartRouter()
    broker = AsyncMock()
    broker.place_order.return_value = {
        "status": "filled",
        "order_id": "fill-1",
        "fill_price": 2000.0,
        "quantity": 1.0,
    }
    router.add_broker("live", broker)
    result = await router.route_and_execute(request())
    assert result["status"] == "filled"
    check.assert_awaited_once()
    broker.place_order.assert_awaited_once()


@pytest.mark.asyncio
async def test_unverified_unwind_cannot_bypass_large_order_refusal(monkeypatch):
    import core.live_order_gate as gate

    monkeypatch.setattr(gate, "engine_order_refusal", AsyncMock(return_value=None))
    router = SmartRouter()
    broker = AsyncMock()
    router.add_broker("live", broker)
    result = await router.route_and_execute(request(quantity=_ALGO_LARGE_THRESHOLD + 1))
    assert result["reason"].startswith("algo_delegation_disabled:")
    broker.place_order.assert_not_awaited()
