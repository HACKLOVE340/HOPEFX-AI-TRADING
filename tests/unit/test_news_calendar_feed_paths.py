"""Paths of ``data/news_calendar_feed.py`` not reached by the earlier tests.

The feed decides when the trading loop goes quiet around high-impact releases,
so three things matter: which events are kept, what happens when the source is
down (the static fallback), and what reaches Redis. The network and Redis are
replaced with fakes here; nothing leaves the process.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

import data.news_calendar_feed as ncf


def _item(currency: str, impact: str, date: str = "01-27-2025", time: str = "8:30am") -> dict:
    return {"currency": currency, "impact": impact, "date": date, "time": time}


# ── parsing ─────────────────────────────────────────────────────────────────


def test_parser_keeps_high_impact_watched_currencies_and_shifts_to_utc() -> None:
    events = ncf._parse_forexfactory([_item("USD", "High")])
    assert events == [datetime(2025, 1, 27, 13, 30, tzinfo=UTC)]  # 8:30 Eastern, +5h


def test_parser_drops_low_impact_and_unwatched_currencies() -> None:
    events = ncf._parse_forexfactory(
        [
            _item("USD", "Low"),
            _item("EUR", "High"),  # not watched
            _item("XAU", "Medium"),  # below the minimum impact
        ]
    )
    assert events == []


def test_parser_accepts_country_when_currency_is_missing() -> None:
    events = ncf._parse_forexfactory([{"country": "all", "impact": "high", "date": "02-03-2025", "time": "12:00pm"}])
    assert len(events) == 1


def test_parser_skips_an_event_whose_date_does_not_parse() -> None:
    events = ncf._parse_forexfactory([_item("USD", "High", date="not-a-date")])
    assert events == []


def test_parser_treats_a_missing_time_as_midnight() -> None:
    item = {"currency": "USD", "impact": "high", "date": "03-01-2025"}
    events = ncf._parse_forexfactory([item])
    assert events == [datetime(2025, 3, 1, 5, 0, tzinfo=UTC)]


def test_static_fallback_returns_only_future_events() -> None:
    events = ncf._static_fallback()
    now = datetime.now(UTC)
    assert all(e > now for e in events)
    assert len(events) <= 2  # next NFP and next CPI at most


# ── fetching ────────────────────────────────────────────────────────────────


class _Resp:
    def __init__(self, status: int, payload) -> None:
        self.status = status
        self._payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def json(self, content_type=None):
        return self._payload


class _Session:
    def __init__(self, resp: _Resp) -> None:
        self._resp = resp

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def get(self, url, **kwargs):
        return self._resp


def _patch_session(monkeypatch: pytest.MonkeyPatch, resp: _Resp | Exception) -> None:
    import aiohttp

    def _factory(*a, **k):
        if isinstance(resp, Exception):
            raise resp
        return _Session(resp)

    monkeypatch.setattr(aiohttp, "ClientSession", _factory)


def test_fetch_returns_parsed_events_on_http_200(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_session(monkeypatch, _Resp(200, [_item("USD", "High")]))
    events = asyncio.run(ncf.NewsCalendarFeed()._fetch_forexfactory())
    assert len(events) == 1


def test_fetch_returns_nothing_on_a_non_200_response(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_session(monkeypatch, _Resp(503, []))
    assert asyncio.run(ncf.NewsCalendarFeed()._fetch_forexfactory()) == []


def test_fetch_returns_nothing_when_the_network_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_session(monkeypatch, ConnectionError("dns failure"))
    assert asyncio.run(ncf.NewsCalendarFeed()._fetch_forexfactory()) == []


# ── Redis ───────────────────────────────────────────────────────────────────


class _Pipe:
    def __init__(self, store: dict) -> None:
        self._store = store
        self._ops: list = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def delete(self, key):
        self._ops.append(("delete", key))

    def rpush(self, key, *values):
        self._ops.append(("rpush", key, values))

    def expire(self, key, seconds):
        self._ops.append(("expire", key, seconds))

    async def execute(self):
        for op in self._ops:
            if op[0] == "delete":
                self._store.pop(op[1], None)
            elif op[0] == "rpush":
                self._store.setdefault(op[1], []).extend(op[2])
            elif op[0] == "expire":
                self._store.setdefault("__ttl__", {})[op[1]] = op[2]


class _FakeRedis:
    def __init__(self, store: dict, *, fail: bool = False) -> None:
        self.store = store
        self.fail = fail
        self.closed = False

    def pipeline(self, transaction=True):
        if self.fail:
            raise ConnectionError("redis down")
        return _Pipe(self.store)

    async def lrange(self, key, lo, hi):
        return list(self.store.get(key, []))

    async def aclose(self):
        self.closed = True


def _patch_redis(monkeypatch: pytest.MonkeyPatch, client: _FakeRedis) -> None:
    monkeypatch.setattr(ncf.aioredis, "from_url", lambda *a, **k: client)


def test_write_stores_sorted_iso_strings_with_a_ttl(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict = {}
    _patch_redis(monkeypatch, _FakeRedis(store))
    later = datetime(2025, 2, 1, 13, 30, tzinfo=UTC)
    earlier = datetime(2025, 1, 1, 13, 30, tzinfo=UTC)
    count = asyncio.run(ncf.NewsCalendarFeed()._write_redis([later, earlier]))
    assert count == 2
    assert store[ncf.REDIS_KEY] == [earlier.isoformat(), later.isoformat()]
    assert store["__ttl__"][ncf.REDIS_KEY] == ncf.REDIS_TTL_S


def test_write_with_no_events_touches_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict = {}
    _patch_redis(monkeypatch, _FakeRedis(store))
    assert asyncio.run(ncf.NewsCalendarFeed()._write_redis([])) == 0
    assert store == {}


def test_write_failure_returns_zero_and_does_not_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_redis(monkeypatch, _FakeRedis({}, fail=True))
    count = asyncio.run(ncf.NewsCalendarFeed()._write_redis([datetime(2025, 1, 1, tzinfo=UTC)]))
    assert count == 0


def test_list_events_reads_back_what_was_written(monkeypatch: pytest.MonkeyPatch) -> None:
    store = {ncf.REDIS_KEY: ["2025-01-01T13:30:00+00:00"]}
    _patch_redis(monkeypatch, _FakeRedis(store))
    assert asyncio.run(ncf.NewsCalendarFeed().list_events()) == ["2025-01-01T13:30:00+00:00"]


def test_list_events_returns_empty_when_redis_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Down:
        def lrange(self, *a):
            raise ConnectionError("down")

    monkeypatch.setattr(ncf.aioredis, "from_url", lambda *a, **k: _Down())
    assert asyncio.run(ncf.NewsCalendarFeed().list_events()) == []


# ── refresh and lifecycle ───────────────────────────────────────────────────


def test_refresh_falls_back_to_static_events_when_the_feed_is_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict = {}
    _patch_redis(monkeypatch, _FakeRedis(store))
    fallback = [datetime(2030, 1, 4, 13, 30, tzinfo=UTC), datetime(2030, 1, 15, 13, 30, tzinfo=UTC)]
    monkeypatch.setattr(ncf, "_static_fallback", lambda: list(fallback))

    async def _empty(self):
        return []

    monkeypatch.setattr(ncf.NewsCalendarFeed, "_fetch_forexfactory", _empty)
    assert asyncio.run(ncf.NewsCalendarFeed().refresh_once()) == 2
    assert store[ncf.REDIS_KEY] == [e.isoformat() for e in fallback]


def test_refresh_stores_what_the_feed_returned(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict = {}
    _patch_redis(monkeypatch, _FakeRedis(store))
    when = datetime(2030, 1, 4, 13, 30, tzinfo=UTC)

    async def _one(self):
        return [when]

    monkeypatch.setattr(ncf.NewsCalendarFeed, "_fetch_forexfactory", _one)
    assert asyncio.run(ncf.NewsCalendarFeed().refresh_once()) == 1
    assert store[ncf.REDIS_KEY] == [when.isoformat()]


def test_run_loops_until_stop_is_called(monkeypatch: pytest.MonkeyPatch) -> None:
    feed = ncf.NewsCalendarFeed()
    calls = {"n": 0}

    async def _refresh():
        calls["n"] += 1
        await feed.stop()
        return 0

    monkeypatch.setattr(feed, "refresh_once", _refresh)
    monkeypatch.setattr(ncf, "REFRESH_INTERVAL_S", 0.0)
    asyncio.run(feed.run())
    assert calls["n"] == 1
    assert feed._running is False


def test_default_redis_url_is_local_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    assert ncf.NewsCalendarFeed()._redis_url == "redis://localhost:6379/0"


def test_main_runs_one_refresh_then_lists_what_was_stored(monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []

    async def _refresh(self):
        order.append("refresh")
        return 2

    async def _list(self):
        order.append("list")
        return ["2030-01-04T13:30:00+00:00"]

    monkeypatch.setattr(ncf.NewsCalendarFeed, "refresh_once", _refresh)
    monkeypatch.setattr(ncf.NewsCalendarFeed, "list_events", _list)
    asyncio.run(ncf._main())
    assert order == ["refresh", "list"]
