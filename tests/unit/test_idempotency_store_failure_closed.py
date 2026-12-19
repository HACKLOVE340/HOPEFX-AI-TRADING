"""A broken shared store must not silently become a per-worker store."""

import json
from unittest.mock import Mock

import pytest

from core import idempotency as idem

pytestmark = pytest.mark.unit


@pytest.fixture
def failed_redis(monkeypatch):
    client = Mock()
    client.set.side_effect = ConnectionError("lost Redis")
    client.get.side_effect = ConnectionError("lost Redis")
    client.delete.side_effect = ConnectionError("lost Redis")
    monkeypatch.setattr(idem, "_redis", lambda: client)
    monkeypatch.setattr(idem, "_local", {})
    return client


@pytest.mark.parametrize("operation", ["begin", "read", "complete", "unknown", "release"])
def test_redis_operation_failure_never_uses_local_store(failed_redis, operation):
    actions = {
        "begin": lambda: idem.begin("user", "key", {}),
        "read": lambda: idem._get("key"),
        "complete": lambda: idem.complete("user", "key", {}, {"order_id": "1"}),
        "unknown": lambda: idem.mark_unknown("user", "key", {}),
        "release": lambda: idem.release("user", "key"),
    }
    with pytest.raises(idem.IdempotencyUnavailable):
        actions[operation]()
    assert idem._local == {}


def test_missing_record_after_failed_reservation_does_not_overwrite_competing_claim(monkeypatch):
    class RacingStore:
        def __init__(self):
            self.records = {}

        def set(self, key, value, *, nx=False, ex=None):
            if nx:
                return False  # previous claim disappears before read
            self.records[key] = value
            return True

        def get(self, key):
            # Another worker wins just after the missing read is observed.
            self.records[key] = "new owner"

    store = RacingStore()
    monkeypatch.setattr(idem, "_redis", lambda: store)
    with pytest.raises(idem.IdempotencyConflict):
        idem.begin("user", "key", {})
    assert store.records[idem._full_key("user", "key")] == "new owner"


@pytest.mark.parametrize("value", ["not json", "null", "[]", json.dumps(1)])
def test_corrupt_entry_never_becomes_a_new_claim(monkeypatch, value):
    import fakeredis

    store = fakeredis.FakeRedis(decode_responses=True)
    full = idem._full_key("user", "key")
    store.set(full, value)
    monkeypatch.setattr(idem, "_redis", lambda: store)
    with pytest.raises(idem.IdempotencyConflict):
        idem.begin("user", "key", {})
    assert store.get(full) == value


def test_reservation_timeout_after_server_write_does_not_create_local_claim(monkeypatch):
    class RedisWithLostReply:
        def __init__(self):
            self.data = {}
            self.lose_reply = True

        def set(self, key, value, *, nx=False, ex=None):
            if nx and key in self.data:
                return False
            self.data[key] = value
            if self.lose_reply:
                self.lose_reply = False
                raise TimeoutError("response lost after write")
            return True

        def get(self, key):
            return self.data.get(key)

    store = RedisWithLostReply()
    monkeypatch.setattr(idem, "_redis", lambda: store)
    monkeypatch.setattr(idem, "_local", {})
    with pytest.raises(idem.IdempotencyUnavailable):
        idem.begin("user", "key", {"symbol": "XAUUSD"})
    assert not idem._local
    with pytest.raises(idem.IdempotencyConflict):
        idem.begin("user", "key", {"symbol": "XAUUSD"})


def test_local_reservation_has_one_winner_across_threads(monkeypatch):
    import concurrent.futures
    import threading
    import time

    class SlowLookup(dict):
        def get(self, *args):
            result = super().get(*args)
            time.sleep(0.01)  # deliberately open the old read-then-write race
            return result

    monkeypatch.setattr(idem, "_redis", lambda: None)
    monkeypatch.setattr(idem, "_local", SlowLookup())
    barrier = threading.Barrier(12)

    def claim(_):
        barrier.wait(timeout=5)
        try:
            idem.begin("user", "key", {"symbol": "XAUUSD"})
        except idem.IdempotencyConflict:
            return "conflict"
        return "won"

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        outcomes = list(pool.map(claim, range(12)))
    assert outcomes.count("won") == 1
    assert outcomes.count("conflict") == 11


@pytest.mark.parametrize("unavailable", [False, True])
def test_concurrent_first_use_selects_exactly_one_backend(monkeypatch, unavailable):
    import concurrent.futures
    import threading
    import time

    monkeypatch.setattr(idem, "_CLIENT_RESOLVED", False)
    monkeypatch.setattr(idem, "_CLIENT", None)
    calls = []
    client = object()
    barrier = threading.Barrier(12)

    def build():
        calls.append(1)
        time.sleep(0.02)
        if unavailable:
            raise ConnectionError("first connection failed")
        return client

    monkeypatch.setattr(idem, "_build_client", build)

    def resolve(_):
        barrier.wait(timeout=5)
        return idem._redis()

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        outcomes = list(pool.map(resolve, range(12)))
    assert calls == [1]
    assert all(item is (None if unavailable else client) for item in outcomes)


