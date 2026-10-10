# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.unit


def _broker(redis, namespace):
    from brokers.paper_trading import PaperTradingBroker
    from execution.redis_state import RedisStateStore

    broker = PaperTradingBroker(
        config={"initial_balance": 10_000, "slippage_model": "zero"},
        user_id="alice",
        namespace=namespace,
    )
    broker._redis_state = RedisStateStore(redis, namespace=namespace, state_ttl=None)
    asyncio.run(broker.connect())
    broker.update_market_price("XAUUSD", 2000)
    return broker


def test_restore_removes_a_position_closed_by_another_worker():
    fakeredis = pytest.importorskip("fakeredis")
    from brokers.base import OrderSide, OrderType

    redis = fakeredis.FakeStrictRedis()
    first = _broker(redis, "worker-coherence")
    second = _broker(redis, "worker-coherence")

    first.invoke_consistent("place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0)
    assert len(second.invoke_consistent("get_positions")) == 1

    first.update_market_price("XAUUSD", 2100)
    first.invoke_consistent("close_position", "XAUUSD")
    assert second.invoke_consistent("get_positions") == []


def test_two_workers_serialize_updates_to_one_paper_account():
    fakeredis = pytest.importorskip("fakeredis")
    from brokers.base import OrderSide, OrderType

    redis = fakeredis.FakeStrictRedis()
    first = _broker(redis, "serialized-account")
    second = _broker(redis, "serialized-account")

    first.invoke_consistent("place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0)
    second.invoke_consistent("place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 2.0)

    positions = first.invoke_consistent("get_positions")
    assert len(positions) == 1
    assert positions[0].quantity == pytest.approx(3.0)


def test_multi_worker_paper_account_fails_closed_without_redis(monkeypatch):
    from brokers.paper_trading import PaperTradingBroker

    monkeypatch.setenv("API_WORKERS", "4")
    broker = PaperTradingBroker(user_id="alice", namespace="no-redis")
    broker._redis_state = None
    broker.connected = True

    with pytest.raises(RuntimeError, match="Redis is required"):
        broker.invoke_consistent("get_closed_trades")


def test_equity_history_survives_a_new_broker_instance():
    fakeredis = pytest.importorskip("fakeredis")
    from brokers.base import OrderSide, OrderType
    from execution.redis_state import RedisStateStore
    from brokers.paper_trading import PaperTradingBroker

    redis = fakeredis.FakeStrictRedis()
    first = _broker(redis, "equity-restart")
    first.invoke_consistent("place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0)
    first.update_market_price("XAUUSD", 2100)
    first.invoke_consistent("get_account_info")
    expected = list(first._equity_history)

    second = PaperTradingBroker(
        config={"initial_balance": 10_000, "slippage_model": "zero"},
        user_id="alice",
        namespace="equity-restart",
    )
    second._redis_state = RedisStateStore(redis, namespace="equity-restart", state_ttl=None)
    asyncio.run(second.connect())

    assert list(second._equity_history) == expected
