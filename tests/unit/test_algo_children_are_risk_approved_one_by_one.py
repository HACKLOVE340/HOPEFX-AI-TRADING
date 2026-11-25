"""Every algo child is re-approved by the risk manager; a refusal stops the algo.

The owner's decision for SmartRouter's algo path (steps A and E):

* **A.** Each child slice is sized afresh through the SAME
  ``RiskManager.size_order`` a normal order uses. It is not a carved-out
  allowance, and the parent's token is not reused. A child above the fresh
  approved size, or one the manager sizes at zero, is refused in EVERY
  invariant mode, not only ``enforce``. The child carries the fresh token and
  the parent's ``decision_id``.
* **E.** Each child re-reads the kill switch (``RiskManager._kill_switch_refusal``)
  and the risk halt (``_halt`` / ``_trading_halted``), which are the first two
  checks of ``validate_trade``.
* A mid-algo refusal leaves a clean, accurately reported partial state. The
  algo stops, its status is ``partial`` (not ``completed``), and the refused
  slice is never sent again. That includes the last slice, which used to send
  ``remaining_quantity`` and so resent the refused quantity.

These tests run the real ``TWAPOrder.run()`` against a real ``RiskManager``.
Each refusal comes from a real cause: the measured data quality drops, the
global kill switch is activated, or the manager halts. The TWAP is driven
directly because the router still refuses to launch an algo by itself
(step 0) until the child path is complete.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit

MODES = ["off", "monitor", "enforce"]


class _Orch:
    """A data orchestrator whose tick is fresh; its confidence can be lowered."""

    def __init__(self) -> None:
        self.confidence = 0.95
        self.age_s = 0.0
        self.reads = 0

    def get_latest_tick(self, symbol: str = "XAU_USD"):
        self.reads += 1
        return SimpleNamespace(
            symbol=symbol,
            timestamp=datetime.fromtimestamp(time.time() - self.age_s, tz=timezone.utc),
            bid=2399.9,
            ask=2400.1,
            mid=2400.0,
            spread=0.2,
            confidence=self.confidence,
        )

    def get_ml_features(self, symbol: str = "XAU_USD"):
        return {}


class _Venue:
    """Fills every order; runs *after_fill(n)* after the n-th fill."""

    def __init__(self, after_fill=None) -> None:
        self.calls: list[dict] = []
        self._after_fill = after_fill

    async def place_order(self, req):
        self.calls.append(dict(req))
        n = len(self.calls)
        result = {"status": "filled", "order_id": f"v-{n}", "fill_price": 2400.0, "quantity": req["quantity"]}
        if self._after_fill is not None:
            self._after_fill(n)
        return result


@pytest.fixture(autouse=True)
def _fast_sleep(monkeypatch):
    real_sleep = asyncio.sleep

    async def no_wait(_delay, *a, **k):
        await real_sleep(0)

    monkeypatch.setattr("execution.algo_orders.asyncio.sleep", no_wait)


@pytest.fixture(autouse=True)
def _clean_tokens_and_switch():
    from kill_switch import kill_switch as switch
    from risk import approval_tokens

    approval_tokens.reset_for_testing()
    switch.reset_for_testing()
    yield
    switch.reset_for_testing()
    approval_tokens.reset_for_testing()


def _wired(after_fill=None):
    from execution.algo_orders import AlgoOrderManager
    from execution.position_tracker import PositionTracker
    from execution.smart_router import AlgoExecutionContext, SmartRouter
    from risk.manager import RiskConfig, RiskManager

    orch = _Orch()
    rm = RiskManager(config=RiskConfig(), orchestrator=orch, initial_balance=1_000_000)
    router = SmartRouter(
        algo_manager=AlgoOrderManager(),
        algo_context=AlgoExecutionContext(risk_manager=rm, data_orchestrator=orch, fill_sink=PositionTracker()),
    )
    venue = _Venue(after_fill)
    router.add_broker("primary", venue)
    return router, venue, rm, orch


def _parent(router, direction="long", quantity=12.0):
    return router._open_algo_parent(
        {
            "symbol": "XAU_USD",
            "direction": direction,
            "quantity": quantity,
            "decision_id": "d-parent",
            "confidence": 0.9,
            "probability": 0.8,
        }
    )


def _twap(router, parent, side="BUY", slices=10):
    """The real TWAP, its children sent straight to the router's child fn.

    Until step D this needed an adapter (the TWAP calls with keywords, and the
    child fn took one dict). Now the router's own fn is the submit fn.
    """
    from execution.algo_orders import TWAPOrder

    order = TWAPOrder(
        symbol=parent.symbol,
        side=side,
        total_quantity=parent.total_quantity,
        duration_seconds=1.0,
        num_slices=slices,
        strategy_id=parent.key,
        broker_submit_fn=router._submit_child_order,
    )
    parent.algo_id = order.algo_id
    return order


def _child_call(router, child: dict):
    """One child in the keyword shape ``AlgoOrder._submit_child`` uses."""
    return router._submit_child_order(
        symbol=child.get("symbol"),
        side=child.get("side"),
        quantity=child.get("quantity"),
        order_type="MARKET",
        metadata={"algo_id": child.get("algo_id"), "strategy_id": child.get("strategy_id")},
    )


@pytest.mark.parametrize("mode", MODES)
def test_the_fourth_slice_is_refused_and_the_algo_stops_partial(monkeypatch, mode):
    """3 of 10 slices are sent, the 4th is refused, and nothing is retried."""
    from execution.algo_orders import AlgoStatus

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    holder = {}

    def degrade(n):
        if n == 3:
            holder["orch"].confidence = 0.10  # measured data quality collapses

    router, venue, rm, orch = _wired(after_fill=degrade)
    holder["orch"] = orch
    parent = _parent(router)
    order = _twap(router, parent)

    report = asyncio.run(order.run())

    assert len(venue.calls) == 3
    assert [c["quantity"] for c in venue.calls] == [pytest.approx(1.2)] * 3
    assert report.status is AlgoStatus.PARTIAL
    assert report.status is not AlgoStatus.COMPLETED
    assert report.filled_quantity == pytest.approx(3.6)
    assert report.num_child_orders == 4, "the refused slice was retried or more slices were tried"
    assert [c.status for c in report.child_orders] == ["filled", "filled", "filled", "rejected"]
    assert "data_quality" in report.stop_reason
    # Each sent child carried its OWN fresh token and the parent's decision.
    tokens = [c["risk_approval_token"] for c in venue.calls]
    assert len(set(tokens)) == 3 and all(t.startswith("rat-") for t in tokens)
    assert {c["decision_id"] for c in venue.calls} == {"d-parent"}


@pytest.mark.parametrize("mode", MODES)
def test_the_kill_switch_after_slice_two_stops_the_rest(monkeypatch, mode):
    from execution.algo_orders import AlgoStatus
    from kill_switch import kill_switch as switch

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)

    def trip(n):
        if n == 2:
            switch.activate("operator halt mid-algo")

    router, venue, _rm, _orch = _wired(after_fill=trip)
    order = _twap(router, _parent(router))

    report = asyncio.run(order.run())

    assert len(venue.calls) == 2
    assert report.status is AlgoStatus.PARTIAL
    assert report.filled_quantity == pytest.approx(2.4)
    assert report.num_child_orders == 3
    assert report.child_orders[-1].status == "rejected"
    assert report.stop_reason.startswith("algo_child:kill_switch")


@pytest.mark.parametrize("mode", MODES)
def test_a_risk_halt_mid_algo_stops_the_rest(monkeypatch, mode):
    from execution.algo_orders import AlgoStatus

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    holder = {}

    def halt(n):
        if n == 1:
            holder["rm"]._trading_halted = True

    router, venue, rm, _orch = _wired(after_fill=halt)
    holder["rm"] = rm
    order = _twap(router, _parent(router))

    report = asyncio.run(order.run())

    assert len(venue.calls) == 1
    assert report.status is AlgoStatus.PARTIAL
    assert report.stop_reason.startswith("algo_child:halted")


@pytest.mark.parametrize("mode", MODES)
def test_a_child_above_the_fresh_approved_size_is_refused(monkeypatch, mode):
    """The fresh size, not the parent's, bounds each child."""
    from execution.algo_orders import AlgoStatus

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    router, venue, rm, _orch = _wired()
    fresh = rm.size_order(
        SimpleNamespace(
            symbol="XAU_USD",
            direction="long",
            confidence=0.9,
            probability=0.8,
            tick_mid=2400.0,
            tick_spread=0.2,
            tick_ts=time.time(),
        )
    ).quantity
    parent = _parent(router, quantity=fresh * 2.5)
    order = _twap(router, parent, slices=1)  # one slice of 2.5x the approved size

    report = asyncio.run(order.run())

    assert venue.calls == []
    assert report.status is AlgoStatus.REFUSED
    assert "exceeds_fresh_size" in report.stop_reason


