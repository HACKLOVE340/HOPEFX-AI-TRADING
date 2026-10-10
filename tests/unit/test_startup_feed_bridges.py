"""Startup feed bridges deliver prices to all available consumers."""

from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from core import startup_factories as factories


@pytest.mark.unit
@pytest.mark.asyncio
async def test_multi_source_feed_starts_and_bridges_price_to_all_consumers(monkeypatch):
    module = ModuleType("data_feed.multi_source_feed")
    subscribers = []
    feed = SimpleNamespace(
        subscribe=subscribers.append, start=AsyncMock(), _states={"XAU_USD": object()}, _tick_writer=object()
    )
    factory = MagicMock(return_value=feed)
    module.get_multi_source_feed = factory
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setenv("MULTI_FEED_SYMBOLS", " XAU_USD, ,EUR_USD ")
    broker = SimpleNamespace(update_market_price=MagicMock())
    execution = SimpleNamespace(update_last_tick=MagicMock())
    delivered = []

    async def on_price(symbol, value):
        delivered.append((symbol, value))

    price = SimpleNamespace(on_new_price=on_price)
    signal = SimpleNamespace(on_new_price=AsyncMock())
    state = SimpleNamespace(broker=broker, execution_engine=execution, price_engine=price, signal_engine=signal)
    assert await factories.init_multi_source_feed(state) is feed
    assert state.multi_source_feed is feed
    factory.assert_called_once_with(symbols=["XAU_USD", "EUR_USD"])
    assert signal in subscribers
    await subscribers[0].on_new_price("XAU_USD", 2410.5)
    broker.update_market_price.assert_called_once_with("XAU_USD", 2410.5)
    execution.update_last_tick.assert_called_once_with("XAU_USD", 2410.5)
    assert delivered == [("XAU_USD", 2410.5)]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_multi_source_bridge_isolates_bad_broker_and_supports_single_price_argument(monkeypatch):
    module = ModuleType("data_feed.multi_source_feed")
    subscribers = []
    feed = SimpleNamespace(subscribe=subscribers.append, start=AsyncMock(), _states={}, _tick_writer=None)
    module.get_multi_source_feed = lambda **_: feed
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.delenv("MULTI_FEED_SYMBOLS", raising=False)
    broker = SimpleNamespace(update_market_price=MagicMock(side_effect=OSError("broker down")))
    execution = SimpleNamespace(update_last_tick=MagicMock())
    delivered = []

    async def on_price(value):
        delivered.append(value)

    state = SimpleNamespace(
        broker=broker, execution_engine=execution, price_engine=SimpleNamespace(on_new_price=on_price)
    )
    assert await factories.init_multi_source_feed(state) is feed
    await subscribers[0].on_new_price("EUR_USD", 1.15)
    execution.update_last_tick.assert_called_once_with("EUR_USD", 1.15)
    assert delivered == [1.15]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_tick_feed_bridges_ticks_and_bars_after_start(monkeypatch):
    module = ModuleType("data.tick_feed")
    feed = SimpleNamespace(subscribe=MagicMock(), add_bar_callback=MagicMock(), start=AsyncMock())
    module.TickFeedManager = MagicMock(return_value=feed)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setenv("DATA_SYMBOL", "XAU_USD")
    broker = SimpleNamespace(update_market_price=MagicMock())
    execution = SimpleNamespace(update_last_tick=MagicMock())
    signal = SimpleNamespace(on_bar=MagicMock())
    state = SimpleNamespace(broker=broker, execution_engine=execution, signal_engine=signal)
    assert await factories.init_tick_feed(state) is feed
    assert state.tick_feed is feed
    module.TickFeedManager.assert_called_once_with(symbol="XAU_USD", bar_timeframe_s=60)
    tick = SimpleNamespace(symbol="XAU_USD", mid=2430.25)
    await feed.subscribe.call_args.args[0].on_tick(tick)
    broker.update_market_price.assert_called_once_with("XAU_USD", 2430.25)
    execution.update_last_tick.assert_called_once_with("XAU_USD", tick)
    feed.add_bar_callback.assert_called_once_with(signal.on_bar)
