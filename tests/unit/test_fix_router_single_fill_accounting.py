from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import time

import pytest

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_fill_confirmation_uses_one_bus_delivery_path():
    from execution.fix_router import FIXRouter

    router = FIXRouter.__new__(FIXRouter)
    router._fill_count = 0
    fill = {
        "type": "fill_confirmation",
        "source": "paper_trading",
        "symbol": "XAU/USD",
        "direction": "BUY",
        "units": 1.0,
        "price": 2000.5,
        "mid": 2000.0,
    }

    with patch("execution.fix_router.bus") as bus:
        bus.publish_order = AsyncMock()
        bus.publish_local = AsyncMock()
        await router._on_fill(fill)

    bus.publish_order.assert_awaited_once_with(fill)
    bus.publish_local.assert_not_awaited()
    assert router._fill_count == 1


@pytest.mark.asyncio
async def test_paper_fill_carries_signal_mid_and_does_not_write_clock_directly():
    """The fill carries the quote mid, is priced through observe_tick, and the
    paper clock is never written directly. The router used to push the
    request's mid into the broker's freshness table instead (register §25)."""
    from execution.fix_router import FIXRouter

    class Broker:
        def __init__(self):
            self.market_prices = {}
            self.observed = []

        def update_market_price(self, symbol, price):
            self.market_prices[symbol] = price

        def observe_tick(self, tick, symbol=None):
            self.observed.append((symbol, tick.bid, tick.ask, tick.mid))
            return True

        def place_order(self, *, symbol, side, order_type, quantity):
            return SimpleNamespace(
                id="paper-1",
                filled_quantity=quantity,
                average_price=2001.0,
            )

    router = FIXRouter.__new__(FIXRouter)
    broker = Broker()
    router._paper_broker = broker

    with patch("brokers.oanda_paper_clock.get_clock", MagicMock()) as get_clock:
        fill = await router._send_paper(
            "XAU/USD",
            "BUY",
            2.0,
            {
                "mid": 2000.0,
                "bid": 1999.9,
                "ask": 2000.1,
                "quote_ts": time.time(),
                "quote_source": "oanda_rest_poll",
            },
        )

    assert fill["mid"] == pytest.approx(2000.0)
    assert fill["price"] == pytest.approx(2001.0)
    assert fill["units"] == pytest.approx(2.0)
    get_clock.assert_not_called()
    assert broker.observed == [("XAUUSD", 1999.9, 2000.1, 2000.0)], (
        "the fill must be priced by an observed quote, not update_market_price"
    )
    assert broker.market_prices == {}, (
        "the router must not stamp the broker's freshness table itself"
    )