@pytest.mark.parametrize("mode", MODES)
def test_a_short_parent_sends_short_children(monkeypatch, mode):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    router, venue, rm, _orch = _wired()
    sized_directions: list[str] = []
    real_size_order = rm.size_order

    def spy(signal, *a, **k):
        sized_directions.append(signal.direction)
        return real_size_order(signal, *a, **k)

    rm.size_order = spy
    parent = _parent(router, direction="short")
    order = _twap(router, parent, side="SELL", slices=2)

    asyncio.run(order.run())

    assert len(venue.calls) == 2
    assert {c["direction"] for c in venue.calls} == {"short"}
    assert sized_directions == ["short", "short"]


@pytest.mark.parametrize("side", ["", None, "UNKNOWN", "BUY"])
def test_a_child_whose_side_is_missing_or_contradicts_the_parent_is_refused(side):
    router, venue, _rm, _orch = _wired()
    parent = _parent(router, direction="short")
    parent.algo_id = "a-1"

    result = asyncio.run(
        _child_call(
            router, {"symbol": "XAU_USD", "side": side, "quantity": 1.2, "algo_id": "a-1", "strategy_id": parent.key}
        )
    )

    assert result["status"] == "rejected"
    assert venue.calls == []


@pytest.mark.parametrize("field,value", [("symbol", ""), ("symbol", "EUR_USD"), ("quantity", 0.0), ("quantity", None)])
def test_a_child_without_a_valid_symbol_or_quantity_is_refused(field, value):
    router, venue, _rm, _orch = _wired()
    parent = _parent(router)
    parent.algo_id = "a-1"
    child = {"symbol": "XAU_USD", "side": "BUY", "quantity": 1.2, "algo_id": "a-1", "strategy_id": parent.key}
    child[field] = value

    result = asyncio.run(_child_call(router, child))

    assert result["status"] == "rejected"
    assert venue.calls == []


def test_a_child_from_another_routers_algo_is_refused():
    """The last router built used to receive every router's children (singleton)."""
    router, venue, _rm, _orch = _wired()

    result = asyncio.run(
        _child_call(
            router,
            {"symbol": "XAU_USD", "side": "BUY", "quantity": 1.2, "algo_id": "foreign", "strategy_id": "foreign"},
        )
    )

    assert result["status"] == "rejected"
    assert result["reason"].startswith("algo_child:unknown_parent")
    assert venue.calls == []


def test_a_router_built_without_a_manager_does_not_rewire_the_shared_singleton():
    from execution.algo_orders import get_algo_manager
    from execution.smart_router import SmartRouter

    shared = get_algo_manager()
    before = shared._broker_submit
    router = SmartRouter()

    assert router._algo is not shared
    assert shared._broker_submit is before


def test_a_router_without_an_algo_context_refuses_every_child():
    from execution.smart_router import SmartRouter

    router = SmartRouter()
    venue = _Venue()
    router.add_broker("primary", venue)

    result = asyncio.run(_child_call(router, {"symbol": "XAU_USD", "side": "BUY", "quantity": 1.2, "algo_id": "a"}))

    assert result["status"] == "rejected"
    assert venue.calls == []
