"""Paths of ``rate_limiting/advanced.py`` the earlier tests never reached.

The module decides whether a request may proceed, and it has three regimes:
the Redis sliding window, the in-process fallback when Redis is unreachable,
and the cooldown that keeps the process on the fallback until Redis is worth
probing again. These tests pin each regime with a fake async Redis client,
so no server is needed.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

import rate_limiting.advanced as adv


class _FakePipeline:
    def __init__(self, store: _FakeRedis) -> None:
        self._store = store
        self._ops: list = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def zremrangebyscore(self, key, lo, hi):
        self._ops.append(("zremrangebyscore", key, lo, hi))

    def zcard(self, key):
        self._ops.append(("zcard", key))

    def zadd(self, key, mapping):
        self._ops.append(("zadd", key, mapping))

    def expire(self, key, seconds):
        self._ops.append(("expire", key, seconds))

    async def execute(self):
        if self._store.fail:
            raise ConnectionError("redis went away")
        results = []
        for op in self._ops:
            if op[0] == "zremrangebyscore":
                _, key, _lo, hi = op
                members = self._store.zsets.setdefault(key, {})
                for m in [m for m, s in members.items() if s <= float(hi)]:
                    del members[m]
                results.append(0)
            elif op[0] == "zcard":
                results.append(len(self._store.zsets.get(op[1], {})))
            elif op[0] == "zadd":
                _, key, mapping = op
                self._store.zsets.setdefault(key, {}).update({str(m): s for m, s in mapping.items()})
                results.append(1)
            else:
                results.append(True)
        return results


class _FakeRedis:
    def __init__(self, *, fail: bool = False, ping_fails: bool = False) -> None:
        self.zsets: dict[str, dict[str, float]] = {}
        self.fail = fail
        self.ping_fails = ping_fails
        self.closed = False

    async def ping(self):
        if self.ping_fails:
            raise ConnectionError("no redis")
        return True

    def pipeline(self, transaction=True):
        return _FakePipeline(self)

    async def zrem(self, key, member):
        self.zsets.get(key, {}).pop(member, None)
        return 1

    async def aclose(self):
        self.closed = True


@pytest.fixture(autouse=True)
def _fresh_module_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(adv, "_redis_client", None)
    monkeypatch.setattr(adv, "_redis_available", False)
    monkeypatch.setattr(adv, "_redis_loop", None)
    monkeypatch.setattr(adv, "_redis_retry_after", 0.0)
    monkeypatch.setattr(adv, "_fallback_limiter", adv._InMemoryRateLimiter())
    monkeypatch.setattr(adv, "_REDIS_RETRY_COOLDOWN", 30.0)
    yield


def _use_fake_redis(monkeypatch: pytest.MonkeyPatch, client: _FakeRedis) -> None:
    import redis.asyncio as aioredis

    monkeypatch.setattr(aioredis, "from_url", lambda *a, **k: client)


# ── rate string parsing ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "rate,expected",
    [("60 per minute", (60, 60)), ("5 per second", (5, 1)), ("2 per hour", (2, 3600)), ("1 per day", (1, 86400))],
)
def test_parse_rate_reads_count_and_window(rate: str, expected: tuple) -> None:
    assert adv._parse_rate(rate) == expected


def test_parse_rate_uses_only_the_first_clause() -> None:
    assert adv._parse_rate("10 per minute; 100 per day") == (10, 60)


@pytest.mark.parametrize("bad", ["ten per minute", "10 minute", "10 per fortnight", "10 a minute"])
def test_parse_rate_rejects_malformed_or_unknown_periods(bad: str) -> None:
    with pytest.raises(ValueError):
        adv._parse_rate(bad)


# ── in-process fallback ──────────────────────────────────────────────────────


def test_in_memory_limiter_refuses_past_the_limit_and_recovers_after_the_window() -> None:
    limiter = adv._InMemoryRateLimiter()

    async def run() -> list[bool]:
        out = [await limiter.is_allowed("k", 2, 60) for _ in range(3)]
        # Age the window: pretend the recorded hits happened long ago.
        limiter._windows["k"] = adv.deque(t - 1000 for t in limiter._windows["k"])
        out.append(await limiter.is_allowed("k", 2, 60))
        return out

    assert asyncio.run(run()) == [True, True, False, True]


# ── Redis client lifecycle ───────────────────────────────────────────────────


def test_get_redis_connects_and_caches_the_client(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _FakeRedis()
    _use_fake_redis(monkeypatch, client)

    async def run():
        first = await adv._get_redis()
        second = await adv._get_redis()
        return first, second

    first, second = asyncio.run(run())
    assert first is client and second is client
    assert adv._redis_available is True


def test_get_redis_falls_back_and_waits_out_the_cooldown(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis.asyncio as aioredis

    calls = {"n": 0}

    def _failing(*a, **k):
        calls["n"] += 1
        return _FakeRedis(ping_fails=True)

    monkeypatch.setattr(aioredis, "from_url", _failing)

    async def run():
        first = await adv._get_redis()
        second = await adv._get_redis()  # inside the cooldown: no new connect attempt
        return first, second

    first, second = asyncio.run(run())
    assert first is None and second is None
    assert calls["n"] == 1


def test_get_redis_probes_again_once_the_cooldown_has_passed(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis.asyncio as aioredis

    healthy = _FakeRedis()
    monkeypatch.setattr(aioredis, "from_url", lambda *a, **k: _FakeRedis(ping_fails=True))

    async def first_failure():
        return await adv._get_redis()

    assert asyncio.run(first_failure()) is None

    # The cooldown is over, and Redis is back.
    monkeypatch.setattr(aioredis, "from_url", lambda *a, **k: healthy)
    monkeypatch.setattr(adv, "_redis_retry_after", 0.0)

    async def second_try():
        return await adv._get_redis()

    # The loop changed between the two runs, so the client is rebuilt; the
    # rebuild also resets the cooldown, which is the behaviour under test.
    assert asyncio.run(second_try()) is healthy


def test_get_redis_rebuilds_the_client_when_the_event_loop_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis.asyncio as aioredis

    first_client = _FakeRedis()
    second_client = _FakeRedis()
    clients = iter([first_client, second_client])
    monkeypatch.setattr(aioredis, "from_url", lambda *a, **k: next(clients))

    async def connect():
        return await adv._get_redis()

    assert asyncio.run(connect()) is first_client
    # A new asyncio.run is a new loop: the old pool must not be reused.
    assert asyncio.run(connect()) is second_client
    assert first_client.closed is True


def test_get_redis_survives_a_close_error_during_a_loop_rebuild(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis.asyncio as aioredis

    class _NoClose(_FakeRedis):
        async def aclose(self):
            raise RuntimeError("loop already closed")

    clients = iter([_NoClose(), _FakeRedis()])
    monkeypatch.setattr(aioredis, "from_url", lambda *a, **k: next(clients))
    asyncio.run(adv._get_redis())
    assert asyncio.run(adv._get_redis()) is not None


# ── the sliding window itself ────────────────────────────────────────────────


def test_redis_window_admits_up_to_the_limit_then_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_fake_redis(monkeypatch, _FakeRedis())

    async def run():
        return [await adv._redis_is_allowed("route:1.2.3.4", 2, 60) for _ in range(3)]

    assert asyncio.run(run()) == [True, True, False]


def test_redis_window_falls_back_when_a_command_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_fake_redis(monkeypatch, _FakeRedis(fail=True))

    async def run():
        return await adv._redis_is_allowed("k", 1, 60)

    # Fallback limiter still admits the first request.
    assert asyncio.run(run()) is True
    assert adv._redis_available is False
    assert adv._redis_retry_after > 0


def test_redis_window_uses_the_in_process_fallback_when_redis_is_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _no_redis():
        return None

    monkeypatch.setattr(adv, "_get_redis", _no_redis)
    assert asyncio.run(adv._redis_is_allowed("k", 1, 60)) is True
    assert asyncio.run(adv._redis_is_allowed("k", 1, 60)) is False


def test_public_is_allowed_delegates_to_the_redis_path(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_fake_redis(monkeypatch, _FakeRedis())
    assert asyncio.run(adv.is_allowed("ai:req:op", 1, 60)) is True


# ── FastAPI dependency ───────────────────────────────────────────────────────


def _request(path: str = "/api/x", forwarded: str | None = None, host: str | None = "10.0.0.7"):
    headers = {"X-Forwarded-For": forwarded} if forwarded else {}
    client = SimpleNamespace(host=host) if host is not None else None
    return SimpleNamespace(
        url=SimpleNamespace(path=path),
        headers=headers,
        client=client,
    )


def test_dependency_admits_then_returns_429_with_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException

    _use_fake_redis(monkeypatch, _FakeRedis())
    dep = adv.rate_limit_dependency("1 per minute")

    asyncio.run(dep(_request(forwarded="203.0.113.9, 10.0.0.1")))
    with pytest.raises(HTTPException) as err:
        asyncio.run(dep(_request(forwarded="203.0.113.9, 10.0.0.1")))
    assert err.value.status_code == 429
    assert err.value.headers == {"Retry-After": "60"}
    assert isinstance(err.value.detail, dict)
    assert err.value.detail["error"] == "rate_limit_exceeded"


def test_dependency_keys_on_the_client_address_without_a_forwarded_header(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_fake_redis(monkeypatch, _FakeRedis())
    dep = adv.rate_limit_dependency("5 per minute")
    assert asyncio.run(dep(_request(host="10.0.0.8"))) is None
    assert asyncio.run(dep(_request(host=None))) is None  # "unknown" key, still admitted


def test_dependency_uses_the_supplied_key_function(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException

    _use_fake_redis(monkeypatch, _FakeRedis())
    dep = adv.rate_limit_dependency("1 per minute", key_func=lambda req: "operator-7")
    asyncio.run(dep(_request(host="10.0.0.1")))
    with pytest.raises(HTTPException):
        asyncio.run(dep(_request(host="10.0.0.2")))  # same operator key, different address


def test_dependency_with_an_invalid_rate_is_effectively_unlimited(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_fake_redis(monkeypatch, _FakeRedis())
    dep = adv.rate_limit_dependency("not a rate")
    for _ in range(3):
        assert asyncio.run(dep(_request())) is None
