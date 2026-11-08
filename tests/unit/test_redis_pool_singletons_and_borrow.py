"""cache/redis_pool.py: the process-wide pool, client singletons and borrow helpers.

Everything here runs against fake pool and client classes, so no socket is opened.
The tests pin the behaviour the rest of the cache layer depends on:

- the TLS upgrade for REDIS_URL under IS_FORCE_TLS / REDIS_FORCE_TLS,
- one pool and one client per process, even when called repeatedly,
- borrow_client / borrow_async_client ping first, and reset once on a dead
  connection before giving up,
- reset_pool tears everything down, including when disconnect itself fails.
"""

from __future__ import annotations

import asyncio

import pytest

import cache.redis_pool as rp


class _FakePool:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.disconnected = False
        self._created_connections = 3
        self._available_connections = {"a", "b"}

    def disconnect(self):
        self.disconnected = True


class _FailingDisconnectPool(_FakePool):
    def disconnect(self):
        raise OSError("socket already gone")


class _FakeRedis:
    def __init__(self, connection_pool=None, fail_pings=0):
        self.connection_pool = connection_pool
        self._fail_pings = fail_pings
        self.pings = 0

    def ping(self):
        self.pings += 1
        if self.pings <= self._fail_pings:
            raise ConnectionError("dead connection")
        return True


class _FakeAsyncRedis(_FakeRedis):
    async def ping(self):
        self.pings += 1
        if self.pings <= self._fail_pings:
            raise ConnectionError("dead connection")
        return True


@pytest.fixture(autouse=True)
def _clean_pool_state(monkeypatch):
    rp.reset_pool()
    monkeypatch.setattr(rp, "_REDIS_URL", "redis://cache.internal:6379/0")
    yield
    rp.reset_pool()


@pytest.fixture
def fakes(monkeypatch):
    """Replace the redis classes with fakes that record how they were built."""
    # A developer .env exports REDIS_PASSWORD; the expected URLs assume none.
    monkeypatch.delenv("REDIS_PASSWORD", raising=False)
    monkeypatch.setattr(rp, "SYNC_REDIS_AVAILABLE", True)
    monkeypatch.setattr(rp, "ASYNC_REDIS_AVAILABLE", True)
    monkeypatch.setattr(
        rp, "ConnectionPool", type("CP", (), {"from_url": staticmethod(lambda url, **kw: _FakePool(url=url, **kw))})
    )
    monkeypatch.setattr(rp, "Redis", _FakeRedis)

    async_module = type(
        "AioModule",
        (),
        {"from_url": staticmethod(lambda url, **kw: _FakeAsyncRedis(connection_pool=kw))},
    )
    monkeypatch.setattr(rp, "aioredis", async_module)
    return monkeypatch


# ── TLS upgrade of the URL ────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("env", "url_in", "expected"),
    [
        ({}, "redis://h:6379/0", "redis://h:6379/0"),
        ({"REDIS_FORCE_TLS": "true"}, "redis://h:6379/0", "rediss://h:6379/0"),
        ({"IS_FORCE_TLS": "TRUE"}, "redis://h:6379/0", "rediss://h:6379/0"),
        ({"REDIS_FORCE_TLS": "false"}, "redis://h:6379/0", "redis://h:6379/0"),
        ({"REDIS_FORCE_TLS": "true"}, "rediss://h:6380/1", "rediss://h:6380/1"),
    ],
)
def test_the_url_is_upgraded_to_tls_only_when_forced(monkeypatch, env, url_in, expected):
    monkeypatch.delenv("IS_FORCE_TLS", raising=False)
    monkeypatch.delenv("REDIS_FORCE_TLS", raising=False)
    monkeypatch.setenv("REDIS_URL", url_in)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert rp._resolve_redis_url() == expected


def test_nothing_configured_is_empty_not_loopback(monkeypatch):
    """F-33: the resolver delegates to the canonical module, whose answer for
    "nothing is configured" is "" — never an invented localhost server. The
    old loopback default here was the second copy of the URL rule that had
    already drifted once; this pins the delegation, not the default."""
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("IS_FORCE_TLS", raising=False)
    monkeypatch.delenv("REDIS_FORCE_TLS", raising=False)
    assert rp._resolve_redis_url() == ""


