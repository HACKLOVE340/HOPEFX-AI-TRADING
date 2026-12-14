"""Re-review of #439 at 03e0729e1: router items (5), (6) and the reader part of (7).

5. ``MarginUnmeasured`` from the paper broker fell into the router's generic
   exception branch, which LATCHES the router halt. The next order -- a
   closing SELL that would reduce risk -- was dropped. It is a designed per-order
   refusal (like a bad quote): refuse that order, never latch.
6. The reduce-only shortcut allowed ``min(requested, gate's net)`` after a
   relative 1e-9 match with the venue. At very large sizes the gate's figure can
   exceed the venue's by up to that tolerance, so the capped "reduce" could
   open a real short. Cap at the smaller of the venue's and the gate's quantity.
7. The venue position reader's answer was passed through ``float()``, so
   ``True`` or ``"1"`` counted as a position of 1. Only a real number counts.
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


def _paper_router(monkeypatch, gate=None):
    import execution.fix_router as fr
    from brokers.base import OrderSide, Position
    from brokers.paper_trading import PaperTradingBroker
    from execution.order_gate import AlwaysAllowGate

    # With Redis reachable the paper broker reloads its account from Redis on
    # every operation, wiping the positions written directly below. A closed
    # port makes it keep in-memory state, whether or not Redis is running.
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")
    monkeypatch.setattr(fr, "_PAPER_MODE", True)
    monkeypatch.setattr(fr.FIXRouter, "_init_paper_broker", lambda self: None)
    fills: list[dict] = []

    async def pub(fill):
        fills.append(fill)

    monkeypatch.setattr(fr.bus, "publish_order", pub)
    router = fr.FIXRouter(gate=gate or AlwaysAllowGate())
    broker = PaperTradingBroker(initial_balance=100_000.0, slippage_model="zero", commission_per_lot=0.0)
    broker.connected = True
    broker.update_market_price("XPTUSD", 950.0)
    broker.update_market_price("XAUUSD", 2000.0)
    # XPTUSD has no contract-spec row: its margin is unmeasured.
    broker.positions["XPTUSD"] = Position(
        id="r1", symbol="XPTUSD", side=OrderSide.BUY, quantity=1.0, entry_price=900.0,
        current_price=950.0, unrealized_pnl=50.0, timestamp=datetime.now(UTC),
    )  # fmt: skip
    broker.positions["XAUUSD"] = Position(
        id="g1", symbol="XAUUSD", side=OrderSide.BUY, quantity=2.0, entry_price=1990.0,
        current_price=2000.0, unrealized_pnl=20.0, timestamp=datetime.now(UTC),
    )  # fmt: skip
    router._paper_broker = broker
    return router, broker, fills


def _order(direction, units, symbol="XAU/USD"):
    return {
        "symbol": symbol, "direction": direction, "units": units, "mid": 2000.0, "bid": 1999.9,
        "ask": 2000.1, "quote_ts": time.time(), "quote_source": "oanda_rest_poll",
    }  # fmt: skip


def test_a_margin_unmeasured_refusal_does_not_latch_and_a_following_close_fills(monkeypatch):
    router, broker, fills = _paper_router(monkeypatch)
    asyncio.run(router._route(_order("BUY", 1.0)))  # adds risk: refused
    assert fills == []
    assert broker.positions["XAUUSD"].quantity == pytest.approx(2.0)
    assert router._halted is False
    asyncio.run(router._route(_order("SELL", 2.0)))  # closes: must fill
    assert len(fills) == 1
    assert "XAUUSD" not in broker.positions


def test_a_conversion_rate_refusal_does_not_latch_either(monkeypatch):
    from brokers.paper_trading import ConversionRateUnavailable

    router, broker, fills = _paper_router(monkeypatch)

    async def refuse(*_a, **_k):
        raise ConversionRateUnavailable("EURGBP: no live GBP->USD rate")

    monkeypatch.setattr(router, "_send_paper", refuse)
    asyncio.run(router._route(_order("BUY", 1.0, symbol="EUR/GBP")))
    assert router._halted is False


class _RM:
    def __init__(self):
        self.assessed: list[dict] = []

    def assess(self, order):
        self.assessed.append(dict(order))
        return SimpleNamespace(approved=False, reason="assessed", sizing=None)

    def notify_position_opened(self, symbol):
        pass

    def notify_position_closed(self, symbol):
        pass

    def position_state_unknown(self):
        return False, ""


def _gate_holding(net: float, venue):
    from execution.order_gate import RiskManagerGate

    rm = _RM()
    gate = RiskManagerGate(rm)
    gate._net["XAUUSD"] = net
    gate.set_position_reader(lambda key: venue)
    return gate, rm


def test_reduce_only_is_capped_at_the_smaller_of_venue_and_gate():
    big = 1e12
    venue = big * (1 - 5e-10)  # within the relative 1e-9 tolerance, but smaller
    gate, _ = _gate_holding(big, venue)
    decision = asyncio.run(gate.check({"symbol": "XAUUSD", "direction": "SELL", "units": big}))
    assert decision.allowed and decision.reason == "reduce_only"
    assert decision.quantity <= venue


@pytest.mark.parametrize("venue", [True, "2.0", b"2"])
def test_a_reader_answer_that_is_not_a_number_is_not_a_position(venue):
    gate, rm = _gate_holding(1.0 if venue is True else 2.0, venue)
    decision = asyncio.run(gate.check({"symbol": "XAUUSD", "direction": "SELL", "units": 1.0}))
    assert decision.reason != "reduce_only"
    assert rm.assessed, "an unreadable venue answer must fall back to assess()"


def test_a_reduce_capped_to_nothing_is_assessed_not_approved():
    # Independent review of a3c3b502c (gate probe): a 5e-10 book against a flat
    # venue matched within the absolute tolerance and was approved for 0.0.
    gate, rm = _gate_holding(5e-10, 0.0)
    decision = asyncio.run(gate.check({"symbol": "XAUUSD", "direction": "SELL", "units": 5.0}))
    assert decision.reason != "reduce_only"
    assert rm.assessed


def test_a_decimal_venue_position_is_a_number():
    from decimal import Decimal

    gate, rm = _gate_holding(2.0, Decimal("2"))
    decision = asyncio.run(gate.check({"symbol": "XAUUSD", "direction": "SELL", "units": 1.0}))
    assert decision.reason == "reduce_only" and decision.quantity == 1.0


def test_a_designed_refusal_is_counted_and_labelled_and_halts_nothing(monkeypatch):
    # Independent review of a3c3b502c, (e): it counted nothing and published a
    # breach labelled "quote evidence failed checks".
    import execution.fix_router as fr

    router, broker, fills = _paper_router(monkeypatch)
    breaches: list[dict] = []

    async def pub_breach(event):
        breaches.append(event)

    monkeypatch.setattr(fr.bus, "publish_breach", pub_breach)
    asyncio.run(router._route(_order("BUY", 1.0)))
    metrics = router.metrics()
    assert metrics["margin_unmeasured_refused_count"] == 1
    assert metrics.get("conversion_rate_refused_count") == 0
    assert breaches and breaches[-1]["reason"] == "paper_order_refused_by_broker"
    assert "quote" not in breaches[-1]["error"].lower()
    assert breaches[-1]["reason"] not in fr._HALTING_BREACH_REASONS
    assert router._halted is False
    asyncio.run(router._route(_order("SELL", 2.0)))
    assert len(fills) == 1
