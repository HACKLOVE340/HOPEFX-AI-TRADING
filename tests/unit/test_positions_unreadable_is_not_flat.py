# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Lane 1 item 8: "could not read the positions" is not "no positions".

An empty list is a statement that the account is flat. Five readers returned one
when they could not read at all, so reconciliation, close-all and exposure checks
saw a flat account that might not be:

* Binance ``get_positions``: not connected -> ``[]``; any request failure -> ``[]``.
* CCXT ``get_positions``: any failure -> ``[]``.
* MT5 ``get_positions``: ``mt5.positions_get()`` returns ``None`` on an error
  (an empty tuple means "none") and that ``None`` became ``[]``.
* C++ shim ``get_positions``: always ``[]``; the shim cannot read positions.
* ``AsyncExecutionEngine.get_positions``: a venue that failed was skipped, so
  ``close_all_positions`` flattened what it could read and reported success.

Each now raises ``BrokerUnavailableError`` (or, for the engine,
``PositionsUnreadable``). An account that really is flat still returns ``[]``.
"""

from __future__ import annotations

import asyncio
import types
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit


def _unavailable():
    from brokers.base import BrokerUnavailableError

    return BrokerUnavailableError


# ── Binance ────────────────────────────────────────────────────────────────


def _binance(connected=True):
    from brokers.binance import BinanceConnector

    broker = BinanceConnector.__new__(BinanceConnector)
    broker.connected = connected
    broker.base_url = "https://example.invalid"
    broker.session = MagicMock()
    broker._sign = lambda params: params
    return broker


def test_binance_not_connected_raises():
    with pytest.raises(_unavailable()):
        _binance(connected=False).get_positions()


def test_binance_request_failure_raises():
    broker = _binance()
    broker.session.get.side_effect = OSError("connection reset")
    with pytest.raises(_unavailable()):
        broker.get_positions()


def test_binance_flat_account_is_empty():
    broker = _binance()
    account = MagicMock()
    account.json.return_value = {"balances": [{"asset": "BTC", "free": "0", "locked": "0"}]}
    prices = MagicMock(ok=True)
    prices.json.return_value = []
    broker.session.get.side_effect = [account, prices]
    assert broker.get_positions() == []


# ── CCXT ───────────────────────────────────────────────────────────────────


def test_ccxt_fetch_failure_raises():
    from brokers.ccxt_connector import CCXTConnector

    broker = CCXTConnector.__new__(CCXTConnector)
    broker._require_connected = lambda: None
    broker._exchange = MagicMock()
    broker._exchange.has = {"fetchPositions": True}
    broker._exchange.fetch_positions.side_effect = RuntimeError("exchange 503")
    with pytest.raises(_unavailable()):
        broker.get_positions()


# ── MT5 ────────────────────────────────────────────────────────────────────


@pytest.fixture
def fake_mt5(monkeypatch):
    import brokers.mt5 as mod

    fake = types.SimpleNamespace(positions_get=lambda **kw: None, last_error=lambda: (-1, "terminal busy"))
    monkeypatch.setattr(mod, "mt5", fake, raising=False)
    return fake


def _mt5():
    from brokers.mt5 import MT5Connector

    broker = MT5Connector.__new__(MT5Connector)
    broker.connected = True
    return broker


def test_mt5_none_from_positions_get_raises(fake_mt5):
    with pytest.raises(_unavailable()):
        _mt5().get_positions()


def test_mt5_empty_tuple_is_flat(fake_mt5):
    fake_mt5.positions_get = lambda **kw: ()
    assert _mt5().get_positions() == []


# ── C++ shim ───────────────────────────────────────────────────────────────


def test_cpp_shim_cannot_read_positions_and_says_so():
    from brokers.cpp_shim_connector import CPPShimConnector

    broker = CPPShimConnector.__new__(CPPShimConnector)
    with pytest.raises(_unavailable()):
        broker.get_positions()


# ── AsyncExecutionEngine ───────────────────────────────────────────────────


def _engine(results):
    from execution.async_engine import AsyncExecutionEngine

    engine = AsyncExecutionEngine.__new__(AsyncExecutionEngine)
    engine.brokers = dict.fromkeys(results)
    engine.position_cache = {}
    engine._position_cache_time = 0.0
    submitted = []

    async def request(venue, method, *a, **k):
        value = results[venue]
        if isinstance(value, Exception):
            raise value
        return [dict(p) for p in value]

    async def batch(orders):
        submitted.extend(orders)
        return [o.id for o in orders]

    engine._rate_limited_request = request
    engine.batch_submit = batch
    return engine, submitted


def test_engine_positions_raise_when_a_venue_cannot_be_read():
    from execution.async_engine import PositionsUnreadable

    engine, _ = _engine({"a": [{"symbol": "XAUUSD", "quantity": 1.0}], "b": OSError("timeout")})
    with pytest.raises(PositionsUnreadable):
        asyncio.run(engine.get_positions())


def test_close_all_refuses_a_partial_view_and_sends_nothing():
    from execution.async_engine import PositionsUnreadable

    engine, submitted = _engine({"a": [{"symbol": "XAUUSD", "quantity": 1.0}], "b": RuntimeError("down")})
    with pytest.raises(PositionsUnreadable):
        asyncio.run(engine.close_all_positions())
    assert submitted == [], "a partial flatten was sent and would have been reported as done"


def test_engine_all_venues_read_still_flattens():
    engine, submitted = _engine({"a": [{"symbol": "XAUUSD", "quantity": 1.0}], "b": []})
    asyncio.run(engine.close_all_positions())
    assert len(submitted) == 1
