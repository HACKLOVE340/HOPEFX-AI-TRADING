"""WP-C (IBKR-001/002): partial, cancelled-after-fill, exception and timeout were all "rejected".

`IBKRBroker.place_order` returned "rejected" for an exception AFTER placeOrder
(the venue may hold the order), for a cancel after a partial fill (no filled
quantity or price reported), and for a fill timeout (the order may still fill).
SmartRouter re-routes only on "rejected", so each could place a duplicate.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

import brokers.ibkr as ib

pytestmark = pytest.mark.unit


class _Trade:
    def __init__(self, status, filled=0.0, avg=0.0):
        self.orderStatus = SimpleNamespace(status=status, filled=filled, avgFillPrice=avg)
        self.order = SimpleNamespace(action="BUY", orderId=77)


def _broker(monkeypatch, trade=None, place_raises=None):
    b = ib.IBKRBroker.__new__(ib.IBKRBroker)
    b.connected = True
    b._total_orders = 0
    b._total_fills = 0
    cancelled = []

    def place(contract, order):
        if place_raises:
            raise place_raises
        return trade

    b._ib = SimpleNamespace(placeOrder=place, cancelOrder=lambda o: cancelled.append(o))
    monkeypatch.setattr(b, "_build_gold_contract", lambda s: object(), raising=False)
    monkeypatch.setattr(b, "_build_ib_order", lambda *a, **k: SimpleNamespace(action="BUY", orderId=77), raising=False)
    return b, cancelled


REQ = {"symbol": "XAUUSD", "direction": "long", "quantity": 2.0}


def test_cancel_after_a_partial_fill_reports_the_partial(monkeypatch):
    b, _ = _broker(monkeypatch, _Trade("Cancelled", filled=0.5, avg=2001.0))
    out = asyncio.run(b.place_order(REQ))
    assert out["status"] == "partial"
    assert out["quantity"] == 0.5 and out["fill_price"] == 2001.0


def test_cancel_with_nothing_filled_is_rejected(monkeypatch):
    b, _ = _broker(monkeypatch, _Trade("Cancelled"))
    assert asyncio.run(b.place_order(REQ))["status"] == "rejected"


def test_an_exception_after_place_order_is_unknown(monkeypatch):
    b, _ = _broker(monkeypatch, _Trade("Submitted"))

    async def boom(*a, **k):
        raise ConnectionError("socket reset")

    monkeypatch.setattr(b, "_wait_for_fill", boom)
    assert asyncio.run(b.place_order(REQ))["status"] == "unknown"


def test_an_exception_before_place_order_is_rejected(monkeypatch):
    b, _ = _broker(monkeypatch, place_raises=None)
    monkeypatch.setattr(b, "_build_gold_contract", lambda s: (_ for _ in ()).throw(ValueError("bad")))
    assert asyncio.run(b.place_order(REQ))["status"] == "rejected"


def test_a_timeout_is_unknown_and_carries_any_partial(monkeypatch):
    monkeypatch.setattr(ib, "_ORDER_TIMEOUT", 0.15)
    b, cancelled = _broker(monkeypatch, _Trade("Submitted", filled=0.3, avg=2000.0))
    out = asyncio.run(b.place_order(REQ))
    assert out["status"] == "unknown"
    assert out.get("filled_so_far") == 0.3
    assert cancelled, "the timeout still asks IBKR to cancel"


@pytest.mark.parametrize(
    "req", [{"symbol": "XAUUSD", "quantity": 1.0}, {"symbol": "XAUUSD", "direction": "up", "quantity": 1.0}]
)
def test_a_missing_or_unknown_side_is_refused(monkeypatch, req):
    b, _ = _broker(monkeypatch, _Trade("Filled", filled=1.0, avg=2000.0))
    assert asyncio.run(b.place_order(req))["status"] == "rejected"
