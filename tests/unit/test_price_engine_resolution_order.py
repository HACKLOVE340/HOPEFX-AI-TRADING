# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""RealTimePriceEngine: which source answers get_ohlcv / get_last_price, in order.

Every feed is a stub; the test pins the documented resolution order and that a
lower-priority source is only consulted when the higher one returns nothing.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import importlib
from data.real_time_price_engine import OHLCV, RealTimePriceEngine, Tick

# core/__init__ re-exports the app_state instance under the submodule name, so the
# module must be resolved through sys.modules, not "import core.app_state as m".
_APP_STATE_MODULE = importlib.import_module("core.app_state")


def _bar(ts: int, close: float = 2000.0) -> OHLCV:
    """A bar whose price is inside XAUUSD's validation bounds ([500, 10000]).

    The price used to be 10.0. That is outside the bound, so every bar these
    tests built was rejected by `validate_ohlcv`, and the tests were really
    exercising the engine's behaviour when *all* data is invalid rather than
    the resolution order they document. They passed only because validation
    that rejected everything used to fall back to the raw input. Keep the
    price realistic: these tests pin which feed answers, not what is valid.
    """
    return OHLCV(timestamp=ts, open=close, high=close + 1, low=close - 1, close=close, volume=1.0)


def _tick(symbol: str = "XAUUSD", mid: float = 2000.0) -> Tick:
    import time

    return Tick(symbol=symbol, timestamp=time.time(), bid=mid - 0.5, ask=mid + 0.5, mid=mid)


def _stub_engine(*, primary_active=True, sim_started=False):
    eng = RealTimePriceEngine({})
    eng._primary_active = primary_active
    eng._ws_feed = MagicMock()
    eng._ws_feed.get_ohlcv.return_value = []
    eng._ws_feed.get_last_price.return_value = None
    eng._rest_feed = MagicMock()
    eng._rest_feed.get_ohlcv = AsyncMock(return_value=[])
    eng._rest_feed.get_last_price.return_value = None
    eng._sim_started = sim_started
    eng._sim_feed = MagicMock()
    eng._sim_feed.get_ohlcv.return_value = []
    eng._sim_feed.get_last_price.return_value = None
    eng._get_ohlcv_yfinance = AsyncMock(return_value=[])  # type: ignore[method-assign]
    eng._get_ohlcv_from_broker = MagicMock(return_value=[])  # type: ignore[method-assign]
    return eng


@pytest.mark.asyncio
async def test_the_websocket_buffer_answers_first_and_nothing_below_it_runs():
    eng = _stub_engine()
    eng._ws_feed.get_ohlcv.return_value = [_bar(1), _bar(2)]
    out = await eng.get_ohlcv("XAUUSD", "1h", 2)
    assert [b.timestamp for b in out] == [1, 2]
    eng._rest_feed.get_ohlcv.assert_not_called()
    eng._get_ohlcv_yfinance.assert_not_called()


@pytest.mark.asyncio
async def test_a_closed_websocket_is_skipped_for_the_rest_feed():
    eng = _stub_engine(primary_active=False)
    eng._ws_feed.get_ohlcv.return_value = [_bar(9)]  # present but not trusted while inactive
    eng._rest_feed.get_ohlcv.return_value = [_bar(5)]
    out = await eng.get_ohlcv("BTC-USD", "1h", 1)
    assert out[0].timestamp == 5
    eng._ws_feed.get_ohlcv.assert_not_called()


@pytest.mark.asyncio
async def test_simulated_bars_answer_only_when_the_watchdog_started_the_feed():
    eng = _stub_engine(sim_started=True)
    eng._sim_feed.get_ohlcv.return_value = [_bar(7)]
    out = await eng.get_ohlcv("XAUUSD", "1h", 1)
    assert out[0].timestamp == 7

    off = _stub_engine(sim_started=False)
    off._sim_feed.get_ohlcv.return_value = [_bar(7)]
    await off.get_ohlcv("XAUUSD", "1h", 1)
    off._sim_feed.get_ohlcv.assert_not_called()


@pytest.mark.asyncio
async def test_yfinance_answers_before_the_broker_fallback():
    eng = _stub_engine()
    eng._get_ohlcv_yfinance.return_value = [_bar(3)]
    out = await eng.get_ohlcv("XAUUSD", "1d", 1)
    assert out[0].timestamp == 3
    eng._get_ohlcv_from_broker.assert_not_called()


@pytest.mark.asyncio
async def test_the_broker_synthetic_bars_are_the_last_resort():
    eng = _stub_engine()
    eng._get_ohlcv_from_broker.return_value = [_bar(4)]
    out = await eng.get_ohlcv("XAUUSD", "1d", 1)
    assert out[0].timestamp == 4
    eng._get_ohlcv_from_broker.assert_called_once_with("XAUUSD", 1)


def test_broker_fallback_uses_the_static_price_and_skips_unknown_or_zero_prices(monkeypatch):
    eng = RealTimePriceEngine({})
    broker = SimpleNamespace(market_prices={"XAUUSD": 2000.0, "ZERO": 0.0})
    monkeypatch.setattr(_APP_STATE_MODULE, "app_state", SimpleNamespace(broker=broker), raising=False)

    bars = eng._get_ohlcv_from_broker("XAUUSD", 3)
    assert len(bars) == 3
    assert {b.close for b in bars} == {2000.0}  # constant, no movement fabricated
    assert all(b.volume == 0.0 for b in bars)
    assert bars[0].timestamp < bars[-1].timestamp
    assert eng._get_ohlcv_from_broker("ZERO", 3) == []
    assert eng._get_ohlcv_from_broker("NOT_LISTED", 3) == []


def test_broker_fallback_degrades_to_empty_without_a_broker(monkeypatch):
    eng = RealTimePriceEngine({})
    monkeypatch.setattr(_APP_STATE_MODULE, "app_state", SimpleNamespace(broker=None), raising=False)
    assert eng._get_ohlcv_from_broker("XAUUSD", 2) == []


def test_last_price_prefers_websocket_then_rest_then_simulated():
    eng = _stub_engine(sim_started=True)
    eng._ws_feed.get_last_price.return_value = _tick(mid=1.0)
    eng._rest_feed.get_last_price.return_value = _tick(mid=2.0)
    eng._sim_feed.get_last_price.return_value = _tick(mid=3.0)
    assert eng.get_last_price("XAUUSD").mid == 1.0

    eng._ws_feed.get_last_price.return_value = None
    assert eng.get_last_price("XAUUSD").mid == 2.0

    eng._rest_feed.get_last_price.return_value = None
    assert eng.get_last_price("XAUUSD").mid == 3.0


def test_last_price_ignores_the_simulated_feed_unless_started_and_returns_none_when_empty():
    eng = _stub_engine(sim_started=False)
    eng._sim_feed.get_last_price.return_value = _tick(mid=3.0)
    assert eng.get_last_price("XAUUSD") is None
