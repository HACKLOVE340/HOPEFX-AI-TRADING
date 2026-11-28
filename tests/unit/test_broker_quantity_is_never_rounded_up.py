# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""A broker adapter never sends more than the size it was asked for.

``brokers/oanda.py::_units`` rounded to the NEAREST whole unit. A size that the
master control loop had reduced to fit the pre-trade gate's cap — 1.51 units of
XAU_USD — went to OANDA as 2 units, past the cap the gate approved. A 0.9 that
the gate approved went out as 1.

The conversion now rounds toward zero to the adapter's unit precision. That
precision is the adapter's own convention (OANDA v20 ``units`` are a signed
integer string, which this adapter has always sent); no instrument precision is
read from the venue here. A size that truncates to zero is refused, never sent as
a minimum. The arithmetic is done in ``Decimal`` from ``str(quantity)``, so a
float such as 2.9999999999999996 is not nudged across a boundary.

Binance's ``_format_quantity`` formatted with ``:.8f``, which rounds half-even to
eight places and so could send up to half a step more than asked; it now
truncates toward zero at the same eight places.
"""

from __future__ import annotations

import math
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit


# ── OANDA: _units ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("direction", "quantity", "expected"),
    [
        ("buy", 1.51, 1),
        ("long", 1.99, 1),
        ("sell", 1.51, -1),
        ("short", -1.51, -1),
        ("sell", -1.51, -1),
        ("buy", 2.6, 2),
        ("buy", 3.0, 3),
        ("sell", 7.0, -7),
        ("buy", 100_000.0, 100_000),
        ("buy", 2.9999999999999996, 2),
    ],
)
def test_units_round_toward_zero_and_never_up(direction, quantity, expected):
    from brokers.oanda import _units

    sent = _units(direction, quantity)
    assert sent == expected
    assert abs(sent) <= abs(quantity), "the adapter sent more than it was asked for"


@pytest.mark.parametrize("quantity", [0.4, 0.99, 0.0, -0.4])
def test_a_size_that_truncates_to_zero_is_refused(quantity):
    from brokers.oanda import _units

    with pytest.raises(ValueError, match="rounds to 0 units"):
        _units("buy", quantity)


@pytest.mark.parametrize("quantity", [math.nan, math.inf, -math.inf, "1.5", None, True])
def test_a_size_that_is_not_a_finite_number_is_refused(quantity):
    from brokers.oanda import _units

    with pytest.raises(ValueError):
        _units("buy", quantity)


def _connector():
    from brokers.oanda import OANDAConnector

    connector = OANDAConnector({"api_key": "x", "account_id": "101-001-1234567-001"})
    connector.connected = True
    return connector


def _session(fill_units):
    session = MagicMock()
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.json.return_value = {
        "orderFillTransaction": {"id": "t1", "price": "3301.25", "units": str(fill_units)},
    }
    session.post.return_value = response
    return session


def test_the_sync_connector_posts_the_truncated_size():
    from brokers.base import OrderSide

    connector = _connector()
    connector.session = _session(1)

    order = connector.place_order(symbol="XAU_USD", side=OrderSide.BUY, quantity=1.51)

    body = connector.session.post.call_args.kwargs["json"]["order"]
    assert body["units"] == "1"
    assert order.quantity == 1.0


def test_the_sync_connector_reports_the_size_it_sent_when_the_venue_omits_units():
    from brokers.base import OrderSide

    connector = _connector()
    session = _session(1)
    session.post.return_value.json.return_value = {"orderFillTransaction": {"id": "t1", "price": "3301.25"}}
    connector.session = session

    order = connector.place_order(symbol="XAU_USD", side=OrderSide.SELL, quantity=1.51)

    assert order.quantity == 1.0, "the recorded size must be the size sent, not the size requested"


def test_the_sync_connector_refuses_a_size_below_one_unit():
    from brokers.base import OrderSide

    connector = _connector()
    connector.session = _session(1)

    assert connector.place_order(symbol="XAU_USD", side=OrderSide.BUY, quantity=0.4) is None
    connector.session.post.assert_not_called()


@pytest.mark.asyncio
async def test_the_async_broker_posts_the_truncated_size_and_says_so():
    from brokers.oanda import OANDABroker

    broker = OANDABroker.__new__(OANDABroker)
    broker.risk_manager = None
    broker.connected = True
    broker._session = object()
    broker._total_orders = 0
    broker._total_fills = 0
    posted = {}

    async def _post(payload, client_ref):
        posted.update(payload)
        return {"status": "pending", "order_id": "o1", "broker": "oanda"}

    broker._post_order_with_retry = _post

    result = await broker.place_order({"symbol": "XAU_USD", "direction": "short", "quantity": 1.51})

    assert posted["order"]["units"] == "-1"
    assert result["units_sent"] == -1


@pytest.mark.asyncio
async def test_the_async_broker_refuses_a_size_below_one_unit():
    from brokers.oanda import OANDABroker

    broker = OANDABroker.__new__(OANDABroker)
    broker.risk_manager = None
    broker.connected = True
    broker._session = object()
    broker._total_orders = 0
    broker._total_fills = 0
    broker._post_order_with_retry = MagicMock(side_effect=AssertionError("must not post"))

    result = await broker.place_order({"symbol": "XAU_USD", "direction": "long", "quantity": 0.4})

    assert result["status"] == "rejected"


# ── Binance: _format_quantity ────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("quantity", "expected"),
    [
        (0.123456789, "0.12345678"),
        (0.999999999, "0.99999999"),
        (1.0, "1"),
        (0.5, "0.5"),
        (12.3456789012, "12.3456789"),
    ],
)
def test_binance_quantity_is_truncated_not_rounded(quantity, expected):
    from decimal import Decimal

    from brokers.binance import BinanceConnector

    formatted = BinanceConnector._format_quantity(MagicMock(), "BTCUSDT", quantity)
    assert formatted == expected
    assert Decimal(formatted) <= Decimal(str(quantity))


@pytest.mark.parametrize("quantity", [0.000000001, 0.0, math.nan, math.inf])
def test_binance_refuses_a_quantity_that_is_zero_at_its_precision(quantity):
    from brokers.binance import BinanceConnector

    with pytest.raises(ValueError):
        BinanceConnector._format_quantity(MagicMock(), "BTCUSDT", quantity)
