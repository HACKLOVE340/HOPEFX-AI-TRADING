"""The engine's fallback order path books what the broker confirmed, not what it asked for.

``hopefx_engine.HopeFXEngine._execute_decision`` (the SmartRouter / direct-broker
fallback, used when ``ExecutionEngine`` is unavailable) had two ways to record
success the venue never confirmed (found 2026-11-11):

* **Requested size booked as filled.** A dict result was read with
  ``result.get("filled_quantity", quantity if status == "filled" else 0)``.
  ``SmartRouter`` verifies and returns the executed size under ``quantity``,
  never ``filled_quantity``, so a 0.4-lot router fill of a 1.0-lot request was
  logged, sized for risk and tracked as 1.0. A direct dict with no executed size
  at all was booked at the requested size.
* **Close-before-reverse never read.** Before reversing, the engine closed the
  opposite position with ``await broker.close_position(symbol)``, ignored the
  answer, told the risk manager the position was closed and placed the reversal.
  OANDA's refusal is ``{"status": "rejected"}``; ``False`` is the bool adapters'.

These drive the real ``_execute_decision`` with the harness of
``test_router_policy_denial_is_terminal.py``.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


class _Router:
    def __init__(self, result: dict) -> None:
        self._result = result

    async def route_and_execute(self, request):
        return self._result


class _Broker:
    def __init__(self, *, place=None, positions=(), close=True) -> None:
        self.orders: list[dict] = []
        self.closes: list[str] = []
        self._place = place
        self._positions = list(positions)
        self._close = close

    def get_positions(self):
        return self._positions

    def close_position(self, symbol):
        self.closes.append(symbol)
        return self._close

    def place_order(self, **kwargs):
        self.orders.append(kwargs)
        return self._place


def _engine(router, broker):
    from hopefx_engine import HopeFXEngine

    e = HopeFXEngine.__new__(HopeFXEngine)
    e._execution_engine = None
    # The live fallback is unreachable while `_execution_binding_is_safe` refuses a live
    # order that has no canonical ExecutionEngine bound to the broker (commit 2c18518f).
    # These tests pin the fallback's own booking rules, so they hold that check open; the
    # refusal itself is pinned in test_router_policy_denial_is_terminal.py by
    # test_a_live_order_without_a_bound_canonical_engine_is_refused.
    e._execution_binding_is_safe = lambda: True
    e._smart_router = router
    e._broker = broker
    e.trading_mode = "live"
    e.broker_name = "spy"
    e.fills: list[dict] = []
    e.closed: list[str] = []
    e.opened: list[str] = []
    e._risk_manager = SimpleNamespace(
        size_order=lambda d: SimpleNamespace(quantity=1.0, stop_loss_usd=0.9, take_profit_usd=1.1, reject_reason=None),
        notify_position_opened=lambda s, *a, **k: e.opened.append(s),
        notify_position_closed=lambda s, *a, **k: e.closed.append(s),
    )
    e._trade_logger = SimpleNamespace(log_fill=lambda **k: e.fills.append(k))
    e._position_tracker = None
    e._oms = None
    e._order_listeners = []
    return e


def _decide(engine, action="long"):
    decision = SimpleNamespace(action=action, confidence=0.9, reason="test")
    asyncio.run(engine._execute_decision(decision, price=1.0, symbol="XAUUSD"))


_NO_VENUE = {"status": "rejected", "reason": "no_brokers_available", "broker": "none"}


class TestTheExecutedSizeIsBooked:
    def test_a_router_fill_books_the_size_the_router_verified(self):
        router_fill = {"status": "filled", "broker": "primary", "fill_price": 1.0, "quantity": 0.4, "order_id": "R-1"}
        engine = _engine(_Router(router_fill), _Broker())

        _decide(engine)

        assert [f["lots"] for f in engine.fills] == [0.4], (
            f"the router verified 0.4 lots and the engine booked {[f['lots'] for f in engine.fills]}"
        )

    def test_a_direct_fill_with_no_executed_size_is_not_booked(self):
        broker = _Broker(place={"status": "filled", "fill_price": 1.0, "order_id": "D-1"})
        engine = _engine(_Router(_NO_VENUE), broker)

        _decide(engine)

        assert len(broker.orders) == 1
        assert engine.fills == [], "a fill with no executed quantity was booked at the requested size"
        assert engine.opened == []

    def test_a_fill_larger_than_the_order_is_not_booked(self):
        broker = _Broker(place={"status": "filled", "fill_price": 1.0, "filled_quantity": 5.0, "order_id": "D-2"})
        engine = _engine(_Router(_NO_VENUE), broker)

        _decide(engine)

        assert engine.fills == []

    def test_a_direct_fill_with_its_executed_size_is_booked(self):
        broker = _Broker(place={"status": "filled", "fill_price": 1.0, "filled_quantity": 1.0, "order_id": "D-3"})
        engine = _engine(_Router(_NO_VENUE), broker)

        _decide(engine)

        assert [f["lots"] for f in engine.fills] == [1.0]
        assert engine.opened == ["XAUUSD"]


def _short():
    return SimpleNamespace(symbol="XAUUSD", side="SELL", quantity=1.0)


class TestTheCloseBeforeAReversalIsRead:
    @pytest.mark.parametrize("refusal", [False, {"status": "rejected", "reason": "MARKET_HALTED"}, None])
    def test_an_unconfirmed_close_stops_the_reversal(self, refusal):
        broker = _Broker(
            positions=[_short()],
            close=refusal,
            place={"status": "filled", "fill_price": 1.0, "filled_quantity": 1.0, "order_id": "D-4"},
        )
        engine = _engine(_Router(_NO_VENUE), broker)

        _decide(engine, action="long")

        assert broker.closes == ["XAUUSD"]
        assert engine.closed == [], f"risk was told the short closed although the broker answered {refusal!r}"
        assert broker.orders == [], "the reversal was placed on top of a short that did not close"

    @pytest.mark.parametrize("confirmation", [True, {"status": "closed"}])
    def test_a_confirmed_close_lets_the_reversal_proceed(self, confirmation):
        broker = _Broker(
            positions=[_short()],
            close=confirmation,
            place={"status": "filled", "fill_price": 1.0, "filled_quantity": 1.0, "order_id": "D-5"},
        )
        engine = _engine(_Router(_NO_VENUE), broker)

        _decide(engine, action="long")

        assert engine.closed == ["XAUUSD"]
        assert len(broker.orders) == 1
