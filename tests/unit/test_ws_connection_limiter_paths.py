"""Paths of ``rate_limiting/websocket_limiter.py`` the earlier tests did not reach.

The limiter caps concurrent WebSocket connections per IP and the rate of new
connections. It counts in Redis when Redis is up and in-process otherwise. A
connection it refuses is closed with code 1008 before ``accept()``, and every
accepted connection must be released exactly once, against the backend it was
counted on. These tests pin those rules, with a fake Redis and fake sockets.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

import rate_limiting.websocket_limiter as wl


class _FakeSocket:
    def __init__(self, *, close_fails: bool = False) -> None:
        self.closed_with: tuple | None = None
        self.close_fails = close_fails

    async def close(self, code: int, reason: str = "") -> None:
        if self.close_fails:
            raise RuntimeError("client already gone")
        self.closed_with = (code, reason)


class _Pipe:
    def __init__(self, store: _FakeRedis) -> None:
        self._s = store
        self._ops: list = []

    def get(self, key):
        self._ops.append(lambda: self._s.values.get(key))

    def zcount(self, key, lo, hi):
        self._ops.append(lambda: len(self._s.zsets.get(key, {})))

    def incr(self, key):
        def _op():
            self._s.values[key] = int(self._s.values.get(key, 0)) + 1
            return self._s.values[key]

        self._ops.append(_op)

    def expire(self, key, seconds):
        self._ops.append(lambda: True)

    def zadd(self, key, mapping):
        def _op():
            self._s.zsets.setdefault(key, {}).update({str(m): s for m, s in mapping.items()})
            return 1

        self._ops.append(_op)

    def zremrangebyscore(self, key, lo, hi):
        self._ops.append(lambda: 0)

    async def execute(self):
        if self._s.fail:
            raise ConnectionError("redis went away")
        return [op() for op in self._ops]


class _FakeRedis:
    def __init__(self, *, fail: bool = False) -> None:
        self.values: dict[str, int] = {}
        self.zsets: dict[str, dict[str, float]] = {}
        self.fail = fail

    def pipeline(self):
        return _Pipe(self)

    async def decr(self, key):
        self.values[key] = int(self.values.get(key, 0)) - 1
        return self.values[key]

    async def set(self, key, value):
        self.values[key] = value


def _limiter(monkeypatch: pytest.MonkeyPatch) -> wl.WebSocketConnectionLimiter:
    monkeypatch.setattr(wl, "_MAX_CONNS_PER_IP", 2)
    monkeypatch.setattr(wl, "_MAX_CONNS_PER_MINUTE", 3)
    limiter = wl.WebSocketConnectionLimiter()
    # Keep the tests off any real Redis: the Redis path is set per test.
    monkeypatch.setattr(limiter, "_try_connect_redis", lambda: None)
    return limiter


# ── in-process limiter ──────────────────────────────────────────────────────


def test_loopback_is_never_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = _limiter(monkeypatch)
    sock = _FakeSocket()

    async def run():
        return [await limiter.check_and_register(sock, "127.0.0.1") for _ in range(10)]

    assert all(allowed for allowed, _ in asyncio.run(run()))
    assert sock.closed_with is None


def test_local_limiter_caps_concurrent_connections_per_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = _limiter(monkeypatch)
    sock = _FakeSocket()

    async def run():
        results = [await limiter.check_and_register(sock, "203.0.113.5") for _ in range(3)]
        await limiter.release("203.0.113.5")
        results.append(await limiter.check_and_register(sock, "203.0.113.5"))
        return results

    results = asyncio.run(run())
    assert [allowed for allowed, _ in results] == [True, True, False, True]
    assert "concurrent" in results[2][1]
    assert sock.closed_with == (1008, results[2][1])


def test_local_limiter_caps_the_connection_rate(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = _limiter(monkeypatch)
    sock = _FakeSocket()

    async def run():
        out = []
        for _ in range(3):
            out.append(await limiter.check_and_register(sock, "198.51.100.1"))
            await limiter.release("198.51.100.1")  # keep concurrency at zero
        out.append(await limiter.check_and_register(sock, "198.51.100.1"))
        return out

    results = asyncio.run(run())
    assert [allowed for allowed, _ in results] == [True, True, True, False]
    assert "rate limit" in results[3][1]


def test_a_refused_connection_survives_a_socket_that_already_left(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = _limiter(monkeypatch)
    sock = _FakeSocket(close_fails=True)

    async def run():
        for _ in range(2):
            await limiter.check_and_register(sock, "203.0.113.9")
        return await limiter.check_and_register(sock, "203.0.113.9")

    allowed, _ = asyncio.run(run())
    assert allowed is False  # the refusal stands even though close() raised


def test_release_on_an_unknown_ip_decrements_the_local_counter_safely(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = _limiter(monkeypatch)
    asyncio.run(limiter.release("192.0.2.77"))
    assert limiter._open_conns["192.0.2.77"] == 0


# ── Redis-backed limiter ────────────────────────────────────────────────────


def _with_redis(monkeypatch: pytest.MonkeyPatch, limiter, client) -> None:
    limiter._redis = client


def test_redis_path_counts_and_releases_on_the_redis_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = _limiter(monkeypatch)
    client = _FakeRedis()
    _with_redis(monkeypatch, limiter, client)
    sock = _FakeSocket()

    async def run():
        first = await limiter.check_and_register(sock, "203.0.113.20")
        assert limiter._conn_backend["203.0.113.20"] == ["redis"]
        await limiter.release("203.0.113.20")
        return first

    allowed, _ = asyncio.run(run())
    assert allowed is True
    assert client.values[f"{wl._KEY_CONNS}203.0.113.20"] == 0  # decremented back


def test_redis_path_refuses_over_the_concurrent_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = _limiter(monkeypatch)
    client = _FakeRedis()
    client.values[f"{wl._KEY_CONNS}203.0.113.21"] = 2
    _with_redis(monkeypatch, limiter, client)
    sock = _FakeSocket()

    allowed, reason = asyncio.run(limiter.check_and_register(sock, "203.0.113.21"))
    assert allowed is False and "concurrent" in reason
    assert sock.closed_with == (1008, reason)


def test_redis_path_refuses_over_the_rate_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = _limiter(monkeypatch)
    client = _FakeRedis()
    client.zsets[f"{wl._KEY_RATE}203.0.113.22"] = {"a": 1.0, "b": 2.0, "c": 3.0}
    _with_redis(monkeypatch, limiter, client)
    allowed, reason = asyncio.run(limiter.check_and_register(_FakeSocket(), "203.0.113.22"))
    assert allowed is False and "rate limit" in reason


def test_redis_error_falls_back_to_the_local_counter(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = _limiter(monkeypatch)
    _with_redis(monkeypatch, limiter, _FakeRedis(fail=True))
    allowed, _ = asyncio.run(limiter.check_and_register(_FakeSocket(), "203.0.113.23"))
    assert allowed is True
    assert limiter._conn_backend["203.0.113.23"] == ["local"]


def test_release_after_redis_disappears_skips_the_local_decrement(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = _limiter(monkeypatch)
    client = _FakeRedis()
    _with_redis(monkeypatch, limiter, client)
    asyncio.run(limiter.check_and_register(_FakeSocket(), "203.0.113.24"))
    limiter._redis = None  # Redis gone before the connection closes
    asyncio.run(limiter.release("203.0.113.24"))
    assert limiter._open_conns["203.0.113.24"] == 0  # never incremented locally


def test_redis_release_errors_are_contained(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = _limiter(monkeypatch)

    class _Broken(_FakeRedis):
        async def decr(self, key):
            raise ConnectionError("gone")

    _with_redis(monkeypatch, limiter, _Broken())
    limiter._conn_backend["203.0.113.25"] = ["redis"]
    asyncio.run(limiter.release("203.0.113.25"))  # must not raise


def test_redis_release_resets_a_counter_that_went_negative(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = _limiter(monkeypatch)
    client = _FakeRedis()
    _with_redis(monkeypatch, limiter, client)
    asyncio.run(limiter._redis_release("203.0.113.26"))  # decr to -1, reset to 0
    assert client.values[f"{wl._KEY_CONNS}203.0.113.26"] == 0


# ── connecting to Redis ─────────────────────────────────────────────────────


def test_try_connect_is_skipped_once_the_package_is_known_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = wl.WebSocketConnectionLimiter()
    limiter._redis_connect_failed = True
    limiter._try_connect_redis()
    assert limiter._redis is None


def test_try_connect_builds_the_url_from_host_port_and_password(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis.asyncio as aioredis

    seen: dict = {}

    def _from_url(url, **kwargs):
        seen["url"] = url
        return object()

    monkeypatch.setattr(aioredis, "from_url", _from_url)
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("REDIS_HOST", "cache.internal")
    monkeypatch.setenv("REDIS_PORT", "6390")
    monkeypatch.setenv("REDIS_PASSWORD", "pw-xyz")  # pragma: allowlist secret
    limiter = wl.WebSocketConnectionLimiter()
    limiter._try_connect_redis()
    assert seen["url"] == "redis://:pw-xyz@cache.internal:6390/0"  # pragma: allowlist secret
    assert limiter._redis is not None


def test_try_connect_prefers_an_explicit_redis_url(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis.asyncio as aioredis

    seen: dict = {}
    monkeypatch.setattr(aioredis, "from_url", lambda url, **kw: seen.setdefault("url", url) and object())
    monkeypatch.delenv("REDIS_PASSWORD", raising=False)  # a .env password would be injected
    monkeypatch.setenv("REDIS_URL", "redis://explicit:6379/3")
    wl.WebSocketConnectionLimiter()._try_connect_redis()
    assert seen["url"] == "redis://explicit:6379/3"


def test_try_connect_logs_and_retries_when_the_client_cannot_be_built(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis.asyncio as aioredis

    def _boom(url, **kwargs):
        raise ValueError("bad url")

    monkeypatch.setattr(aioredis, "from_url", _boom)
    limiter = wl.WebSocketConnectionLimiter()
    limiter._try_connect_redis()
    assert limiter._redis is None
    assert limiter._redis_connect_failed is False  # a later call may retry


# ── stats, client IP, singleton ─────────────────────────────────────────────


def test_stats_reports_the_backend_in_use(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = _limiter(monkeypatch)
    assert limiter.stats()["backend"] == "in_process"
    limiter._redis = _FakeRedis()
    assert limiter.stats()["backend"] == "redis"


@pytest.mark.parametrize(
    "host,trusted,forwarded,expected",
    [
        ("10.1.1.1", "127.0.0.1,::1", "203.0.113.50", "10.1.1.1"),  # untrusted peer: header ignored
        ("127.0.0.1", "127.0.0.1,::1", "203.0.113.50, 10.0.0.2", "203.0.113.50"),  # trusted proxy
        ("127.0.0.1", "127.0.0.1", "", "127.0.0.1"),  # trusted, no header
        (None, "127.0.0.1", "", "unknown"),  # no client at all
    ],
)
def test_client_ip_honours_forwarded_for_only_from_trusted_proxies(
    monkeypatch: pytest.MonkeyPatch, host, trusted, forwarded, expected
) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", trusted)
    client = SimpleNamespace(host=host) if host is not None else None
    ws = SimpleNamespace(client=client, headers={"x-forwarded-for": forwarded} if forwarded else {})
    assert wl.get_client_ip(ws) == expected


def test_get_ws_limiter_returns_one_shared_instance() -> None:
    assert wl.get_ws_limiter() is wl.get_ws_limiter()
