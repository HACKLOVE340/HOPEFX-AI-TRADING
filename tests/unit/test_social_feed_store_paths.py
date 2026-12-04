"""api/social_feed.py storage helpers: Redis when it answers, the in-process
fallback when Redis is absent or fails, and the same answers either way."""

from __future__ import annotations

import pytest

import api.social_feed as feed


class _FakeRedis:
    def __init__(self) -> None:
        self.kv: dict = {}
        self.z: dict = {}
        self.h: dict = {}
        self.lists: dict = {}

    def setex(self, key, ttl, value):
        self.kv[key] = value.encode() if isinstance(value, str) else value

    def get(self, key):
        return self.kv.get(key)

    def zadd(self, key, mapping):
        self.z.setdefault(key, {}).update(mapping)

    def zrevrange(self, key, start, stop):
        items = sorted(self.z.get(key, {}).items(), key=lambda kv: kv[1], reverse=True)
        return [k for k, _ in items][start : stop + 1]

    def hset(self, key, field, value):
        self.h.setdefault(key, {})[field] = value.encode()

    def hget(self, key, field):
        return self.h.get(key, {}).get(field)

    def hdel(self, key, field):
        self.h.get(key, {}).pop(field, None)

    def expire(self, key, ttl):
        return True

    def rpush(self, key, value):
        self.lists.setdefault(key, []).append(value)

    def lrange(self, key, start, stop):
        return list(self.lists.get(key, []))


class _BrokenRedis:
    def __getattr__(self, name):
        def fail(*_a, **_k):
            raise ConnectionError("redis down")

        return fail


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(feed, "_feed_items", {})
    monkeypatch.setattr(feed, "_reactions", {})
    monkeypatch.setattr(feed, "_comments", {})


def _exercise():
    feed._feed_set("s1", {"id": "s1", "is_public": True})
    feed._feed_set("s2", {"id": "s2", "is_public": False})
    assert feed._feed_get("s1") == {"id": "s1", "is_public": True}
    assert [i["id"] for i in feed._feed_all_public()] == ["s1"]

    feed._reaction_set("s1", "u1", "like")
    assert feed._reaction_get("s1", "u1") == "like"
    feed._reaction_del("s1", "u1")
    assert feed._reaction_get("s1", "u1") is None

    feed._comment_append("s1", {"text": "hi"})
    assert feed._comments_get("s1") == [{"text": "hi"}]


def test_the_redis_path(monkeypatch):
    fake = _FakeRedis()
    monkeypatch.setattr(feed, "_get_sync_redis", lambda: fake)
    _exercise()
    assert "social:feed:s1" in fake.kv  # it really went to Redis


def test_the_fallback_when_redis_is_absent(monkeypatch):
    monkeypatch.setattr(feed, "_get_sync_redis", lambda: None)
    _exercise()
    assert "s1" in feed._feed_items


def test_the_fallback_when_redis_fails(monkeypatch):
    monkeypatch.setattr(feed, "_get_sync_redis", lambda: _BrokenRedis())
    _exercise()
    assert "s1" in feed._feed_items


def test_get_sync_redis_never_raises(monkeypatch):
    import cache.redis_pool as pool

    def boom():
        raise RuntimeError("no pool")

    monkeypatch.setattr(pool, "get_sync_client", boom)
    assert feed._get_sync_redis() is None


# ── copy-trading handlers, called directly (their plan gate is tested elsewhere) ──

import asyncio
from types import SimpleNamespace

from fastapi import HTTPException


@pytest.fixture
def store(monkeypatch):
    data: dict = {}

    def _set(key, value, **_k):
        data[key] = value
        return True

    monkeypatch.setattr(feed, "db_get", lambda key: data.get(key))
    monkeypatch.setattr(feed, "db_set", _set)
    # `db_set_or_refuse` calls api.db_store's OWN `db_set`, not the name bound in the
    # feed module, so a stub on `feed` alone leaves the real (database) write in place
    # and a unit test without a schema gets the 503 refusal (hosted run 47319785208).
    import api.db_store as _db_store

    monkeypatch.setattr(_db_store, "db_set", _set)
    monkeypatch.setattr(feed, "_copy_relationships", {})
    return data


def _profiles(monkeypatch, profile):
    import social.profiles as sp

    monkeypatch.setattr(sp, "TraderProfileManager", lambda: SimpleNamespace(get_profile=lambda _id: profile))


def test_copy_trader_refuses_self_unknown_and_not_enabled(store, monkeypatch):
    me = SimpleNamespace(sub="me-0000000")
    req = feed.CopyTradeRequest(allocation_amount=1000)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(feed.copy_trader("me-0000000", req, me))
    assert exc.value.status_code == 400

    _profiles(monkeypatch, None)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(feed.copy_trader("t-1111111", req, me))
    assert exc.value.status_code == 404

    _profiles(monkeypatch, SimpleNamespace(copy_trading_enabled=False))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(feed.copy_trader("t-1111111", req, me))
    assert exc.value.status_code == 403


def test_copy_trader_records_one_subscription_per_trader(store, monkeypatch):
    _profiles(monkeypatch, SimpleNamespace(copy_trading_enabled=True))
    me = SimpleNamespace(sub="me-0000000")
    req = feed.CopyTradeRequest(allocation_amount=1000)
    first = asyncio.run(feed.copy_trader("t-1111111", req, me))
    asyncio.run(feed.copy_trader("t-1111111", req, me))
    assert first["status"] == "subscribed"
    assert len(store["copy_subscriptions"]["me-0000000"]) == 1


def test_copy_alias_stop_update_and_history(store):
    me = SimpleNamespace(sub="me")
    feed._user_copies("me").append({"trader_id": "t1", "status": "active", "allocation_amount": 100})

    assert asyncio.run(feed._copy_active_alias(me))[0]["trader_id"] == "t1"
    updated = asyncio.run(feed._copy_update_allocation("t1", feed.CopyAllocationBody(allocation_amount=250), me))
    assert updated["allocation_amount"] == 250
    assert asyncio.run(feed._copy_stop_alias("t1", me))["status"] == "stopped"
    assert asyncio.run(feed._copy_history(50, me))["total"] == 1

    for call in (
        lambda: feed._copy_stop_alias("t1", me),
        lambda: feed._copy_update_allocation("t1", feed.CopyAllocationBody(allocation_amount=1), me),
    ):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(call())
        assert exc.value.status_code == 404
