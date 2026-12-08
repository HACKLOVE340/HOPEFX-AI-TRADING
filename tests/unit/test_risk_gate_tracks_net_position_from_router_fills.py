"""RiskManagerGate counted every router fill as an opening (independent review of #434).

``record_fill`` decremented only when a fill carried ``is_unwind``, but no fill
``FIXRouter`` builds (paper, FIX, REST fallback) carries it: every fill was an
opening, so after the open-position limit the gate refused everything,
unwinds included. The gate now keeps a NET position per symbol from each fill's
direction and units: a position opens on 0 -> non-zero, closes on non-zero -> 0,
a reversal is a close plus an open, and adds/partial reduces change no count.
An order that only reduces the net position -- and whose position the venue
confirms -- is approved reduce-only (capped at the held size) without the
open-position limit; anything else is assessed.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


class _RM:
    def __init__(self, limit=3):
        self.open_count = 0
        self.limit = limit
        self.events: list[tuple[str, str]] = []
        self.unknown: list[str] = []
        self.assessed: list[dict] = []

    def notify_position_opened(self, symbol):
        self.open_count += 1
        self.events.append(("open", symbol))

    def notify_position_closed(self, symbol):
        self.open_count = max(0, self.open_count - 1)
        self.events.append(("close", symbol))

    def mark_position_state_unknown(self, reason):
        self.unknown.append(reason)

    def position_state_unknown(self):
        return bool(self.unknown), "; ".join(self.unknown)

    def assess(self, order):
        self.assessed.append(order)
        if self.open_count >= self.limit:
            return SimpleNamespace(approved=False, reason=f"max_open_positions:{self.open_count}", sizing=None)
        return SimpleNamespace(approved=True, reason="ok", sizing=SimpleNamespace(quantity=order.get("units", 1.0)))


def _fill(direction, units, symbol="XAU/USD"):
    # The shape FIXRouter._send_paper / _send_fix build: no is_unwind key.
    return {"type": "fill_confirmation", "symbol": symbol, "direction": direction, "units": units, "price": 2000.0}


def _gate(rm):
    from execution.order_gate import RiskManagerGate

    return RiskManagerGate(rm)


def test_open_close_open_with_router_shaped_fills():
    rm = _RM()
    gate = _gate(rm)
    gate.record_fill(_fill("BUY", 1.0))
    gate.record_fill(_fill("SELL", 1.0))
    gate.record_fill(_fill("BUY", 1.0))
    assert rm.events == [("open", "XAU/USD"), ("close", "XAU/USD"), ("open", "XAU/USD")]
    assert rm.open_count == 1


def test_adds_and_partial_reduces_do_not_double_count():
    rm = _RM()
    gate = _gate(rm)
    for f in (_fill("BUY", 1.0), _fill("BUY", 2.0), _fill("SELL", 1.5), _fill("SELL", 1.5)):
        gate.record_fill(f)
    assert rm.events == [("open", "XAU/USD"), ("close", "XAU/USD")]
    assert rm.open_count == 0


def test_a_reversal_is_a_close_and_an_open():
    rm = _RM()
    gate = _gate(rm)
    gate.record_fill(_fill("BUY", 1.0))
    gate.record_fill(_fill("SELL", 3.0))
    assert rm.events == [("open", "XAU/USD"), ("close", "XAU/USD"), ("open", "XAU/USD")]


def test_three_round_trips_do_not_exhaust_the_limit():
    rm = _RM(limit=3)
    gate = _gate(rm)
    for _ in range(3):
        gate.record_fill(_fill("BUY", 1.0))
        gate.record_fill(_fill("SELL", 1.0))
    decision = asyncio.run(gate.check({"symbol": "XAU/USD", "direction": "BUY", "units": 1.0}))
    assert decision.allowed, decision.reason


def test_an_unwind_is_approved_reduce_only_even_at_the_open_position_limit():
    rm = _RM(limit=3)
    gate = _gate(rm)
    for sym in ("XAU/USD", "EUR/USD", "GBP/USD"):
        gate.record_fill(_fill("BUY", 2.0, sym))
    assert rm.open_count == 3
    # The venue confirms what the gate holds; without that, it assesses
    # (test_router_and_gate_agree_on_side_symbol_and_book.py).
    venue = {"XAUUSD": 2.0, "EURUSD": 2.0, "GBPUSD": 2.0}
    gate.set_position_reader(lambda key: venue.get(key, 0.0))
    assert not asyncio.run(gate.check({"symbol": "USD/JPY", "direction": "BUY", "units": 1.0})).allowed
    decision = asyncio.run(gate.check({"symbol": "XAU/USD", "direction": "SELL", "units": 5.0}))
    assert decision.allowed and decision.quantity == pytest.approx(2.0)  # capped at the held size
    assert decision.reason == "reduce_only"


def test_an_unwind_is_not_approved_while_the_position_state_is_unknown():
    rm = _RM()
    gate = _gate(rm)
    gate.record_fill(_fill("BUY", 2.0))
    rm.unknown.append("reconcile pending")
    decision = asyncio.run(gate.check({"symbol": "XAU/USD", "direction": "SELL", "units": 1.0}))
    assert rm.assessed, "an unknown book is not proof the order reduces; it goes through assess"
    assert decision.allowed is (rm.open_count < rm.limit)


def test_an_unreadable_fill_marks_the_book_unknown():
    rm = _RM()
    gate = _gate(rm)
    gate.record_fill({"symbol": "XAU/USD", "direction": "sideways", "units": 1.0})
    gate.record_fill({"symbol": "XAU/USD", "direction": "BUY", "units": "nan"})
    assert len(rm.unknown) == 2 and rm.events == []
