"""Router and risk gate must agree on side, symbol and the position (independent review, B1).

``RiskManagerGate`` approved a "reduce" WITHOUT ``assess()`` from its own book,
read with ``normalise_side`` and an upper-case, '/'- and '_'-stripped symbol
key. The router mapped any side but the exact string "BUY" to SELL and keyed the
paper symbol with ``replace("/", "")`` only. Reproduced with the real FIXRouter
in paper mode, a PaperTradingBroker and RiskManagerGate:

1. short 10, then direction="LONG" 10: approved reduce-only, the router SOLD
   (broker short 20, gate flat);
2. buy 10 "XAU/USD", sell 10 "xau_usd": reduce-only, the broker opened a
   separate short under "xau_usd" (gross 20, gate flat);
3. broker flattened outside the router, then SELL 10: reduce-only, a fresh
   unassessed short.

Now the router reads the side with the same ``normalise_side`` and refuses what
it cannot read, keys every venue symbol with the gate's ``canonical_symbol``,
and the gate skips ``assess()`` only when the broker confirms the position the
gate holds; otherwise (or when it cannot be read) it assesses.
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


class _RM:
    def __init__(self):
        self.assessed: list[dict] = []
        self.open_count = 0

    def assess(self, order):
        self.assessed.append(dict(order))
        return SimpleNamespace(approved=True, reason="ok", sizing=SimpleNamespace(quantity=float(order["units"])))

    def notify_position_opened(self, symbol):
        self.open_count += 1

    def notify_position_closed(self, symbol):
        self.open_count = max(0, self.open_count - 1)

    def mark_position_state_unknown(self, reason):
        pass

    def position_state_unknown(self):
        return False, ""


def _setup(monkeypatch):
    import execution.fix_router as fr
    from brokers.paper_trading import PaperTradingBroker
    from execution.order_gate import RiskManagerGate

    monkeypatch.setattr(fr, "_PAPER_MODE", True)
    published = []

    async def pub(fill):
        published.append(fill)

    monkeypatch.setattr(fr.bus, "publish_order", pub)
    rm = _RM()
    gate = RiskManagerGate(rm)
    monkeypatch.setattr(fr.FIXRouter, "_init_paper_broker", lambda self: None)
    router = fr.FIXRouter(gate=gate)
    broker = PaperTradingBroker(initial_balance=1_000_000.0, slippage_model="zero", commission_per_lot=0.0)
    broker.connected = True
    router._paper_broker = broker
    return router, broker, gate, rm


def _order(direction, units=10.0, symbol="XAU/USD"):
    now = time.time()
    return {
        "symbol": symbol,
        "direction": direction,
        "units": units,
        "mid": 2000.0,
        "bid": 1999.9,
        "ask": 2000.1,
        "quote_ts": now,
        "quote_source": "oanda_rest_poll",
    }


def _net(broker):
    total = 0.0
    for p in broker.positions.values():
        total += p.quantity if str(p.side).upper().endswith("BUY") else -p.quantity
    return total


def test_long_after_a_short_buys_back_and_the_books_agree(monkeypatch):
    router, broker, gate, _ = _setup(monkeypatch)
    asyncio.run(router._route(_order("SELL")))
    asyncio.run(router._route(_order("LONG")))
    assert _net(broker) == pytest.approx(0.0), broker.positions
    asyncio.run(router._route(_order(" buy")))
    assert _net(broker) == pytest.approx(10.0)
    assert gate._net == {"XAUUSD": pytest.approx(10.0)}


@pytest.mark.parametrize("direction", ["sideways", "", None, "B"])
def test_an_unreadable_side_is_refused_not_sold(monkeypatch, direction):
    router, broker, _, rm = _setup(monkeypatch)
    order = _order("SELL")
    order["direction"] = direction
    asyncio.run(router._route(order))
    assert broker.positions == {} and broker.orders == {}
    assert rm.assessed == []


def test_aliases_of_one_symbol_hit_one_book(monkeypatch):
    router, broker, gate, _ = _setup(monkeypatch)
    asyncio.run(router._route(_order("BUY", symbol="XAU/USD")))
    asyncio.run(router._route(_order("SELL", symbol="xau_usd")))
    assert broker.positions == {}, broker.positions
    assert gate._net == {}


def test_a_stale_gate_book_falls_back_to_assess(monkeypatch):
    router, broker, gate, rm = _setup(monkeypatch)
    asyncio.run(router._route(_order("BUY")))
    broker.close_position("XAUUSD")  # flattened outside the router (stop-out, manual close)
    before = len(rm.assessed)
    asyncio.run(router._route(_order("SELL")))
    assert len(rm.assessed) == before + 1, "a reduce the broker does not confirm must be assessed"


def test_a_confirmed_reduce_still_skips_assess(monkeypatch):
    router, broker, _, rm = _setup(monkeypatch)
    asyncio.run(router._route(_order("BUY")))
    before = len(rm.assessed)
    asyncio.run(router._route(_order("SELL", units=4.0)))
    assert len(rm.assessed) == before
    assert _net(broker) == pytest.approx(6.0)


def test_without_a_position_reader_a_reduce_is_assessed():
    from execution.order_gate import RiskManagerGate

    rm = _RM()
    gate = RiskManagerGate(rm)
    gate.record_fill({"symbol": "XAU/USD", "direction": "BUY", "units": 10.0})
    decision = asyncio.run(gate.check({"symbol": "XAU/USD", "direction": "SELL", "units": 10.0}))
    assert decision.allowed and decision.reason == "ok" and len(rm.assessed) == 1
