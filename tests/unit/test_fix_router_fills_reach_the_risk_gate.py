"""D5: fills never reached the trading service's risk gate.

`FIXRouter._on_fill` only published the fill on hopefx:order; the gate's
private RiskManager never heard of it, so open-position, exposure and drawdown
limits could not bind in the trading service.
"""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.unit


class _RM:
    def __init__(self):
        self.opened: list[str] = []
        self.closed: list[str] = []
        self.unknown: list[str] = []

    def notify_position_opened(self, symbol):
        self.opened.append(symbol)

    def notify_position_closed(self, symbol):
        self.closed.append(symbol)

    def mark_position_state_unknown(self, reason):
        self.unknown.append(reason)


def _router(rm, monkeypatch):
    import execution.fix_router as fr
    from execution.order_gate import RiskManagerGate

    published = []

    async def pub(fill):
        published.append(fill)

    monkeypatch.setattr(fr.bus, "publish_order", pub)
    return fr.FIXRouter(gate=RiskManagerGate(rm)), published


def test_an_opening_fill_counts_against_the_gate(monkeypatch):
    rm = _RM()
    router, published = _router(rm, monkeypatch)
    asyncio.run(router._on_fill({"symbol": "XAUUSD", "direction": "long", "units": 1.0, "price": 2000.0}))
    assert rm.opened == ["XAUUSD"] and published


def test_an_unwind_fill_closes_against_the_gate(monkeypatch):
    # The router's fills carry no is_unwind flag: the gate reads the unwind from
    # the net position (a hand-built is_unwind used to be the only way to close).
    rm = _RM()
    router, _ = _router(rm, monkeypatch)
    asyncio.run(router._on_fill({"symbol": "XAUUSD", "direction": "long", "units": 1.0}))
    asyncio.run(router._on_fill({"symbol": "XAUUSD", "direction": "short", "units": 1.0}))
    assert rm.opened == ["XAUUSD"] and rm.closed == ["XAUUSD"]


def test_a_gate_that_cannot_record_the_fill_marks_the_book_unknown(monkeypatch):
    class RM(_RM):
        def notify_position_opened(self, symbol):
            raise RuntimeError("boom")

    rm = RM()
    router, published = _router(rm, monkeypatch)
    asyncio.run(router._on_fill({"symbol": "XAUUSD", "direction": "long", "units": 1.0}))
    assert rm.unknown and published, "the fill is still published; the book is marked unknown"