# ── Sync pool and client ──────────────────────────────────────────────────


def test_the_sync_pool_is_built_once_with_the_configured_limits(fakes):
    first = rp.get_redis_pool()
    assert rp.get_redis_pool() is first
    assert first.kwargs["max_connections"] == rp._MAX_CONNECTIONS
    assert first.kwargs["decode_responses"] is False
    assert first.kwargs["url"] == "redis://cache.internal:6379/0"


def test_the_sync_client_is_a_singleton_backed_by_the_pool(fakes):
    client = rp.get_sync_client()
    assert rp.get_sync_client() is client
    assert client.connection_pool is rp.get_redis_pool()


def test_the_pool_refuses_to_build_without_the_redis_package(fakes):
    fakes.setattr(rp, "SYNC_REDIS_AVAILABLE", False)
    with pytest.raises(RuntimeError, match="pip install"):
        rp.get_redis_pool()
    with pytest.raises(RuntimeError, match="pip install"):
        rp.get_sync_client()


def test_pool_stats_before_and_after_the_pool_exists(fakes):
    before = rp.pool_stats()
    assert before["pool_created"] is False
    assert before["available"] == 0 and before["in_use"] == 0

    rp.get_redis_pool()
    after = rp.pool_stats()
    assert after["pool_created"] is True
    assert after["available"] == 2
    assert after["in_use"] == 1  # 3 created, 2 idle
    assert after["url"] == "redis://cache.internal:6379/0"


# ── Async client ──────────────────────────────────────────────────────────


def test_the_async_client_is_a_singleton(fakes):
    async def scenario():
        first = await rp.get_async_client()
        second = await rp.get_async_client()
        return first, second

    first, second = asyncio.run(scenario())
    assert first is second


def test_the_async_client_refuses_to_build_without_asyncio_support(fakes):
    fakes.setattr(rp, "ASYNC_REDIS_AVAILABLE", False)
    with pytest.raises(RuntimeError, match="redis\\[asyncio\\]"):
        asyncio.run(rp.get_async_client())


# ── reset_pool ────────────────────────────────────────────────────────────


def test_reset_pool_disconnects_and_forgets_every_singleton(fakes):
    pool = rp.get_redis_pool()
    rp.get_sync_client()
    rp.reset_pool()
    assert pool.disconnected is True
    assert rp._sync_pool is None and rp._sync_client is None and rp._async_client is None
    assert rp.pool_stats()["pool_created"] is False


def test_reset_pool_survives_a_disconnect_that_raises(fakes):
    fakes.setattr(
        rp, "ConnectionPool", type("CP", (), {"from_url": staticmethod(lambda url, **kw: _FailingDisconnectPool(**kw))})
    )
    rp.get_redis_pool()
    rp.reset_pool()  # must not raise
    assert rp._sync_pool is None


# ── borrow helpers ────────────────────────────────────────────────────────


def test_borrow_client_yields_a_client_after_a_good_ping(fakes):
    with rp.borrow_client() as client:
        assert client.pings == 1


def test_borrow_client_resets_and_retries_once_on_a_dead_connection(fakes):
    dead = rp.get_sync_client()
    dead._fail_pings = 1
    with rp.borrow_client() as client:
        assert client is not dead
        assert client.pings == 1


def test_borrow_client_gives_up_when_the_retry_also_fails(fakes):
    original = rp.get_sync_client()
    original._fail_pings = 99
    fakes.setattr(rp, "Redis", lambda connection_pool=None: _FakeRedis(connection_pool, fail_pings=99))
    with pytest.raises(ConnectionError):
        with rp.borrow_client():
            pass


def test_borrow_async_client_returns_a_healthy_client(fakes):
    async def scenario():
        return await rp.borrow_async_client()

    client = asyncio.run(scenario())
    assert client.pings == 1


def test_borrow_async_client_resets_and_retries_once(fakes):
    async def scenario():
        first = await rp.get_async_client()
        first._fail_pings = 1
        second = await rp.borrow_async_client()
        return first, second

    first, second = asyncio.run(scenario())
    assert second is not first
    assert second.pings == 1
