"""WP-F / WP-J: OANDA kept no transaction id, and read fields the OMS does not send.

* OANDA-002: `OANDABroker._parse_fill` returned orderID and tradeID only; the
  fill transaction's own `id` and the response's `lastTransactionID` (the
  account's transaction cursor, which reconciliation pages from) were dropped.
* HFX-OMS-OANDA-001: `execution/oms.py` sends `side` and `client_order_id`;
  `OANDABroker.place_order` read `direction` (default "long") and `order_id`,
  so an OMS SELL became a BUY under a freshly minted client id.
"""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.unit

FILL = {
    "orderFillTransaction": {
        "id": "6372",
        "orderID": "6371",
        "price": "2000.5",
        "units": "-2",
        "tradeOpened": {"tradeID": "6373"},
    },
    "lastTransactionID": "6374",
}


def test_a_fill_keeps_its_transaction_id_and_the_account_cursor():
    from brokers.oanda import OANDABroker

    out = OANDABroker._parse_fill(FILL, "cid")
    assert out["transaction_id"] == "6372"
    assert out["last_transaction_id"] == "6374"


def _broker():
    from brokers.oanda import OANDABroker

    b = OANDABroker.__new__(OANDABroker)
    b.risk_manager = None
    b.connected = True
    b._session = object()
    b._total_orders = 0
    b._total_fills = 0
    sent = []

    async def post(payload, client_ref):
        sent.append((payload, client_ref))
        return {"status": "filled"}

    b._post_order_with_retry = post
    return b, sent


def test_the_oms_side_and_client_order_id_reach_the_wire():
    b, sent = _broker()
    asyncio.run(b.place_order({"symbol": "XAU_USD", "side": "SELL", "quantity": 2.0, "client_order_id": "oms-77"}))
    payload, client_ref = sent[0]
    assert payload["order"]["units"] == "-2"
    assert client_ref == "oms-77"


@pytest.mark.parametrize(
    "req", [{"symbol": "XAU_USD", "quantity": 1.0}, {"symbol": "XAU_USD", "side": "hold", "quantity": 1.0}]
)
def test_a_missing_or_unknown_side_is_refused(req):
    b, sent = _broker()
    out = asyncio.run(b.place_order(req))
    assert out["status"] == "rejected" and sent == []


def test_the_oms_sends_the_fields_oanda_reads():
    import inspect

    from execution import oms

    src = inspect.getsource(oms)
    assert '"direction": _direction_of(order.side)' in src and '"order_id": order.client_order_id' in src
    assert oms._direction_of("SELL") == "short" and oms._direction_of("hold") is None
