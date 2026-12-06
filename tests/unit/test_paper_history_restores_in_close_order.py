# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A Redis restore puts the paper account's closed trades back in the order they closed.

The history is stored in a Redis HASH (`RedisStateStore.save_paper_trade`), and a
hash returns its values in no defined order: a real Redis moves a hash to its
unordered encoding once a value passes 64 bytes, which every trade record does.
Every account operation under `invoke_consistent` restores the book first, so a
restore that kept the hash's order reshuffled `_closed_trades`.

Found by hosted CI, which has a real `redis:7` on localhost:
`test_paper_close_reports_gross_and_fees.py::test_the_account_ends_exactly_where_it_did_before_this_change`
read the same five net P&L figures in a different order on each interpreter
(3.12: -4, 9, -2, ...; 3.11: 9, -2, ...). The figures themselves were right.
fakeredis keeps insertion order, so this test scrambles the stored order itself.
"""

from __future__ import annotations

import asyncio
import json

import pytest

pytestmark = pytest.mark.unit


def _broker(redis, namespace):
    from brokers.paper_trading import PaperTradingBroker
    from execution.redis_state import RedisStateStore

    broker = PaperTradingBroker(
        config={"initial_balance": 100_000, "slippage_model": "zero"},
        user_id="alice",
        namespace=namespace,
    )
    broker._redis_state = RedisStateStore(redis, namespace=namespace, state_ttl=None)
    asyncio.run(broker.connect())
    return broker


def test_a_restore_returns_the_history_in_close_order():
    fakeredis = pytest.importorskip("fakeredis")
    from brokers.base import OrderSide, OrderType

    redis = fakeredis.FakeStrictRedis()
    first = _broker(redis, "history-order")
    for exit_price in (2010.0, 2020.0, 2030.0, 2040.0):
        first.update_market_price("XAUUSD", 2000.0)
        first.invoke_consistent("place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0)
        first.update_market_price("XAUUSD", exit_price)
        first.invoke_consistent("close_position", "XAUUSD")
    closed_ids = [t.trade_id for t in first._closed_trades]
    assert len(closed_ids) == 4

    # Re-store the hash in reverse, as an unordered real-Redis hash may return it.
    key = first._redis_state._paper_trades_key
    stored = {k: redis.hget(key, k) for k in redis.hkeys(key)}
    assert {json.loads(v)["trade_id"] for v in stored.values()} == set(closed_ids)
    redis.delete(key)
    for field in sorted(stored, key=lambda f: closed_ids.index(json.loads(stored[f])["trade_id"]), reverse=True):
        redis.hset(key, field, stored[field])
    assert [json.loads(v)["trade_id"] for v in redis.hvals(key)] == list(reversed(closed_ids)), (
        "the scramble did not take, so this test would prove nothing"
    )

    second = _broker(redis, "history-order")
    assert [t.trade_id for t in second._closed_trades] == closed_ids
    # An operation on the same broker restores again; the order must hold there too.
    second.invoke_consistent("get_positions")
    assert [t.trade_id for t in second._closed_trades] == closed_ids


def test_a_restore_returns_open_positions_in_the_order_they_opened():
    """The open book is indexed by a Redis SET, which has no order either.

    `close_all_positions` closes in the book's order, so a restore that kept the
    set's order changed which position closed first — the second half of the
    hosted-CI ordering failure: on 3.11 the history ended `-13900, -8` (EURUSD
    closed before XAUUSD) although XAUUSD was opened first.
    """
    fakeredis = pytest.importorskip("fakeredis")
    from brokers.base import OrderSide, OrderType

    redis = fakeredis.FakeStrictRedis()
    broker = _broker(redis, "position-order")
    broker.update_market_price("XAUUSD", 2000.0)
    broker.invoke_consistent("place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0)
    broker.update_market_price("EURUSD", 1.1)
    broker.invoke_consistent("place_order", "EURUSD", OrderSide.BUY, OrderType.MARKET, 1000.0)
    assert list(broker.positions) == ["XAUUSD", "EURUSD"]

    # Hand the restore the set's members in the other order, as a real Redis may.
    store = broker._redis_state
    loaded = store.load_positions

    def reversed_positions():
        return sorted(loaded(), key=lambda p: ["XAUUSD", "EURUSD"].index(p["symbol"]), reverse=True)

    store.load_positions = reversed_positions
    assert [p["symbol"] for p in store.load_positions()] == ["EURUSD", "XAUUSD"], "the reversal did not take"

    broker.invoke_consistent("get_positions")
    assert list(broker.positions) == ["XAUUSD", "EURUSD"]

    asyncio.run(broker.close_all_positions())
    assert [t.symbol for t in broker._closed_trades] == ["XAUUSD", "EURUSD"]