def test_expiring_local_read_cannot_delete_a_concurrent_new_value(monkeypatch):
    import concurrent.futures
    import threading
    import time

    read_started = threading.Event()
    allow_read = threading.Event()

    class PausingLookup(dict):
        def get(self, key, *args):
            value = super().get(key, *args)
            read_started.set()
            if not allow_read.wait(5):
                raise TimeoutError("test did not release read")
            return value

    store = PausingLookup({"key": (time.time() - 1, "expired")})
    monkeypatch.setattr(idem, "_redis", lambda: None)
    monkeypatch.setattr(idem, "_local", store)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        read = pool.submit(idem._get, "key")
        try:
            assert read_started.wait(2)
            write = pool.submit(idem._overwrite, "key", "new")
        finally:
            allow_read.set()
        assert read.result(timeout=5) is None
        write.result(timeout=5)
    assert idem._get("key") == "new"


def test_redis_in_flight_and_unknown_do_not_expire_but_completed_records_do(monkeypatch):
    import fakeredis

    redis = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(idem, "_redis", lambda: redis)
    body = {"symbol": "XAUUSD"}
    full = idem._full_key("user", "key")
    assert idem.begin("user", "key", body) is None
    assert redis.ttl(full) == -1
    # Even an older expiring reservation loses its TTL when made unknown.
    redis.expire(full, 5)
    idem.mark_unknown("user", "key", body)
    assert redis.ttl(full) == -1
    with pytest.raises(idem.IdempotencyConflict):
        idem.begin("user", "key", body)
    idem.complete("user", "key", body, {"order_id": "1"})
    assert 0 < redis.ttl(full) <= idem._TTL_SECONDS


def test_local_in_flight_and_unknown_survive_configured_ttl(monkeypatch):
    monkeypatch.setattr(idem, "_redis", lambda: None)
    monkeypatch.setattr(idem, "_local", {})
    now = [1000.0]
    monkeypatch.setattr(idem.time, "time", lambda: now[0])
    body = {"symbol": "XAUUSD"}
    assert idem.begin("user", "key", body) is None
    now[0] += idem._TTL_SECONDS + 1
    with pytest.raises(idem.IdempotencyConflict):
        idem.begin("user", "key", body)
    idem.mark_unknown("user", "key", body)
    now[0] += idem._TTL_SECONDS + 1
    with pytest.raises(idem.IdempotencyConflict):
        idem.begin("user", "key", body)
    idem.complete("user", "key", body, {"order_id": "1"})
    now[0] += idem._TTL_SECONDS + 1
    assert idem.begin("user", "key", body) is None


@pytest.fixture(params=["local", "redis"])
def fenced_store(request, monkeypatch):
    if request.param == "redis":
        import fakeredis

        store = fakeredis.FakeRedis(decode_responses=True)
        monkeypatch.setattr(idem, "_redis", lambda: store)
    else:
        store = None
        monkeypatch.setattr(idem, "_redis", lambda: None)
        monkeypatch.setattr(idem, "_local", {})
    return store


@pytest.mark.parametrize("action", ["complete", "unknown", "release", "legacy_release", "legacy_complete"])
def test_stale_or_unowned_transition_cannot_change_replacement_claim(fenced_store, action):
    body = {"symbol": "XAUUSD"}
    assert idem.begin("user", "key", body, "first") is None
    # Simulate eviction or an operator deleting a claim while its worker runs.
    full = idem._full_key("user", "key")
    if fenced_store is None:
        with idem._LOCAL_LOCK:
            idem._local.pop(full)
    else:
        fenced_store.delete(full)
    assert idem.begin("user", "key", body, "second") is None
    transitions = {
        "complete": lambda: idem.complete("user", "key", body, {"order_id": "old"}, "first"),
        "unknown": lambda: idem.mark_unknown("user", "key", body, "first"),
        "release": lambda: idem.release("user", "key", "first"),
        "legacy_release": lambda: idem.release("user", "key"),
        "legacy_complete": lambda: idem.complete("user", "key", body, {"order_id": "old"}),
    }
    with pytest.raises(idem.IdempotencyUnavailable):
        transitions[action]()
    with pytest.raises(idem.IdempotencyConflict):
        idem.begin("user", "key", body)
    idem.complete("user", "key", body, {"order_id": "new"}, "second")
    assert idem.begin("user", "key", body) == {"order_id": "new"}


def test_owned_unknown_cannot_be_released_by_the_lifecycle_or_legacy_api(fenced_store):
    body = {"symbol": "XAUUSD"}
    idem.begin("user", "key", body, "owner")
    idem.mark_unknown("user", "key", body, "owner")
    for claim_id in ("owner", None):
        with pytest.raises(idem.IdempotencyUnavailable):
            idem.release("user", "key", claim_id)
    with pytest.raises(idem.IdempotencyConflict):
        idem.begin("user", "key", body)


def test_change_between_read_and_compare_never_removes_new_claim(fenced_store, monkeypatch):
    body = {"symbol": "XAUUSD"}
    idem.begin("user", "key", body, "first")
    full = idem._full_key("user", "key")
    read = idem._get
    replaced = False

    def read_then_replace(key):
        nonlocal replaced
        value = read(key)
        if not replaced:
            replaced = True
            if fenced_store is None:
                with idem._LOCAL_LOCK:
                    idem._local.pop(full)
            else:
                fenced_store.delete(full)
            idem.begin("user", "key", body, "second")
        return value

    monkeypatch.setattr(idem, "_get", read_then_replace)
    with pytest.raises(idem.IdempotencyUnavailable):
        idem.release("user", "key", "first")
    monkeypatch.setattr(idem, "_get", read)
    idem.complete("user", "key", body, {"order_id": "new"}, "second")
    assert idem.begin("user", "key", body) == {"order_id": "new"}
