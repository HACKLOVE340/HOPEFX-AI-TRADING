"""WP-D (BINANCE-001): an order whose outcome Binance did not state came back as None.

`BinanceBroker.place_order` caught every exception -- including a timeout or
reset AFTER the POST, a 5xx (Binance: "execution status unknown") and an
unparseable 2xx -- and returned None, the same answer as a definitive refusal.
A duplicate newClientOrderId (-2010) also returned None, though it means the
order already exists.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


def _broker(post=None, get=None):
    from brokers.binance import BinanceBroker

    b = BinanceBroker.__new__(BinanceBroker)
    b.connected = True
    b.base_url = "https://example.invalid"
    b._sign = lambda p: dict(p)
    b._format_quantity = lambda s, q: str(q)
    b._convert_order_type = lambda t: "MARKET"
    b.session = SimpleNamespace(post=post, get=get)
    return b


def _resp(status, body):
    def raise_for_status():
        if status >= 400:
            raise RuntimeError(f"HTTP {status}")

    return SimpleNamespace(status_code=status, json=lambda: body, raise_for_status=raise_for_status)


FILLED = {
    "orderId": 9,
    "origQty": "1",
    "status": "FILLED",
    "executedQty": "1",
    "cummulativeQuoteQty": "100",
    "transactTime": 1_700_000_000_000,
    "clientOrderId": "cid-1",
}


def _place(b, cid="cid-1"):
    from brokers.base import OrderSide

    return b.place_order("BTCUSDT", OrderSide.BUY, 1.0, client_order_id=cid)


def test_a_network_failure_after_the_post_is_unknown():
    from brokers.base import OrderOutcomeUnknownError

    def post(*a, **k):
        raise ConnectionError("reset")

    with pytest.raises(OrderOutcomeUnknownError):
        _place(_broker(post=post))


def test_a_5xx_is_unknown():
    from brokers.base import OrderOutcomeUnknownError

    with pytest.raises(OrderOutcomeUnknownError):
        _place(_broker(post=lambda *a, **k: _resp(503, {"code": -1000})))


def test_an_unparseable_2xx_is_unknown():
    from brokers.base import OrderOutcomeUnknownError

    with pytest.raises(OrderOutcomeUnknownError):
        _place(_broker(post=lambda *a, **k: _resp(200, {"weird": True})))


def test_a_4xx_refusal_is_still_a_refusal():
    assert (
        _place(
            _broker(post=lambda *a, **k: _resp(400, {"code": -2010, "msg": "insufficient balance"}), get=None), cid=None
        )
        is None
    )


def test_a_duplicate_client_order_id_returns_the_existing_order():
    calls = []

    def get(url, params=None, **k):
        calls.append(params)
        return _resp(200, FILLED)

    order = _place(_broker(post=lambda *a, **k: _resp(400, {"code": -2010}), get=get))
    assert order is not None and order.id == "9" and order.filled_quantity == 1.0
    assert calls and calls[0].get("origClientOrderId") == "cid-1"


def test_a_duplicate_that_cannot_be_looked_up_is_unknown():
    from brokers.base import OrderOutcomeUnknownError

    def get(*a, **k):
        raise ConnectionError("down")

    with pytest.raises(OrderOutcomeUnknownError):
        _place(_broker(post=lambda *a, **k: _resp(400, {"code": -2010}), get=get))


def test_a_2010_whose_client_id_binance_does_not_know_is_a_refusal():
    # -2010 is NEW_ORDER_REJECTED (insufficient balance, duplicate, ...). Only a
    # lookup tells them apart: -2013 "order does not exist" means it was refused.
    get = lambda *a, **k: _resp(400, {"code": -2013, "msg": "Order does not exist."})  # noqa: E731
    assert _place(_broker(post=lambda *a, **k: _resp(400, {"code": -2010}), get=get)) is None
