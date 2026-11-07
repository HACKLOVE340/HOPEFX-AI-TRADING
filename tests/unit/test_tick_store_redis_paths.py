"""Tick store: backend selection, the Redis fallback, and the in-memory store.

``data_layer/tick_store.py`` is where every price tick is kept for the signal
engine and the charts. Two things must hold: a plain Redis (no RedisTimeSeries
module) must be detected as such and get the sorted-set fallback, so ticks are
stored rather than silently dropped; and the Redis connection must carry the
configured password. Redis is replaced by an in-process fake, so no server is
contacted.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, cast

import pytest
import redis

import data_layer.tick_store as ts

# The error text a plain Redis 6.x returns for a command it does not know, as
# redis-py surfaces it. Lower case, no ERR prefix.
_UNKNOWN_TS = redis.exceptions.ResponseError(
    "unknown command `TS.INFO`, with args beginning with: `probe_key_hopefx_init`, "
)


class _FakeRedis:
    """Just enough of redis.Redis for the sorted-set fallback and the TS probe."""

    def __init__(self, *, has_timeseries: bool) -> None:
        self.has_timeseries = has_timeseries
        self.zsets: dict[str, dict[str, float]] = {}
        self.commands: list[tuple] = []

    def execute_command(self, *args):
        self.commands.append(args)
        if not self.has_timeseries:
            raise _UNKNOWN_TS

    def zadd(self, key, mapping):
        self.zsets.setdefault(key, {}).update(mapping)

    def zremrangebyscore(self, key, lo, hi):
        z = self.zsets.get(key, {})
        for member, score in list(z.items()):
            if score <= hi:
                del z[member]

    def zrevrangebyscore(self, key, hi, lo, start=0, num=None, withscores=False):
        z = self.zsets.get(key, {})
        hi_v = float("inf") if hi == "+inf" else float(hi)
        lo_v = float("-inf") if lo == "-inf" else float(lo)
        rows = sorted(((m, s) for m, s in z.items() if lo_v <= s <= hi_v), key=lambda r: -r[1])
        return rows[start : start + num] if num else rows

    def delete(self, key):
        return 1 if self.zsets.pop(key, None) is not None else 0

    def ping(self):
        return True


def _install_redis(monkeypatch: pytest.MonkeyPatch, fake: _FakeRedis, seen_urls: list[str]) -> None:
    def _from_url(url, **kwargs):
        seen_urls.append(url)
        return fake

    monkeypatch.setattr(cast(Any, redis.__dict__["Redis"]), "from_url", staticmethod(_from_url))


# ── TimeSeries detection ─────────────────────────────────────────────────────


def test_a_plain_redis_is_detected_as_having_no_timeseries(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRedis(has_timeseries=False)
    _install_redis(monkeypatch, fake, [])
    backend = ts._RedisTimeSeriesBackend("redis://localhost:6379/0")
    assert backend._has_ts is False


def test_a_plain_redis_stores_ticks_in_the_sorted_set_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRedis(has_timeseries=False)
    _install_redis(monkeypatch, fake, [])
    backend = ts._RedisTimeSeriesBackend("redis://localhost:6379/0")
    backend.insert("XAUUSD", 1_700_000_000_000_000_000, 1900.0, 1900.5, volume=2.0, source="oanda")
    assert "ticks:XAUUSD:ticks" in fake.zsets
    assert len(fake.zsets["ticks:XAUUSD:ticks"]) == 1
    # No TimeSeries command was attempted: nothing is dropped on the TS path.
    assert not any(c and c[0] == "TS.ADD" for c in fake.commands)


def test_the_sorted_set_fallback_reads_back_what_it_wrote(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRedis(has_timeseries=False)
    _install_redis(monkeypatch, fake, [])
    backend = ts._RedisTimeSeriesBackend("redis://localhost:6379/0")
    base = 1_700_000_000_000_000_000
    backend.insert("XAUUSD", base, 1900.0, 1900.4)
    backend.insert("XAUUSD", base + 1_000_000_000, 1901.0, 1901.4)
    rows = backend.query("XAUUSD", limit=10)
    assert [r["bid"] for r in rows] == [1901.0, 1900.0]  # newest first
    assert rows[0]["spread"] == pytest.approx(0.4)
    latest = backend.latest("XAUUSD")
    assert latest is not None
    assert latest["bid"] == 1901.0


def test_the_sorted_set_keeps_two_identical_ticks_in_the_same_millisecond(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRedis(has_timeseries=False)
    _install_redis(monkeypatch, fake, [])
    backend = ts._RedisTimeSeriesBackend("redis://localhost:6379/0")
    t = 1_700_000_000_000_000_000
    backend.insert("XAUUSD", t, 1900.0, 1900.4)
    backend.insert("XAUUSD", t + 1, 1900.0, 1900.4)  # same ms, identical values
    assert len(fake.zsets["ticks:XAUUSD:ticks"]) == 2


def test_the_sorted_set_trims_ticks_older_than_retention(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRedis(has_timeseries=False)
    _install_redis(monkeypatch, fake, [])
    backend = ts._RedisTimeSeriesBackend("redis://localhost:6379/0", retention_ms=1_000)
    old = 1_700_000_000_000_000_000
    backend.insert("XAUUSD", old, 1900.0, 1900.4)
    backend.insert("XAUUSD", old + 5_000_000_000, 1901.0, 1901.4)  # 5 s later
    remaining = fake.zsets["ticks:XAUUSD:ticks"]
    assert len(remaining) == 1
    assert list(remaining.values())[0] == old // 1_000_000 + 5_000


def test_flush_removes_every_series_key_for_the_symbol(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRedis(has_timeseries=False)
    _install_redis(monkeypatch, fake, [])
    backend = ts._RedisTimeSeriesBackend("redis://localhost:6379/0")
    backend.insert("XAUUSD", 1_700_000_000_000_000_000, 1900.0, 1900.4)
    assert backend.flush("XAUUSD") == 1
    assert backend.query("XAUUSD") == []


def test_health_reports_the_timeseries_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRedis(has_timeseries=False)
    _install_redis(monkeypatch, fake, [])
    backend = ts._RedisTimeSeriesBackend("redis://localhost:6379/0")
    assert backend.health() == {"backend": "redis_timeseries", "status": "ok", "ts_module": False}


def test_a_known_timeseries_command_error_does_not_mark_the_module_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Known(_FakeRedis):
        def execute_command(self, *args):
            self.commands.append(args)
            raise redis.exceptions.ResponseError("TSDB: the key does not exist")

    _install_redis(monkeypatch, _Known(has_timeseries=True), [])
    backend = ts._RedisTimeSeriesBackend("redis://localhost:6379/0")
    assert backend._has_ts is True


# ── connection carries the password ──────────────────────────────────────────


def test_the_redis_backend_connects_with_the_configured_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_PASSWORD", "unit-test-pw")  # pragma: allowlist secret
    fake = _FakeRedis(has_timeseries=False)
    seen: list[str] = []
    _install_redis(monkeypatch, fake, seen)
    ts._RedisTimeSeriesBackend("redis://localhost:6379/0")
    assert seen == ["redis://:unit-test-pw@localhost:6379/0"]  # pragma: allowlist secret


# ── OHLCV aggregation ────────────────────────────────────────────────────────


def _tick(ts_ns: int, mid: float, volume: float = 1.0) -> dict:
    return {"ts_ns": ts_ns, "mid": mid, "volume": volume}


def test_aggregation_of_no_ticks_is_empty() -> None:
    assert ts._aggregate_ohlcv([], 60, 10) == []


def test_a_bar_takes_open_and_close_from_the_earliest_and_latest_tick() -> None:
    sec = 1_000_000_000
    # Given out of order: the open is the earliest tick, not the first in the list.
    ticks = [_tick(30 * sec, 1902.0), _tick(5 * sec, 1900.0), _tick(50 * sec, 1901.0)]
    (bar,) = ts._aggregate_ohlcv(ticks, 60, 10)
    assert bar["open"] == 1900.0
    assert bar["close"] == 1901.0
    assert bar["high"] == 1902.0
    assert bar["low"] == 1900.0
    assert bar["volume"] == 3.0
    assert bar["tick_count"] == 3
    assert "_open_ts" not in bar and "_close_ts" not in bar


def test_bars_are_newest_first_and_limited() -> None:
    minute = 60 * 1_000_000_000
    ticks = [_tick(i * minute, 100.0 + i) for i in range(5)]
    bars = ts._aggregate_ohlcv(ticks, 60, 3)
    assert [b["open"] for b in bars] == [104.0, 103.0, 102.0]


# ── in-memory backend and the public façade ─────────────────────────────────


@pytest.fixture()
def memory_store(monkeypatch: pytest.MonkeyPatch) -> ts.TickStore:
    monkeypatch.setattr(ts, "_FORCE_BACKEND", "memory")
    return ts.TickStore()


def test_the_facade_selects_the_memory_backend_when_forced(memory_store: ts.TickStore) -> None:
    assert memory_store._backend_name == "_MemoryBackend"


def test_the_memory_backend_is_a_bounded_ring_per_symbol(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = ts._MemoryBackend(max_per_symbol=3)
    for i in range(5):
        backend.insert("EURUSD", i, 1.1, 1.1002)
    assert [r["ts_ns"] for r in backend.query("EURUSD", limit=10)] == [4, 3, 2]


def test_memory_queries_respect_the_time_window() -> None:
    backend = ts._MemoryBackend()
    for i in range(10):
        backend.insert("EURUSD", i * 10, 1.1, 1.1002)
    rows = backend.query("EURUSD", since_ns=30, until_ns=60, limit=50)
    assert [r["ts_ns"] for r in rows] == [60, 50, 40, 30]


def test_the_facade_round_trip(memory_store: ts.TickStore) -> None:
    base = 1_700_000_000_000_000_000
    memory_store.insert("XAUUSD", base, 1900.0, 1900.4, volume=2.0, source="oanda")
    memory_store.insert("XAUUSD", base + 1_000_000_000, 1901.0, 1901.2)
    latest = memory_store.latest("XAUUSD")
    assert latest is not None and latest["bid"] == 1901.0
    assert memory_store.health()["status"] == "ok"
    assert memory_store.flush("XAUUSD") == 2
    assert memory_store.latest("XAUUSD") is None


def test_the_facade_swallows_a_backend_error_and_logs_it(memory_store: ts.TickStore, caplog) -> None:
    def _boom(*a, **k):
        raise RuntimeError("disk on fire")

    memory_store._backend.insert = _boom  # type: ignore[method-assign]
    memory_store.insert("XAUUSD", 1, 1.0, 1.1)  # must not raise
    assert any("disk on fire" in r.getMessage() for r in caplog.records)


def test_the_facade_ohlcv_dataframe_has_the_expected_columns(memory_store: ts.TickStore) -> None:
    minute = 60 * 1_000_000_000
    base = 1_700_000_000 // 60 * minute
    for i in range(4):
        memory_store.insert("XAUUSD", base + i * 15_000_000_000, 1900.0 + i, 1900.2 + i, volume=1.0)
    df = memory_store.to_ohlcv_df("XAUUSD", timeframe_s=60, limit=10)
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert len(df) == 1
    assert df.iloc[0]["high"] == pytest.approx(1903.1)


def test_batch_insert_counts_only_the_ticks_it_stored(memory_store: ts.TickStore) -> None:
    n = memory_store.batch_insert(
        [
            {"symbol": "EURUSD", "ts_ns": 1, "bid": 1.1, "ask": 1.1002},
            {"symbol": "EURUSD", "ts_ns": 2, "bid": 1.1, "ask": 1.1002},
        ]
    )
    assert n == 2


def test_query_range_returns_ticks_inside_the_window_oldest_first(memory_store: ts.TickStore) -> None:
    start = datetime(2026, 10, 27, 10, 0, tzinfo=timezone.utc)
    end = datetime(2026, 10, 27, 10, 5, tzinfo=timezone.utc)
    inside = int(start.timestamp() * 1_000_000_000) + 60_000_000_000
    memory_store.insert("EURUSD", inside, 1.1, 1.1002)
    memory_store.insert("EURUSD", int(end.timestamp() * 1_000_000_000) + 1, 1.2, 1.2002)  # after the window
    df = memory_store.query_range("EURUSD", start, end)
    assert len(df) == 1
    assert df.iloc[0]["bid"] == pytest.approx(1.1)


def test_the_async_wrapper_round_trips_through_the_store(memory_store: ts.TickStore) -> None:
    async def _run():
        store = ts.AsyncTickStore(memory_store)
        assert await store.insert(symbol="EURUSD", ts_ns=5, bid=1.1, ask=1.1002) is None
        latest = await store.latest("EURUSD")
        health = await store.health()
        await store.close()
        return latest, health

    latest, health = asyncio.run(_run())
    assert latest is not None and latest["bid"] == 1.1
    assert health["status"] == "ok"


# ── Redis TimeSeries path (server with the module) ───────────────────────────


class _FakeTS(_FakeRedis):
    """A server that has RedisTimeSeries: TS.CREATE / TS.ADD / TS.RANGE."""

    def __init__(self) -> None:
        super().__init__(has_timeseries=True)
        self.series: dict[str, dict[int, float]] = {}

    def execute_command(self, *args):
        self.commands.append(args)
        cmd = args[0]
        if cmd == "TS.INFO":
            return {}
        if cmd == "TS.CREATE":
            if args[1] in self.series:
                raise redis.exceptions.ResponseError("TSDB: key already exists")
            self.series[args[1]] = {}
            return "OK"
        if cmd == "TS.ADD":
            self.series.setdefault(args[1], {})[int(args[2])] = float(args[3])
            return int(args[2])
        if cmd in ("TS.RANGE", "TS.REVRANGE"):
            key, lo, hi = args[1], args[2], args[3]
            lo_v = -(10**18) if lo == "-" else int(lo)
            hi_v = 10**18 if hi == "+" else int(hi)
            pts = sorted((t, v) for t, v in self.series.get(key, {}).items() if lo_v <= t <= hi_v)
            if cmd == "TS.REVRANGE":
                pts.reverse()
            count = args[args.index("COUNT") + 1] if "COUNT" in args else len(pts)
            return [[t, v] for t, v in pts[:count]]
        raise AssertionError(f"unexpected command {args}")

    def delete(self, key):
        return 1 if self.series.pop(key, None) is not None else 0


def test_with_timeseries_each_tick_is_written_to_three_series(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeTS()
    _install_redis(monkeypatch, fake, [])
    backend = ts._RedisTimeSeriesBackend("redis://localhost:6379/0")
    assert backend._has_ts is True
    backend.insert("XAUUSD", 1_700_000_000_000_000_000, 1900.0, 1900.5, volume=2.0)
    assert set(fake.series) == {"ticks:XAUUSD:bid", "ticks:XAUUSD:ask", "ticks:XAUUSD:volume"}
    assert list(fake.series["ticks:XAUUSD:ask"].values()) == [1900.5]


def test_a_second_insert_does_not_recreate_the_series(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeTS()
    _install_redis(monkeypatch, fake, [])
    backend = ts._RedisTimeSeriesBackend("redis://localhost:6379/0")
    backend.insert("XAUUSD", 1_700_000_000_000_000_000, 1900.0, 1900.5)
    backend.insert("XAUUSD", 1_700_000_001_000_000_000, 1901.0, 1901.5)
    creates = [c for c in fake.commands if c[0] == "TS.CREATE"]
    assert len(creates) == 3  # bid, ask, volume: once each, not once per tick


def test_a_timeseries_query_pairs_bid_with_ask_and_reads_newest_first(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeTS()
    _install_redis(monkeypatch, fake, [])
    backend = ts._RedisTimeSeriesBackend("redis://localhost:6379/0")
    base = 1_700_000_000_000_000_000
    backend.insert("XAUUSD", base, 1900.0, 1900.4)
    backend.insert("XAUUSD", base + 1_000_000_000, 1901.0, 1901.6)
    rows = backend.query("XAUUSD", limit=10)
    assert [r["bid"] for r in rows] == [1901.0, 1900.0]
    assert rows[0]["ask"] == pytest.approx(1901.6)
    assert rows[0]["spread"] == pytest.approx(0.6)


def test_a_timeseries_query_failure_is_logged_and_returns_nothing(monkeypatch: pytest.MonkeyPatch, caplog) -> None:
    fake = _FakeTS()
    _install_redis(monkeypatch, fake, [])
    backend = ts._RedisTimeSeriesBackend("redis://localhost:6379/0")
    healthy = fake.execute_command

    def _broken(*args):
        if args[0] == "TS.REVRANGE":
            raise redis.exceptions.ConnectionError("gone")
        return healthy(*args)

    monkeypatch.setattr(fake, "execute_command", _broken)
    assert backend.query("XAUUSD") == []
    assert any("TS.RANGE failed" in r.getMessage() for r in caplog.records)


def test_a_series_that_already_exists_is_not_created_again(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Exists(_FakeTS):
        def execute_command(self, *args):
            if args[0] == "TS.CREATE":
                self.commands.append(args)
                raise redis.exceptions.ResponseError("TSDB: key already exists")
            return super().execute_command(*args)

    fake = _Exists()
    _install_redis(monkeypatch, fake, [])
    backend = ts._RedisTimeSeriesBackend("redis://localhost:6379/0")
    for i in range(3):
        backend.insert("XAUUSD", 1_700_000_000_000_000_000 + i, 1900.0, 1900.5)
    assert len([c for c in fake.commands if c[0] == "TS.CREATE"]) == 3  # one per series, ever


def test_timeseries_flush_deletes_all_three_series(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeTS()
    _install_redis(monkeypatch, fake, [])
    backend = ts._RedisTimeSeriesBackend("redis://localhost:6379/0")
    backend.insert("XAUUSD", 1_700_000_000_000_000_000, 1900.0, 1900.5)
    assert backend.flush("XAUUSD") == 3


# ── backend selection ────────────────────────────────────────────────────────


def test_selection_prefers_redis_when_it_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ts, "_FORCE_BACKEND", "")
    monkeypatch.setattr(ts, "_TIMESCALEDB_URL", "")
    # "Configured and answering" is the scenario: without a configured URL the
    # F-33 rule sends selection straight to memory without dialling anything.
    monkeypatch.setattr(ts, "_redis_url", lambda: "redis://localhost:6379/0")
    _install_redis(monkeypatch, _FakeTS(), [])
    assert ts.TickStore()._backend_name == "_RedisTimeSeriesBackend"


def test_selection_falls_back_to_memory_when_redis_does_not_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ts, "_FORCE_BACKEND", "")
    monkeypatch.setattr(ts, "_TIMESCALEDB_URL", "")

    class _Down(_FakeRedis):
        def ping(self):
            raise redis.exceptions.ConnectionError("refused")

    _install_redis(monkeypatch, _Down(has_timeseries=True), [])
    assert ts.TickStore()._backend_name == "_MemoryBackend"


def test_forced_timescale_that_fails_goes_to_memory_not_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ts, "_FORCE_BACKEND", "timescaledb")
    monkeypatch.setattr(ts, "_TIMESCALEDB_URL", "postgresql://nowhere/none")

    def _no_timescale(url):
        raise RuntimeError("cannot connect")

    monkeypatch.setattr(ts, "_TimescaleBackend", _no_timescale)
    assert ts.TickStore()._backend_name == "_MemoryBackend"


def test_forced_memory_never_touches_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ts, "_FORCE_BACKEND", "memory")

    def _must_not_connect(*a, **k):
        raise AssertionError("Redis contacted while memory is forced")

    monkeypatch.setattr(cast(Any, redis.__dict__["Redis"]), "from_url", staticmethod(_must_not_connect))
    assert ts.TickStore()._backend_name == "_MemoryBackend"


def test_the_facade_query_and_ohlcv_go_through_the_selected_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ts, "_FORCE_BACKEND", "")
    monkeypatch.setattr(ts, "_TIMESCALEDB_URL", "")
    fake = _FakeTS()
    _install_redis(monkeypatch, fake, [])
    store = ts.TickStore()
    base = 1_700_000_000 // 60 * 60 * 1_000_000_000
    for i in range(3):
        store.insert("XAUUSD", base + i * 20_000_000_000, 1900.0 + i, 1900.5 + i)
    latest = store.latest("XAUUSD")
    assert latest is not None
    assert latest["bid"] == 1902.0
    bars = store.ohlcv("XAUUSD", timeframe_s=60, limit=5)  # a DataFrame
    assert len(bars) == 1 and bars.iloc[0]["high"] == pytest.approx(1902.25)
    assert len(store.query("XAUUSD", limit=2)) == 2  # a DataFrame, newest two
