# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_core_config_store.py
=====================================
Coverage tests for core/config_store.py.

Redis and DB are patched at the boundary — ConfigStore logic is exercised
with real code paths.
"""

from __future__ import annotations

from unittest.mock import MagicMock


from core.config_store import ConfigStore, config_store


# ── helpers ───────────────────────────────────────────────────────────────────


def _store_no_redis_no_db() -> ConfigStore:
    """ConfigStore where both Redis and DB are unavailable."""
    cs = ConfigStore()
    cs.__dict__["_redis"] = lambda: None
    cs.__dict__["_db_session"] = lambda: None
    return cs


def _store_with_redis(data: dict | None = None) -> tuple[ConfigStore, MagicMock]:
    """ConfigStore backed by a mock Redis client."""
    import json

    store: dict = {}
    if data:
        store.update({f"hopefx:config:{k}": json.dumps(v) for k, v in data.items()})

    r = MagicMock()
    r.get.side_effect = lambda key: store.get(key)
    r.set.side_effect = lambda key, val: store.__setitem__(key, val)
    r.delete.side_effect = lambda key: store.pop(key, None)
    r.publish.return_value = 1

    cs = ConfigStore()
    cs.__dict__["_redis"] = lambda: r
    cs.__dict__["_db_session"] = lambda: None
    return cs, r


# ── get — no backends ─────────────────────────────────────────────────────────


def test_get_returns_default_when_no_backends():
    cs = _store_no_redis_no_db()
    assert cs.get("missing_key", default="fallback") == "fallback"


def test_get_returns_none_default_when_not_set():
    cs = _store_no_redis_no_db()
    assert cs.get("missing_key") is None


# ── get — Redis hit ───────────────────────────────────────────────────────────


def test_get_from_redis():
    cs, _ = _store_with_redis({"my_key": {"a": 1}})
    result = cs.get("my_key")
    assert result == {"a": 1}


def test_get_returns_default_on_redis_miss():
    cs, _ = _store_with_redis()
    assert cs.get("no_such_key", default=99) == 99


# ── get — Redis error degrades to DB ─────────────────────────────────────────


def test_get_degrades_when_redis_raises():
    cs = ConfigStore()
    r = MagicMock()
    r.get.side_effect = ConnectionError("redis down")
    cs._redis = lambda: r
    cs._db_session = lambda: None
    # Should not raise — returns default
    assert cs.get("key", default="safe") == "safe"


# ── set — no backends ────────────────────────────────────────────────────────


def test_set_returns_false_when_no_db():
    cs = _store_no_redis_no_db()
    result = cs.set("key", {"x": 1})
    assert result is False


# ── set — Redis only (DB unavailable) ────────────────────────────────────────


def test_set_does_not_publish_uncommitted_value_when_db_fails():
    cs, r = _store_with_redis()
    cs._db_session = lambda: None  # DB unavailable
    assert cs.set("cfg", {"v": 42}) is False
    r.set.assert_not_called()
    r.publish.assert_not_called()


# ── set — Redis error is non-fatal ───────────────────────────────────────────


def test_set_redis_error_non_fatal(caplog):
    cs = ConfigStore()
    r = MagicMock()
    r.set.side_effect = ConnectionError("redis down")
    cs._redis = lambda: r
    cs._db_set = MagicMock(return_value=True)

    assert cs.set("key", "value") is True
    cs._db_set.assert_called_once_with("key", "value", changed_by="system")
    assert "ConfigStore.set Redis write failed (DB write succeeded): redis down" in caplog.text


# ── delete — no backends ─────────────────────────────────────────────────────


def test_delete_returns_false_when_no_db():
    cs = _store_no_redis_no_db()
    assert cs.delete("key") is False


# ── delete — Redis ────────────────────────────────────────────────────────────


def test_delete_removes_from_redis():
    cs, r = _store_with_redis({"del_key": "val"})
    cs._db_delete = MagicMock(return_value=True)
    assert cs.delete("del_key") is True
    r.delete.assert_called_once_with("hopefx:config:del_key")


def test_delete_redis_error_non_fatal(caplog):
    caplog.set_level("DEBUG")
    cs = ConfigStore()
    r = MagicMock()
    r.delete.side_effect = ConnectionError("redis down")
    cs._redis = lambda: r
    cs._db_delete = MagicMock(return_value=True)

    assert cs.delete("key") is True
    r.delete.assert_called_once_with("hopefx:config:key")
    cs._db_delete.assert_called_once_with("key")
    assert "ConfigStore.delete Redis failed: redis down" in caplog.text


# ── Redis key prefix ──────────────────────────────────────────────────────────


def test_redis_key_prefix():
    cs = ConfigStore()
    assert cs._redis_key("foo") == "hopefx:config:foo"


# ── DB helpers — no session ───────────────────────────────────────────────────


def test_db_get_returns_none_when_no_session():
    cs = ConfigStore()
    cs._db_session = lambda: None
    assert cs._db_get("key") is None


def test_db_set_returns_false_when_no_session():
    cs = ConfigStore()
    cs._db_session = lambda: None
    assert cs._db_set("key", "val") is False


def test_db_delete_returns_false_when_no_session():
    cs = ConfigStore()
    cs._db_session = lambda: None
    assert cs._db_delete("key") is False


# ── Redis warm-up from DB ─────────────────────────────────────────────────────


def test_get_warms_redis_from_db():
    """When Redis misses but DB has the value, Redis is warmed."""

    cs = ConfigStore()
    r = MagicMock()
    r.get.return_value = None  # Redis miss
    r.set = MagicMock()
    cs.__dict__["_redis"] = lambda: r

    # Patch _db_get to return a value
    cs._db_get = lambda key: {"warmed": True}

    result = cs.get("some_key")
    assert result == {"warmed": True}
    r.set.assert_called_once()


def test_db_writes_update_existing_record_and_close_session():
    cs = ConfigStore()
    session = MagicMock()
    record = MagicMock(value_json='{"old":true}')
    session.query.return_value.filter.return_value.first.return_value = record
    cs._db_session = lambda: session
    assert cs._db_set("risk", {"new": 1}, changed_by="operator") is True
    assert record.value_json == '{"new": 1}'
    assert record.changed_by == "operator"
    session.add.assert_not_called()
    session.commit.assert_called_once_with()
    session.close.assert_called_once_with()


def test_db_write_rolls_back_on_commit_failure_and_never_publishes():
    cs, redis = _store_with_redis()
    session = MagicMock()
    session.query.return_value.filter.return_value.first.return_value = None
    session.commit.side_effect = RuntimeError("database rejected write")
    cs._db_session = lambda: session
    assert cs.set("risk", {"limit": 2}) is False
    session.add.assert_called_once()
    session.rollback.assert_called_once_with()
    session.close.assert_called_once_with()
    redis.set.assert_not_called()
    redis.publish.assert_not_called()


def test_db_get_returns_record_value_and_closes_session():
    cs = ConfigStore()
    session = MagicMock()
    session.query.return_value.filter.return_value.first.return_value.value_json = '{"limit": 3}'
    cs._db_session = lambda: session
    cs._redis = lambda: None
    assert cs.get("risk") == {"limit": 3}
    session.close.assert_called_once_with()


def test_db_delete_commits_or_rolls_back_and_closes():
    cs = ConfigStore()
    session = MagicMock()
    cs._db_session = lambda: session
    assert cs._db_delete("risk") is True
    session.query.return_value.filter.return_value.delete.assert_called_once_with()
    session.commit.assert_called_once_with()
    session.close.assert_called_once_with()
    session.reset_mock()
    session.commit.side_effect = RuntimeError("database down")
    assert cs._db_delete("risk") is False
    session.rollback.assert_called_once_with()
    session.close.assert_called_once_with()


# ── Module-level singleton ────────────────────────────────────────────────────


def test_module_singleton_is_config_store():
    assert isinstance(config_store, ConfigStore)


def test_module_singleton_get_no_crash():
    # No Redis/DB in test env — should return default without raising
    result = config_store.get("nonexistent_test_key_xyz", default="ok")
    assert result == "ok"
