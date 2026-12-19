"""A large order the router cannot run as an algo is refused, not silently dropped.

`SmartRouter.route_and_execute` handed every order at or above
``ALGO_LARGE_ORDER_THRESHOLD`` to ``AlgoOrderManager.submit_auto`` and returned
``{"status": "algo_submitted"}`` at once. Measured on the pre-fix tree
(2026-11-24):

* the parent's risk-approval token was never checked, so in enforce mode an
  order with no token, or a forged one, was still "accepted" as ``algo_submitted``;
* the background TWAP task called ``_submit_child_order`` with keywords while it
  took one dict, so it died with ``TypeError`` before any child was sent (the
  broker was called 0 times) and nobody retrieved the exception;
* nothing read ``_pending_algo_orders``, so no fill could ever be booked.

Owner decision, step 0: refuse the order explicitly with
``algo_delegation_disabled:<detail>``. Nothing is sent, so both callers must read
the refusal as terminal (no direct fallback, no reconciliation): the root
engine's fallback path through `_router_refusal_is_terminal`, and
`execution/hopefx_engine.py`'s ``else`` branch, which counts it as a rejection.
An unverified ``is_unwind`` label does not exempt an order from these checks.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

pytestmark = pytest.mark.unit


class _Broker:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def place_order(self, req):
        self.calls.append(dict(req))
        return {"status": "filled", "order_id": "v-1", "fill_price": 2400.0, "quantity": req["quantity"]}


def _router():
    from execution.algo_orders import AlgoOrderManager
    from execution.smart_router import SmartRouter

    manager = AlgoOrderManager()
    router = SmartRouter(algo_manager=manager)
    broker = _Broker()
    router.add_broker("primary", broker)
    return router, broker, manager


def _large(token="rat-large", **extra):
    from execution.smart_router import _ALGO_LARGE_THRESHOLD

    order = {
        "symbol": "XAU_USD",
        "direction": "long",
        "quantity": _ALGO_LARGE_THRESHOLD + 2.0,
        "order_type": "market",
        "mid_price": 2400.0,
        "bid": 2399.9,
        "ask": 2400.1,
        "spread": 0.2,
        "risk_approval_token": token,
        "decision_id": "d-1",
    }
    order.update(extra)
    return order


@pytest.mark.parametrize("mode", ["monitor", "enforce"])
@pytest.mark.parametrize("token", ["rat-large", "", "rat-forged"])
def test_a_large_order_is_refused_and_nothing_is_sent(monkeypatch, mode, token):
    from risk import approval_tokens

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    approval_tokens.reset_for_testing()
    approval_tokens.issue("rat-large", "XAU_USD", "long", 12.0)
    router, broker, manager = _router()
    manager.submit_auto = AsyncMock(side_effect=AssertionError("no algo may be launched"))

    async def run():
        result = await router.route_and_execute(_large(token))
        await asyncio.sleep(0.05)  # give any background task a chance to send
        return result

    result = asyncio.run(run())

    assert result["status"] == "rejected"
    assert result["reason"].startswith("algo_delegation_disabled:")
    assert result["broker"] == "none"
    assert broker.calls == []
    manager.submit_auto.assert_not_called()
    assert router._pending_algo_orders == {}
    approval_tokens.reset_for_testing()


def test_unverified_unwind_is_subject_to_large_order_refusal(monkeypatch):
    from risk import approval_tokens

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", "enforce")
    approval_tokens.reset_for_testing()
    order = _large("rat-unwind", is_unwind=True)
    approval_tokens.issue("rat-unwind", "XAU_USD", "long", order["quantity"])
    router, broker, _ = _router()

    result = asyncio.run(router.route_and_execute(order))

    assert result["status"] == "rejected"
    assert result["reason"].startswith("algo_delegation_disabled:")
    assert broker.calls == []
    approval_tokens.reset_for_testing()


def test_the_root_engine_reads_the_refusal_as_terminal():
    from hopefx_engine import _router_refusal_is_terminal

    assert _router_refusal_is_terminal("algo_delegation_disabled:large_order:qty=12.00")


def test_the_root_engine_places_no_direct_order_after_the_refusal(monkeypatch):
    """The real router behind the real fallback path: no direct send."""
    import execution.smart_router as sr
    from hopefx_engine import HopeFXEngine

    monkeypatch.setattr(sr, "_ALGO_LARGE_THRESHOLD", 0.5)
    router, venue, _ = _router()

    class _Direct:
        def __init__(self) -> None:
            self.orders: list[dict] = []

        def get_positions(self):
            return []

        def place_order(self, **kwargs):
            self.orders.append(kwargs)
            return {"status": "filled", "fill_price": 1.0, "filled_quantity": 1.0}

    direct = _Direct()
    booked: list = []
    e = HopeFXEngine.__new__(HopeFXEngine)
    e._execution_engine = None
    e._smart_router = router
    e._broker = direct
    e.trading_mode = "live"
    e.broker_name = "spy"
    e._risk_manager = SimpleNamespace(
        size_order=lambda d: SimpleNamespace(
            quantity=1.0, stop_loss_usd=0.9, take_profit_usd=1.1, reject_reason=None, risk_approval_token="rat-x"
        ),
        notify_position_opened=lambda *a, **k: booked.append(a),
        notify_position_closed=lambda *a, **k: None,
    )
    e._trade_logger = SimpleNamespace(log_fill=lambda *a, **k: booked.append(k))
    e._position_tracker = None
    e._oms = None
    e._order_listeners = []
    monkeypatch.setattr("kill_switch.KillSwitch.is_active", lambda self: False)

    decision = SimpleNamespace(action="long", confidence=0.9, reason="test", decision_id="d-1")
    asyncio.run(e._execute_decision(decision, price=2400.0, symbol="XAU_USD"))

    assert direct.orders == []
    assert venue.calls == []
    assert booked == []


def test_the_execution_engine_counts_the_refusal_as_a_rejection(monkeypatch):
    from datetime import datetime, timezone

    from execution.hopefx_engine import ExecutionSignal, HopeFXEngine

    router, broker, _ = _router()
    engine = HopeFXEngine.__new__(HopeFXEngine)
    engine._router = router
    engine._shadow = SimpleNamespace(on_signal=lambda **k: None)
    engine._lineage = SimpleNamespace(record_signal=lambda **k: None)
    engine._reject_count = 0
    engine._on_fill = AsyncMock(side_effect=AssertionError("nothing filled"))
    rejections: list[str] = []
    engine._record_rejection = lambda signal, reason: rejections.append(reason)

    signal = ExecutionSignal(
        signal_id="s-1",
        symbol="XAU_USD",
        direction="long",
        confidence=0.9,
        probability=0.7,
        tick_mid=2400.0,
        tick_bid=2399.9,
        tick_ask=2400.1,
        tick_spread=0.2,
        tick_timestamp=datetime.now(timezone.utc),
        features={},
        features_hash="h",
        data_quality=0.9,
        sentiment_score=0.0,
        impact_score=0.0,
        lineage_id="l-1",
    )
    sized = SimpleNamespace(quantity=_large()["quantity"], risk_approval_token="rat-large")

    asyncio.run(engine._route_and_execute(signal, sized))

    assert engine._reject_count == 1
    assert len(rejections) == 1 and rejections[0].startswith("algo_delegation_disabled:")
    assert broker.calls == []
