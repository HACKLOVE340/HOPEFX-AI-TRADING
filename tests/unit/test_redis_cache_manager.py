"""cache/redis_manager.py — the cache and the distributed lock had no tests.

`RedisCacheManager` (398 statements, 0% covered) is the shared cache every
market-data and session read goes through, and `DistributedLock` is what keeps
two workers from submitting the same order. Both ran unverified.

These tests run the real code against `fakeredis`, injected as the client.
What is asserted is what would hurt if it broke silently:
- values round-trip, including DataFrames (so cached market data is not lost),
- a Redis failure degrades to a miss or False, never an exception into a caller,
- the lock is mutually exclusive, and a holder cannot be displaced or released
  by a caller that does not own it.
"""

from __future__ import annotations

from datetime import timedelta

import fakeredis
import pandas as pd
import pytest

from cache.redis_manager import DistributedLock, RedisCacheManager


class _BrokenRedis:
    """Every call fails the way a dropped connection does."""

    def __getattr__(self, name):
        def _fail(*_a, **_k):
            raise ConnectionError("redis is down")

        return _fail


class _InfoStub(fakeredis.FakeRedis):
    """fakeredis in this build does not implement INFO. Only INFO is stubbed,
    with the field names a real Redis 7 server returns, so the parsing of those
    fields is what gets tested."""

    def info(self, section=None):
        server = {"redis_version": "7.2.4", "used_memory_human": "1.10M", "connected_clients": 3}
        if section == "server":
            return server
        if section == "keyspace":
            return {"db3": {"keys": 1, "expires": 1, "avg_ttl": 25000}}
        return {
            **server,
            "used_memory": 1153024,
            "total_commands_processed": 512,
            "instantaneous_ops_per_sec": 7,
            "keyspace": {"db3": {"keys": 1}},
        }


@pytest.fixture
def cache():
    manager = RedisCacheManager(host="cache.test", port=6390, db=3)
    manager.client = _InfoStub()
    return manager


def test_a_dict_round_trips_with_its_ttl(cache):
    assert cache.set("quote:EURUSD", {"bid": 1.0812, "ask": 1.0814}, ttl=timedelta(seconds=30))
    assert cache.get("quote:EURUSD") == {"bid": 1.0812, "ask": 1.0814}
    assert 0 < cache.client.ttl("quote:EURUSD") <= 30


def test_a_dataframe_round_trips(cache):
    frame = pd.DataFrame({"open": [1.0, 1.1], "close": [1.2, 1.3]})
    cache.set_market_data("EURUSD", "1h", frame)
    loaded = cache.get_market_data("EURUSD", "1h")
    assert loaded is not None
    assert list(loaded["close"]) == [1.2, 1.3]


def test_a_missing_key_is_none(cache):
    assert cache.get("never-written") is None


def test_a_redis_failure_is_a_miss_not_an_exception():
    cache = RedisCacheManager(host="cache.test", port=6390, db=3)
    cache.client = _BrokenRedis()
    assert cache.get("anything") is None
    assert cache.set("anything", {"x": 1}) is False
    assert cache.delete("anything") is False
    assert cache.mget(["a", "b"]) == [None, None]
    assert cache.mset({"a": 1}) is False
    assert cache.invalidate_pattern("*") == 0


def test_delete_reports_whether_the_key_existed(cache):
    cache.set("k", 1)
    assert cache.delete("k") is True
    assert cache.delete("k") is False


def test_mget_is_aligned_to_the_requested_keys(cache):
    cache.mset({"a": 1, "c": 3})
    assert cache.mget(["a", "b", "c"]) == [1, None, 3]
    assert cache.mget([]) == []


def test_invalidate_pattern_removes_only_matching_keys(cache):
    cache.mset({"quote:EURUSD": 1, "quote:GBPUSD": 2, "session:abc": 3})
    assert cache.invalidate_pattern("quote:*") == 2
    assert cache.get("session:abc") == 3
    assert cache.get("quote:EURUSD") is None


def test_health_check_reports_ok_and_reports_an_outage(cache):
    healthy = cache.health_check()
    assert healthy["status"] == "ok"
    assert healthy["redis_version"] == "7.2.4"
    cache.client = _BrokenRedis()
    down = cache.health_check()
    assert down["status"] == "error"
    assert "redis is down" in down["detail"]


def test_stats_returns_keyspace_figures(cache):
    cache.set("k", 1)
    stats = cache.stats()
    assert stats["used_memory_bytes"] == 1153024
    assert stats["total_commands_processed"] == 512
    assert stats["keyspace"]["db3"]["keys"] == 1


def test_a_second_holder_is_refused_while_the_first_holds_the_lock():
    client = fakeredis.FakeRedis()
    first = DistributedLock(client, "order_submit", auto_renew=False)
    second = DistributedLock(client, "order_submit", auto_renew=False)
    assert first.acquire(timeout=1)
    assert second.acquire(timeout=0.05) is False
    assert first.is_held and not second.is_held
    assert first.release() is True
    assert second.acquire(timeout=1) is True
    second.release()


def test_a_non_owner_cannot_release_someone_elses_lock():
    client = fakeredis.FakeRedis()
    holder = DistributedLock(client, "order_submit", auto_renew=False)
    assert holder.acquire(timeout=1)
    # Another process replaces the lock's value (e.g. after a lapse). The
    # original holder must not be able to delete the new owner's lock.
    client.set("order_submit", "someone-else")
    assert holder.release() is False
    assert client.get("order_submit") == b"someone-else"


def test_a_with_block_raises_when_the_lock_is_held_elsewhere():
    client = fakeredis.FakeRedis()
    DistributedLock(client, "order_submit", auto_renew=False).acquire(timeout=1)
    with pytest.raises(TimeoutError, match="order_submit"):
        with DistributedLock(client, "order_submit", auto_renew=False, retry_interval_ms=10):
            pass


def test_a_with_block_releases_on_exit():
    client = fakeredis.FakeRedis()
    lock = DistributedLock(client, "order_submit", auto_renew=False)
    with lock:
        assert lock.is_held
    assert not lock.is_held
    assert client.get("order_submit") is None


# ── stream consumer group: how work is handed between workers ─────────────────

from cache.redis_manager import StreamConsumerGroup


def _group(client, consumer: str) -> StreamConsumerGroup:
    return StreamConsumerGroup(client, stream="orders", group="executors", consumer=consumer)


def test_a_published_message_is_delivered_once_to_the_group():
    client = fakeredis.FakeRedis()
    producer = _group(client, "producer")
    worker = _group(client, "worker-1")
    msg_id = producer.publish({"symbol": "EURUSD", "qty": 2})
    assert isinstance(msg_id, str)
    delivered = worker.read(count=10)
    assert [mid for mid, _ in delivered] == [msg_id]
    assert delivered[0][1] == {"symbol": "EURUSD", "qty": 2}
    assert worker.read(count=10) == [], "a delivered message must not be delivered again"


def test_an_unacknowledged_message_stays_pending_until_acked():
    client = fakeredis.FakeRedis()
    producer = _group(client, "producer")
    worker = _group(client, "worker-1")
    msg_id = producer.publish({"order": 1})
    worker.read(count=10)
    assert worker.ack(msg_id) == 1
    assert worker.ack(msg_id) == 0, "acknowledging twice must not count twice"


def test_publish_failure_returns_none_instead_of_raising():
    assert _group(_BrokenRedis(), "worker-1").publish({"x": 1}) is None
    assert _group(_BrokenRedis(), "worker-1").read() == []
