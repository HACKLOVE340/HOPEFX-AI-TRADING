"""An algo's child fills book ONE position per parent order, never one per child.

Owner decision, step C. Nothing read ``_pending_algo_orders``, so no child fill
was ever booked. Now:

* The first confirmed child fill opens the position. The parent's stop and
  target are applied once, and ``notify_position_opened`` is called exactly once.
* Every later fill increments that same position through
  ``PositionTracker.update_position``. Its ``entry_price`` is recomputed as the
  volume-weighted average of the fills.
* If booking raises after a confirmed fill, the router still returns the fill
  (so the algo counts it and never reads it as an unknown outcome), logs at
  CRITICAL, and refuses the next child.

Runs the real ``TWAPOrder.run()`` against a real ``RiskManager`` and a real
``PositionTracker``.
"""

from __future__ import annotations

import asyncio
import logging

import pytest

from tests.unit.test_algo_children_are_risk_approved_one_by_one import MODES, _Orch, _parent, _twap

pytestmark = pytest.mark.unit


class _PricedVenue:
    """Fills every order at the next price in *prices*."""

    def __init__(self, prices) -> None:
        self.prices = list(prices)
        self.calls: list[dict] = []

    async def place_order(self, req):
        self.calls.append(dict(req))
        price = self.prices[(len(self.calls) - 1) % len(self.prices)]
        return {
            "status": "filled",
            "order_id": f"v-{len(self.calls)}",
            "fill_price": price,
            "quantity": req["quantity"],
        }


@pytest.fixture(autouse=True)
def _fast_sleep(monkeypatch):
    real_sleep = asyncio.sleep

    async def no_wait(_delay, *a, **k):
        await real_sleep(0)

    monkeypatch.setattr("execution.algo_orders.asyncio.sleep", no_wait)


@pytest.fixture(autouse=True)
def _clean_tokens():
    from risk import approval_tokens

    approval_tokens.reset_for_testing()
    yield
    approval_tokens.reset_for_testing()


def _wired(prices=(2400.0,), tracker=None):
    from execution.algo_orders import AlgoOrderManager
    from execution.position_tracker import PositionTracker
    from execution.smart_router import AlgoExecutionContext, SmartRouter
    from risk.manager import RiskConfig, RiskManager

    orch = _Orch()
    rm = RiskManager(config=RiskConfig(), orchestrator=orch, initial_balance=1_000_000)
    tracker = tracker if tracker is not None else PositionTracker()
    router = SmartRouter(
        algo_manager=AlgoOrderManager(),
        algo_context=AlgoExecutionContext(risk_manager=rm, data_orchestrator=orch, fill_sink=tracker),
    )
    venue = _PricedVenue(prices)
    router.add_broker("primary", venue)
    return router, venue, rm, tracker


def _with_stops(router, direction="long"):
    parent = _parent(router, direction=direction)
    parent.stop_loss = 2350.0 if direction == "long" else 2450.0
    parent.take_profit = 2500.0 if direction == "long" else 2300.0
    return parent


@pytest.mark.parametrize("mode", MODES)
def test_ten_child_fills_book_one_position_at_the_vwap(monkeypatch, mode):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    prices = [2400.0, 2401.0, 2402.0, 2403.0, 2404.0]
    router, venue, rm, tracker = _wired(prices)
    opened: list[str] = []
    real_notify = rm.notify_position_opened
    rm.notify_position_opened = lambda symbol: (opened.append(symbol), real_notify(symbol))[1]
    rm._state.open_positions = 0
    parent = _with_stops(router)
    order = _twap(router, parent)

    report = asyncio.run(order.run())

    assert len(venue.calls) == 10
    positions = tracker.get_all_positions()
    assert len(positions) == 1, f"{len(positions)} positions were booked for one parent order"
    pos = positions[0]
    fills = [(c["quantity"], prices[i % len(prices)]) for i, c in enumerate(venue.calls)]
    total = sum(q for q, _ in fills)
    vwap = sum(q * p for q, p in fills) / total
    assert pos.quantity == pytest.approx(12.0)
    assert pos.quantity == pytest.approx(report.filled_quantity)
    assert pos.entry_price == pytest.approx(vwap)
    assert pos.side == "long"
    assert (pos.stop_loss, pos.take_profit) == (2350.0, 2500.0)
    assert opened == ["XAU_USD"], "notify_position_opened must be called exactly once per parent"
    # The broker's fill statistics are recorded once per child, not twice.
    assert router._states["primary"].total_fills == 10


