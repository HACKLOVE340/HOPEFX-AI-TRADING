"""``celery_app._redis_lock`` — what runs unlocked, what fails closed, what propagates.

Regression pins for the lock: the old wrapper was ``try: ... except ImportError: yield``
around the whole body, so an ImportError raised by a task yielded a second time and
was masked, and a Redis connection error was never allowed to fail the task closed.
"""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest

import celery_app


class _FakeRedis:
    def __init__(self, *, acquire: bool = True, connect_error: Exception | None = None) -> None:
        self.acquire = acquire
        self.connect_error = connect_error
        self.set_calls: list[tuple] = []
        self.deleted: list[str] = []

    def set(self, key, value, nx=False, ex=None):
        if self.connect_error is not None:
            raise self.connect_error
        self.set_calls.append((key, value, nx, ex))
        return self.acquire

    def delete(self, key):
        self.deleted.append(key)


def _install_redis(monkeypatch, client: _FakeRedis) -> None:
    fake_mod = types.ModuleType("redis")

    def from_url(*args: Any, **kwargs: Any) -> _FakeRedis:
        return client

    fake_mod.__dict__["from_url"] = from_url
    monkeypatch.setitem(sys.modules, "redis", fake_mod)


def test_a_missing_redis_package_runs_the_body_once_unlocked(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "redis", None)  # import raises ImportError
    runs = []
    with celery_app._redis_lock("ml_train"):
        runs.append(1)
    assert runs == [1]


def test_the_lock_is_taken_with_nx_and_released_after_the_body(monkeypatch) -> None:
    client = _FakeRedis(acquire=True)
    _install_redis(monkeypatch, client)
    with celery_app._redis_lock("ml_train", timeout=120):
        pass
    assert client.set_calls == [("celery_lock:ml_train", "1", True, 120)]
    assert client.deleted == ["celery_lock:ml_train"]


def test_a_held_lock_refuses_the_second_instance(monkeypatch) -> None:
    client = _FakeRedis(acquire=False)
    _install_redis(monkeypatch, client)
    body_ran = []
    with pytest.raises(RuntimeError, match="already held"):
        with celery_app._redis_lock("ml_train"):
            body_ran.append(1)
    assert body_ran == []
    assert client.deleted == [], "a lock this instance never took must not be released"


def test_a_redis_connection_error_fails_closed_and_does_not_run_the_body(monkeypatch) -> None:
    client = _FakeRedis(connect_error=ConnectionError("redis down"))
    _install_redis(monkeypatch, client)
    body_ran = []
    with pytest.raises(ConnectionError, match="redis down"):
        with celery_app._redis_lock("ml_train"):
            body_ran.append(1)
    assert body_ran == [], "with Redis unreachable the task must not run unlocked"


def test_an_import_error_from_the_task_body_is_raised_once_and_unchanged(monkeypatch) -> None:
    client = _FakeRedis(acquire=True)
    _install_redis(monkeypatch, client)
    runs = []
    with pytest.raises(ImportError, match="model package missing"):
        with celery_app._redis_lock("ml_train"):
            runs.append(1)
            raise ImportError("model package missing")
    assert runs == [1], "the body must run exactly once"
    assert client.deleted == ["celery_lock:ml_train"], "the lock is released when the body fails"


def test_an_exception_from_the_body_is_not_swallowed(monkeypatch) -> None:
    client = _FakeRedis(acquire=True)
    _install_redis(monkeypatch, client)
    with pytest.raises(ValueError, match="bad input"):
        with celery_app._redis_lock("ml_train"):
            raise ValueError("bad input")


def test_the_broker_url_is_routed_through_the_password_helper(monkeypatch) -> None:
    seen: list[str] = []
    fake_mod = types.ModuleType("redis")

    def from_url(url: str, **kwargs: Any) -> _FakeRedis:
        seen.append(url)
        return _FakeRedis(acquire=True)

    fake_mod.__dict__["from_url"] = from_url
    monkeypatch.setitem(sys.modules, "redis", fake_mod)
    monkeypatch.setenv("CELERY_BROKER_URL", "redis://broker:6379/3")
    monkeypatch.setenv("REDIS_PASSWORD", "s3cret")
    with celery_app._redis_lock("x"):
        pass
    assert seen and "s3cret" in seen[0], "the lock client must carry REDIS_PASSWORD"
