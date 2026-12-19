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
    overwrite = Mock()
    monkeypatch.setattr(idem, "_set_if_absent", lambda *_: False)
    monkeypatch.setattr(idem, "_get", lambda *_: None)
    monkeypatch.setattr(idem, "_overwrite", overwrite)
    with pytest.raises(idem.IdempotencyConflict):
        idem.begin("user", "key", {})
    overwrite.assert_not_called()


@pytest.mark.parametrize("value", ["not json", "null", "[]", json.dumps(1)])
def test_corrupt_entry_never_becomes_a_new_claim(monkeypatch, value):
    overwrite = Mock()
    monkeypatch.setattr(idem, "_set_if_absent", lambda *_: False)
    monkeypatch.setattr(idem, "_get", lambda *_: value)
    monkeypatch.setattr(idem, "_overwrite", overwrite)
    with pytest.raises(idem.IdempotencyConflict):
        idem.begin("user", "key", {})
    overwrite.assert_not_called()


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
