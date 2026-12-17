# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Three adapters that sized with ``int()`` now refuse a size below one unit.

``brokers/__init__.py::OANDABroker.place_market_order`` built its units with
``side == "buy"``, so an ``OrderSide`` enum (or ``"BUY"``) was sent as a SELL,
and with ``str(int(units))``, which sends ``"0"`` for 0.4. ``oanda_stream.py``
(``int(signed_units)``) and ``prop_firms/all_brokers.py`` TopStep
(``int(quantity)``) had the same truncation to zero. Each now reads the side
through ``core.side.normalise_side`` (where it read a side) and rounds toward
zero with a refusal at zero, as ``brokers/oanda.py::_units`` does (ca7769831).
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

pytestmark = pytest.mark.unit

_FILL = {"orderFillTransaction": {"id": "1", "price": "3300.0", "units": "1"}}


def _legacy_broker():
    from brokers import OANDABroker

    broker = OANDABroker(api_key="k", account_id="101-001-1234567-001")
    broker._make_request = AsyncMock(return_value=_FILL)
    return broker


def _sent_units(broker) -> str:
    return broker._make_request.await_args.kwargs["json"]["order"]["units"]


@pytest.mark.parametrize("side", ["buy", "BUY", "long"])
def test_legacy_oanda_reads_every_spelling_of_buy_as_a_buy(side):
    broker = _legacy_broker()
    asyncio.run(broker.place_market_order("XAU_USD", side, 2.0))
    assert _sent_units(broker) == "2"


def test_legacy_oanda_reads_the_enum_as_a_buy():
    from brokers import OrderSide

    broker = _legacy_broker()
    order = asyncio.run(broker.place_market_order("XAU_USD", OrderSide.BUY, 2.0))
    assert _sent_units(broker) == "2", "an OrderSide.BUY was sent as a SELL"
    assert order.side == OrderSide.BUY


@pytest.mark.parametrize("side", ["sell", "SELL", "short"])
def test_legacy_oanda_sells_are_negative(side):
    broker = _legacy_broker()
    asyncio.run(broker.place_market_order("XAU_USD", side, 1.9))
    assert _sent_units(broker) == "-1"


@pytest.mark.parametrize("quantity", [0.4, 0.99, 0.0])
def test_legacy_oanda_refuses_a_size_that_truncates_to_zero(quantity):
    broker = _legacy_broker()
    with pytest.raises(ValueError, match="rounds to 0 units"):
        asyncio.run(broker.place_market_order("XAU_USD", "buy", quantity))
    broker._make_request.assert_not_awaited()


def test_legacy_oanda_refuses_an_unknown_side():
    broker = _legacy_broker()
    with pytest.raises(ValueError):
        asyncio.run(broker.place_market_order("XAU_USD", "hold", 2.0))
    broker._make_request.assert_not_awaited()


def _stream():
    from brokers.oanda_stream import OANDAStream

    stream = OANDAStream(api_key="k", account_id="101-001-1234567-001", instruments=["XAU_USD"])
    stream._session = MagicMock()
    return stream


@pytest.mark.parametrize("quantity", [0.4, 0.99])
def test_oanda_stream_refuses_a_size_that_truncates_to_zero(quantity):
    from brokers.base import OrderSide

    stream = _stream()
    with pytest.raises(ValueError, match="rounds to 0 units") as exc:
        asyncio.run(stream.place_order("XAU_USD", OrderSide.BUY, quantity))
    assert "rounds to 0 units" in str(exc.value)
    stream._session.post.assert_not_called()


def _topstep():
    from brokers.prop_firms.all_brokers import TopStepBroker

    broker = TopStepBroker(api_key="k", secret_key="s", account_id="a", sandbox=True)
    broker.session = MagicMock()
    broker.check_risk_violations = AsyncMock(return_value=(False, None))
    return broker


@pytest.mark.parametrize("quantity", [0.4, 0.99, 0.0])
def test_topstep_refuses_a_size_that_truncates_to_zero(quantity):
    broker = _topstep()
    with pytest.raises(ValueError, match="rounds to 0") as exc:
        asyncio.run(broker.place_order("GC", "BUY", quantity))
    assert "rounds to 0" in str(exc.value)
    broker.session.post.assert_not_called()


def test_topstep_never_rounds_up():
    from brokers.prop_firms.all_brokers import _whole_contracts

    assert _whole_contracts(1.99) == 1
    assert _whole_contracts(3.0) == 3
    assert _whole_contracts(2.9999999999999996) == 2