def test_a_short_parent_books_a_short_position():
    router, venue, _rm, tracker = _wired()
    order = _twap(router, _with_stops(router, "short"), side="SELL", slices=3)

    asyncio.run(order.run())

    (pos,) = tracker.get_all_positions()
    assert pos.side == "short"
    assert pos.quantity == pytest.approx(12.0)
    assert (pos.stop_loss, pos.take_profit) == (2450.0, 2300.0)


@pytest.mark.parametrize("mode", MODES)
def test_the_algos_own_position_counts_against_the_open_position_limit(monkeypatch, mode):
    """Not special-cased: after the first fill, fresh sizing sees one more open position.

    RISK_MAX_OPEN_POSITIONS defaults to 3. With 2 already open, the first child
    opens the 3rd and every later child is refused as max_open_positions:3.
    """
    from execution.algo_orders import AlgoStatus

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    router, venue, rm, tracker = _wired()
    rm._state.open_positions = 2
    order = _twap(router, _with_stops(router))

    report = asyncio.run(order.run())

    assert len(venue.calls) == 1
    assert report.status is AlgoStatus.PARTIAL
    assert "max_open_positions:3" in report.stop_reason
    assert len(tracker.get_all_positions()) == 1


class _FailingTracker:
    """A real tracker whose update raises on the second fill."""

    def __init__(self) -> None:
        from execution.position_tracker import PositionTracker

        self._real = PositionTracker()
        self.updates = 0

    async def add_position(self, position):
        return await self._real.add_position(position)

    async def update_position(self, position_id, **updates):
        self.updates += 1
        raise RuntimeError("tracker store unavailable")

    def get_all_positions(self):
        return self._real.get_all_positions()


@pytest.mark.parametrize("mode", MODES)
def test_a_booking_failure_after_a_fill_returns_the_fill_and_refuses_the_next_child(monkeypatch, mode, caplog):
    from execution.algo_orders import AlgoStatus

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    router, venue, _rm, tracker = _wired(tracker=_FailingTracker())
    order = _twap(router, _with_stops(router))

    with caplog.at_level(logging.CRITICAL, logger="execution.smart_router"):
        report = asyncio.run(order.run())

    assert len(venue.calls) == 2, "the child after a booking failure was sent"
    # The second fill really happened: it is counted, not filed as unknown.
    assert report.filled_quantity == pytest.approx(2.4)
    assert [c.status for c in report.child_orders] == ["filled", "filled", "rejected"]
    assert report.status is AlgoStatus.PARTIAL
    assert "booking_failed" in report.stop_reason
    assert any(r.levelno == logging.CRITICAL and "BOOKING FAILED" in r.getMessage() for r in caplog.records)


def test_a_fill_with_no_sink_wired_is_returned_and_stops_the_algo():
    from execution.algo_orders import AlgoOrderManager
    from execution.smart_router import AlgoExecutionContext, SmartRouter
    from risk.manager import RiskConfig, RiskManager
    from tests.unit.test_algo_children_are_risk_approved_one_by_one import _Orch

    orch = _Orch()
    rm = RiskManager(config=RiskConfig(), orchestrator=orch, initial_balance=1_000_000)
    router = SmartRouter(
        algo_manager=AlgoOrderManager(),
        algo_context=AlgoExecutionContext(risk_manager=rm, data_orchestrator=orch),
    )
    venue = _PricedVenue([2400.0])
    router.add_broker("primary", venue)
    order = _twap(router, _with_stops(router))

    report = asyncio.run(order.run())

    assert len(venue.calls) == 1
    assert report.filled_quantity == pytest.approx(1.2)
    assert "booking_failed" in report.stop_reason


def test_a_failed_first_booking_also_stops_the_algo():
    class _NoAdd(_FailingTracker):
        async def add_position(self, position):
            raise OSError("disk full")

    router, venue, _rm, _tracker = _wired(tracker=_NoAdd())
    order = _twap(router, _with_stops(router))

    report = asyncio.run(order.run())

    assert len(venue.calls) == 1
    assert report.filled_quantity == pytest.approx(1.2)
