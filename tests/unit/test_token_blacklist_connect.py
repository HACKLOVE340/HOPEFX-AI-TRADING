"""The real connect path of ``_TokenBlacklist`` (``auth/service.py``).

The revocation tests replace ``_try_connect`` with a no-op so they can control
the link. This file tests the method itself, with an injected fake ``redis``
module, so no server is needed:

* a healthy ping installs the client and reads the environment;
* a failed ping leaves the store unset, so revocation fails closed (see
  ``test_token_revocation_survives_redis.py``);
* a failed attempt is not repeated inside the back-off window;
* the window does reopen once it has passed.
"""

from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace

import pytest

from auth import service

pytestmark = pytest.mark.unit


class _FakeRedisClient:
    created: list[dict] = []
    ping_ok = True

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        _FakeRedisClient.created.append(kwargs)

    def ping(self):
        if not _FakeRedisClient.ping_ok:
            raise ConnectionError("Error 111 connecting: Connection refused")
        return True


@pytest.fixture
def fake_redis(monkeypatch):
    _FakeRedisClient.created = []
    _FakeRedisClient.ping_ok = True
    module = ModuleType("redis")
    module.Redis = _FakeRedisClient
    monkeypatch.setitem(sys.modules, "redis", module)
    # REDIS_URL too: CI exports one (the job's redis service), and `_connection_target` then
    # takes the `from_url` branch, which this fake does not implement — every test here then
    # failed with "Redis unavailable" although the code under test was fine (hosted run
    # 47319785208). The host/port branch is the one these tests are about.
    for key in ("REDIS_URL", "REDIS_HOST", "REDIS_PORT", "REDIS_PASSWORD"):
        monkeypatch.delenv(key, raising=False)
    return _FakeRedisClient


@pytest.fixture
def clock(monkeypatch):
    """A controllable monotonic clock for the back-off window."""
    state = {"now": 1000.0}
    monkeypatch.setattr(service, "time", SimpleNamespace(monotonic=lambda: state["now"]))
    return state


def test_a_healthy_ping_installs_the_client_with_the_configured_endpoint(fake_redis, clock, monkeypatch) -> None:
    monkeypatch.setenv("REDIS_HOST", "cache.internal")
    monkeypatch.setenv("REDIS_PORT", "6390")
    monkeypatch.setenv("REDIS_PASSWORD", "s3cret")  # pragma: allowlist secret
    bl = service._TokenBlacklist()

    bl._try_connect()

    assert bl._redis is not None
    kwargs = fake_redis.created[0]
    assert kwargs["host"] == "cache.internal"
    assert kwargs["port"] == 6390
    assert kwargs["password"] == "s3cret"  # pragma: allowlist secret
    # Bounded waits: a hung store must not hang a login.
    assert kwargs["socket_connect_timeout"] <= 1.0
    assert kwargs["socket_timeout"] <= 2.0


def test_the_defaults_are_localhost_6379_without_a_password(fake_redis, clock) -> None:
    service._TokenBlacklist()._try_connect()
    kwargs = fake_redis.created[0]
    assert (kwargs["host"], kwargs["port"], kwargs["password"]) == ("localhost", 6379, None)


def test_a_failed_ping_leaves_the_store_unset_so_revocation_fails_closed(fake_redis, clock) -> None:
    fake_redis.ping_ok = False
    bl = service._TokenBlacklist()

    bl._try_connect()

    assert bl._redis is None
    with pytest.raises(service.TokenRevocationUnavailable):
        bl.is_revoked("some-jti")


def test_a_failed_attempt_is_not_repeated_inside_the_back_off_window(fake_redis, clock) -> None:
    fake_redis.ping_ok = False
    bl = service._TokenBlacklist()
    bl._try_connect()
    attempts_after_first = len(fake_redis.created)

    clock["now"] += bl._RETRY_INTERVAL_S - 1
    bl._try_connect()

    assert len(fake_redis.created) == attempts_after_first


def test_the_back_off_reopens_and_a_restarted_store_is_picked_up(fake_redis, clock) -> None:
    fake_redis.ping_ok = False
    bl = service._TokenBlacklist()
    bl._try_connect()
    assert bl._redis is None

    fake_redis.ping_ok = True
    clock["now"] += bl._RETRY_INTERVAL_S + 1
    bl._try_connect()

    assert bl._redis is not None


def test_an_installed_client_is_not_replaced_by_a_new_attempt(fake_redis, clock) -> None:
    bl = service._TokenBlacklist()
    bl._try_connect()
    client = bl._redis
    clock["now"] += bl._RETRY_INTERVAL_S + 1

    bl._try_connect()

    assert bl._redis is client
    assert len(fake_redis.created) == 1


def test_a_missing_redis_library_fails_closed_without_raising(monkeypatch, clock) -> None:
    monkeypatch.setitem(sys.modules, "redis", None)  # import raises ImportError
    bl = service._TokenBlacklist()

    bl._try_connect()

    assert bl._redis is None
