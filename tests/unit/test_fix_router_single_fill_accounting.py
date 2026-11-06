from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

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
    from execution.fix_router import FIXRouter

    class Broker:
        def __init__(self):
            self.market_prices = {}
            self.observed = None

        def observe_tick(self, tick, symbol):
            self.observed = (tick, symbol)
            self.market_prices[symbol] = tick.mid
            return True

        def place_order(self, *, symbol, side, order_type, quantity):
            return SimpleNamespace(
                id="paper-1",
                filled_quantity=quantity,
                average_price=2001.0,
            )

    router = FIXRouter.__new__(FIXRouter)
    router._paper_broker = Broker()

    with patch("brokers.oanda_paper_clock.get_clock", MagicMock()) as get_clock:
        fill = await router._send_paper(
            "XAU/USD",
            "BUY",
            2.0,
            {
                "mid": 2000.0,
                "bid": 1999.9,
                "ask": 2000.1,
                "price_timestamp": time.time(),
                "price_source": "oanda_rest_poll",
            },
        )

    assert fill["mid"] == pytest.approx(2000.0)
    assert fill["price"] == pytest.approx(2001.0)
    assert fill["units"] == pytest.approx(2.0)
    assert router._paper_broker.observed[0].timestamp > 0
    get_clock.assert_not_called()


@pytest.mark.asyncio
async def test_mid_only_paper_order_is_refused_without_quote_evidence():
    from execution.fix_router import FIXRouter

    broker = MagicMock()
    router = FIXRouter.__new__(FIXRouter)
    router._paper_broker = broker

    with pytest.raises(RuntimeError, match="missing valid quote evidence"):
        await router._send_paper("XAU/USD", "BUY", 2.0, {"mid": 2000.0})

    broker.observe_tick.assert_not_called()
    broker.place_order.assert_not_called()
