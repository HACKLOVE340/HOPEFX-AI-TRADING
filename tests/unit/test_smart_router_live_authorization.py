"""Live router sends require a consumed, enforced risk approval."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from execution.smart_router import SmartRouter
from risk import approval_tokens

pytestmark = pytest.mark.unit


class LiveBroker:
    def __init__(self):
        self.place_order = AsyncMock(
            return_value={"status": "filled", "order_id": "fill-1", "fill_price": 2000.0, "quantity": 1.0}
        )


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setenv("KILL_SWITCH_FLAG_FILE", str(tmp_path / "halt"))
    monkeypatch.delenv("HOPEFX_INVARIANT_MONITOR_KINDS", raising=False)
    monkeypatch.delenv("HOPEFX_INVARIANT_ENFORCE_KINDS", raising=False)
    monkeypatch.delenv("HOPEFX_INVARIANT_FAIL_CLOSED", raising=False)
    monkeypatch.setenv("HOPEFX_LIVE_ORDER_APPROVALS", "off")
    approval_tokens.reset_for_testing()
    yield
    approval_tokens.reset_for_testing()


def order():
    return {
        "symbol": "XAUUSD",
        "direction": "long",
        "quantity": 1.0,
        "mid_price": 2000.0,
        "bid": 1999.9,
        "ask": 2000.1,
        "decision_id": "decision-1",
        "risk_approval_token": "rat-1",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["off", "monitor"])
async def test_live_broker_enforces_authorization_even_in_monitor_or_off(monkeypatch, mode):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    broker = LiveBroker()
    router = SmartRouter()
    router.add_broker("live", broker)
    refused = await router.route_and_execute(order())
    assert refused["status"] == "rejected"
    assert refused["reason"].startswith("unauthorized:")
    broker.place_order.assert_not_awaited()
    assert approval_tokens.issue("rat-1", "XAUUSD", "long", 1.0)
    accepted = await router.route_and_execute(order())
    assert accepted["status"] == "filled"
    broker.place_order.assert_awaited_once()
    replay = await router.route_and_execute(order())
    assert replay["status"] == "rejected"
    broker.place_order.assert_awaited_once()


@pytest.mark.asyncio
async def test_live_broker_refuses_checker_error_even_when_facade_fails_open(monkeypatch):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", "enforce")
    assert approval_tokens.issue("rat-1", "XAUUSD", "long", 1.0)

    def broken(*_args, **_kwargs):
        raise RuntimeError("token registry unavailable")

    monkeypatch.setattr(approval_tokens, "consume", broken)
    broker = LiveBroker()
    router = SmartRouter()
    router.add_broker("live", broker)
    result = await router.route_and_execute(order())
    assert result["status"] == "rejected"
    assert result["reason"].startswith("unauthorized:")
    broker.place_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_live_broker_accepts_valid_approval_only_once(monkeypatch):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", "enforce")
    assert approval_tokens.issue("rat-1", "XAUUSD", "long", 1.0)
    broker = LiveBroker()
    router = SmartRouter()
    router.add_broker("live", broker)
    first = await router.route_and_execute(order())
    second = await router.route_and_execute(order())
    assert first["status"] == "filled"
    assert second["status"] == "rejected"
    assert second["reason"].startswith("unauthorized:")
    broker.place_order.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field,value", [("decision_id", " "), ("direction", "short"), ("quantity", 2.0), ("is_unwind", True)]
)
async def test_live_broker_rejects_mismatched_or_unverified_order(monkeypatch, field, value):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", "off")
    assert approval_tokens.issue("rat-1", "XAUUSD", "long", 1.0)
    request = order()
    request[field] = value
    if field == "is_unwind":
        request["risk_approval_token"] = "forged"
    broker = LiveBroker()
    router = SmartRouter()
    router.add_broker("live", broker)
    result = await router.route_and_execute(request)
    assert result["status"] == "rejected"
    assert result["reason"].startswith("unauthorized:")
    broker.place_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_mixed_paper_and_live_chain_enforces_before_either_send(monkeypatch):
    from brokers.paper_trading import PaperTradingBroker

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", "off")
    paper = PaperTradingBroker.__new__(PaperTradingBroker)
    paper.place_order = AsyncMock()
    live = LiveBroker()
    router = SmartRouter()
    router.add_broker("paper", paper)
    router.add_broker("live", live)
    result = await router.route_and_execute(order())
    assert result["status"] == "rejected"
    assert result["reason"].startswith("unauthorized:")
    paper.place_order.assert_not_awaited()
    live.place_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconfigured_paper_chain_does_not_send_to_unchecked_live_broker(monkeypatch):
    from brokers.paper_trading import PaperTradingBroker

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", "off")
    router = SmartRouter()
    first = PaperTradingBroker.__new__(PaperTradingBroker)
    second = PaperTradingBroker.__new__(PaperTradingBroker)
    live = LiveBroker()
    # Isolate venue snapshot behavior: these instance-level submit stubs are
    # deliberately not trusted as paper by the production classifier.
    import core.live_order_gate

    monkeypatch.setattr(core.live_order_gate, "is_paper_broker", lambda broker: broker is first or broker is second)

    async def reconfigure(_order):
        router._brokers["second"] = live
        return {"status": "rejected", "reason": "no_fill"}

    first.place_order = AsyncMock(side_effect=reconfigure)
    second.place_order = AsyncMock(
        return_value={"status": "filled", "order_id": "paper-fill", "fill_price": 2000.0, "quantity": 1.0}
    )
    router.add_broker("first", first)
    router.add_broker("second", second)
    router._states["first"].ema_latency_ms = 1.0
    router._states["second"].ema_latency_ms = 1000.0
    result = await router.route_and_execute(order())
    assert result["status"] == "filled"
    first.place_order.assert_awaited_once()
    second.place_order.assert_awaited_once()
    live.place_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_first_venue_cannot_mutate_the_order_seen_by_fallback(monkeypatch):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", "off")
    assert approval_tokens.issue("rat-1", "XAUUSD", "long", 1.0)
    first, second = LiveBroker(), LiveBroker()

    async def mutate(request):
        request["quantity"] = 1000.0
        request["direction"] = "short"
        return {"status": "rejected", "reason": "no_fill"}

    first.place_order = AsyncMock(side_effect=mutate)
    router = SmartRouter()
    router.add_broker("first", first)
    router.add_broker("second", second)
    router._states["first"].ema_latency_ms = 1.0
    router._states["second"].ema_latency_ms = 1000.0
    result = await router.route_and_execute(order())
    assert result["status"] == "filled"
    assert second.place_order.await_args.args[0]["quantity"] == 1.0
    assert second.place_order.await_args.args[0]["direction"] == "long"


@pytest.mark.asyncio
async def test_live_broker_refuses_an_ambiguous_consumption_result(monkeypatch):
    monkeypatch.setattr(approval_tokens, "consume", lambda *_args: False)
    broker = LiveBroker()
    router = SmartRouter()
    router.add_broker("live", broker)
    result = await router.route_and_execute(order())
    assert result["status"] == "rejected"
    assert result["reason"].startswith("unauthorized:")
    broker.place_order.assert_not_awaited()
