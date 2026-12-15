# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Tests for execution/redis_state.py — RedisStateStore, AsyncRedisStateStore."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from execution.redis_state import AsyncRedisStateStore, RedisStateStore, create_state_store


def _mock_redis() -> MagicMock:
    r = MagicMock()
    r.set.return_value = True
    r.get.return_value = None
    r.delete.return_value = 1
    r.sadd.return_value = 1
    r.srem.return_value = 1
    r.smembers.return_value = set()
    return r


class _FakeRedis:
    """A dict-backed stand-in for the four Redis calls the store makes.

    Unlike a bare MagicMock it keeps what was written, so a test can read the
    store's own output back through ``load_orders`` / ``load_positions``.
    """

    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.ttl: dict[str, int | None] = {}
        self.sets: dict[str, set[str]] = {}

    def set(self, key, value, ex=None):
        self.kv[key] = value
        self.ttl[key] = ex
        return True

    def get(self, key):
        return self.kv.get(key)

    def delete(self, key):
        return int(self.kv.pop(key, None) is not None)

    def sadd(self, key, member):
        self.sets.setdefault(key, set()).add(member)
        return 1

    def srem(self, key, member):
        self.sets.get(key, set()).discard(member)
        return 1

    def smembers(self, key):
        return set(self.sets.get(key, set()))


class TestRedisStateStore:
    def test_save_order_calls_set(self):
        r = _mock_redis()
        store = RedisStateStore(r)
        store.save_order({"id": "ord1", "symbol": "XAUUSD", "side": "buy"})
        r.set.assert_called_once()
        r.sadd.assert_called_once()
        key, payload = r.set.call_args.args
        assert key == "hopefx:orders:ord1"
        written = json.loads(payload)
        assert {k: written[k] for k in ("id", "symbol", "side")} == {"id": "ord1", "symbol": "XAUUSD", "side": "buy"}
        assert r.set.call_args.kwargs == {"ex": 7 * 24 * 3600}
        assert r.sadd.call_args.args == ("hopefx:orders:index", "ord1")

    def test_save_order_no_id_skipped(self):
        r = _mock_redis()
        store = RedisStateStore(r)
        store.save_order({"symbol": "XAUUSD"})  # no id
        r.set.assert_not_called()
        # Against a store that keeps state: nothing written, nothing indexed.
        fake = _FakeRedis()
        RedisStateStore(fake).save_order({"symbol": "XAUUSD"})
        assert fake.kv == {} and fake.sets == {}
        assert RedisStateStore(fake).load_orders() == []

    def test_remove_order(self):
        r = _mock_redis()
        store = RedisStateStore(r)
        store.remove_order("ord1")
        r.delete.assert_called_once()
        r.srem.assert_called_once()
        # Round trip: a saved order is gone from the store after removal,
        # while a sibling order survives.
        fake = _FakeRedis()
        live = RedisStateStore(fake)
        live.save_order({"id": "ord1", "symbol": "XAUUSD"})
        live.save_order({"id": "ord2", "symbol": "XAUUSD"})
        live.remove_order("ord1")
        assert [o["id"] for o in live.load_orders()] == ["ord2"]
        assert "hopefx:orders:ord1" not in fake.kv

    def test_load_orders_empty(self):
        r = _mock_redis()
        r.smembers.return_value = set()
        store = RedisStateStore(r)
        orders = store.load_orders()
        assert orders == []

    def test_load_orders_with_data(self):
        r = _mock_redis()
        r.smembers.return_value = {b"ord1"}
        r.get.return_value = json.dumps({"id": "ord1", "symbol": "XAUUSD"}).encode()
        store = RedisStateStore(r)
        orders = store.load_orders()
        assert len(orders) == 1
        assert orders[0]["id"] == "ord1"

    def test_save_position(self):
        r = _mock_redis()
        store = RedisStateStore(r)
        store.save_position({"symbol": "XAUUSD", "side": "long", "quantity": 1.0})
        r.set.assert_called_once()
        r.sadd.assert_called_once()
        fake = _FakeRedis()
        live = RedisStateStore(fake)
        live.save_position({"symbol": "XAUUSD", "side": "long", "quantity": 1.0})
        (restored,) = live.load_positions()
        assert {k: restored[k] for k in ("symbol", "side", "quantity")} == {
            "symbol": "XAUUSD",
            "side": "long",
            "quantity": 1.0,
        }
        assert fake.ttl["hopefx:positions:XAUUSD"] == 7 * 24 * 3600

    def test_remove_position(self):
        r = _mock_redis()
        store = RedisStateStore(r)
        store.remove_position("XAUUSD")
        r.delete.assert_called_once()
        r.srem.assert_called_once()
        fake = _FakeRedis()
        live = RedisStateStore(fake)
        live.save_position({"symbol": "XAUUSD", "quantity": 1.0})
        live.save_position({"symbol": "EURUSD", "quantity": 2.0})
        live.remove_position("XAUUSD")
        assert [p["symbol"] for p in live.load_positions()] == ["EURUSD"]
        assert fake.sets["hopefx:positions:index"] == {"EURUSD"}

    def test_load_positions_empty(self):
        r = _mock_redis()
        r.smembers.return_value = set()
        store = RedisStateStore(r)
        positions = store.load_positions()
        assert positions == []

    def test_load_state_on_boot(self):
        r = _mock_redis()
        r.smembers.return_value = set()
        store = RedisStateStore(r)
        state = store.load_state_on_boot()
        assert "orders" in state
        assert "positions" in state

    def test_connection_error_handled(self, caplog):
        r = _mock_redis()
        r.set.side_effect = ConnectionError("Redis down")
        store = RedisStateStore(r)
        # Should not raise — errors are logged
        with caplog.at_level("ERROR", logger="execution.redis_state"):
            result = store.save_order({"id": "ord1", "symbol": "XAUUSD"})
        assert result is None
        assert "RedisStateStore.save_order error: Redis down" in caplog.text
        # The index write after the failed SET was never reached, so the
        # order is not left indexed without its payload.
        assert r.sadd.call_args is None

    def test_save_order_uses_order_id_key(self):
        r = _mock_redis()
        store = RedisStateStore(r)
        store.save_order({"order_id": "ord99", "symbol": "XAUUSD"})
        call_args = r.set.call_args[0]
        assert "ord99" in call_args[0]


class TestAsyncRedisStateStore:
    @pytest.mark.asyncio
    async def test_save_order_async(self):
        r = MagicMock()
        r.set = MagicMock(return_value=None)
        r.sadd = MagicMock(return_value=None)

        async def _async_true(*a, **kw):
            return True

        r.set = MagicMock(side_effect=_async_true)

        store = AsyncRedisStateStore(r)
        # Just verify it doesn't crash on construction
        assert store._r is r

    @pytest.mark.asyncio
    async def test_load_state_on_boot_async(self):
        r = MagicMock()

        async def _smembers(key):
            return set()

        r.smembers = _smembers
        store = AsyncRedisStateStore(r)
        state = await store.load_state_on_boot()
        assert "orders" in state
        assert "positions" in state


class TestCreateStateStore:
    def test_sync_store(self):
        r = _mock_redis()
        store = create_state_store(r, async_client=False)
        assert isinstance(store, RedisStateStore)

    def test_async_store(self):
        r = _mock_redis()
        store = create_state_store(r, async_client=True)
        assert isinstance(store, AsyncRedisStateStore)
