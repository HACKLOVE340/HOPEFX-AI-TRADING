"""cache/market_data_cache.py: WriteThroughCache and CacheWarmer.

Both classes were almost entirely uncovered (about 130 statements). They decide
what the trading path reads when Redis is missing or stale, so these tests pin:

- a write reaches the cache and the backing store, and a read that misses the
  cache is served from the store and then cached,
- a failing backing store degrades to a miss, and never takes the read down,
- the warmer counts only what it actually cached, and a bad symbol does not stop
  the rest,
- the background refresh runs, and stops when told to.

MarketDataCache falls back to its in-memory store here, so no Redis is needed.
"""

from __future__ import annotations

import time

import pytest

from cache.market_data_cache import CacheWarmer, MarketDataCache, Timeframe, WriteThroughCache


@pytest.fixture
def cache():
    c = MarketDataCache(host="127.0.0.1", port=1, enable_fallback=True, max_retries=1, retry_delay=0)
    yield c
    c.close()


class _Store:
    """A backing store with the four methods WriteThroughCache requires."""

    def __init__(self):
        self.ticks: dict[str, object] = {}
        self.ohlcv: dict[tuple[str, str], list] = {}
        self.stored_ticks: list[str] = []
        self.stored_ohlcv: list[tuple[str, str]] = []

    def get_tick(self, symbol):
        return self.ticks.get(symbol)

    def store_tick(self, symbol, value):
        self.stored_ticks.append(symbol)
        self.ticks[symbol] = value

    def get_ohlcv(self, symbol, timeframe, limit):
        return self.ohlcv.get((symbol, timeframe))

    def store_ohlcv(self, symbol, timeframe, data):
        self.stored_ohlcv.append((symbol, timeframe))
        self.ohlcv[(symbol, timeframe)] = data


class _BrokenStore(_Store):
    def get_tick(self, symbol):
        raise ConnectionError("store down")

    def get_ohlcv(self, symbol, timeframe, limit):
        raise ConnectionError("store down")

    def store_tick(self, symbol, value):
        raise ConnectionError("store down")

    def store_ohlcv(self, symbol, timeframe, data):
        raise ConnectionError("store down")


BARS = [{"t": 1, "o": 1.0, "h": 2.0, "l": 0.5, "c": 1.5, "v": 10}]


# ── WriteThroughCache ─────────────────────────────────────────────────────


def test_a_tick_write_reaches_both_the_cache_and_the_store(cache):
    store = _Store()
    wt = WriteThroughCache(cache, store)
    wt.set_tick("XAU_USD", {"bid": 2000.0, "ask": 2000.5})
    assert store.stored_ticks == ["XAU_USD"]
    assert wt.get_tick("XAU_USD") is not None
    assert wt.stats()["writes"] == 1


def test_a_cache_miss_is_served_from_the_store_and_then_cached(cache):
    store = _Store()
    store.ticks["EUR_USD"] = {"bid": 1.1, "ask": 1.1001}
    wt = WriteThroughCache(cache, store)

    assert wt.get_tick("EUR_USD") == {"bid": 1.1, "ask": 1.1001}
    assert wt.stats()["misses"] == 1
    # The second read is a cache hit: the store is not consulted again.
    store.ticks.clear()
    assert wt.get_tick("EUR_USD") is not None
    assert wt.stats()["hits"] == 1


def test_a_symbol_in_neither_place_is_a_miss_not_an_error(cache):
    wt = WriteThroughCache(cache, _Store())
    assert wt.get_tick("NOPE") is None
    assert wt.stats()["misses"] == 1
    assert wt.stats()["hit_rate_pct"] == 0.0


def test_a_failing_store_turns_a_read_into_a_miss(cache):
    wt = WriteThroughCache(cache, _BrokenStore())
    assert wt.get_tick("XAU_USD") is None
    assert wt.get_ohlcv("XAU_USD", "1m") is None


def test_a_failing_store_does_not_stop_a_write_from_reaching_the_cache(cache):
    wt = WriteThroughCache(cache, _BrokenStore())
    wt.set_tick("XAU_USD", {"bid": 1.0})
    wt.set_ohlcv("XAU_USD", "1m", BARS)
    assert wt.get_tick("XAU_USD") is not None
    assert wt.stats()["writes"] == 2


def test_ohlcv_write_through_and_read_through(cache):
    store = _Store()
    wt = WriteThroughCache(cache, store)
    wt.set_ohlcv("XAU_USD", "1m", BARS)
    assert store.stored_ohlcv == [("XAU_USD", "1m")]
    assert wt.get_ohlcv("XAU_USD", "1m") is not None

    store.ohlcv[("EUR_USD", "1h")] = BARS
    assert wt.get_ohlcv("EUR_USD", "1h") == BARS
    assert wt.stats()["hit_rate_pct"] == 50.0


def test_hit_rate_is_zero_with_no_reads(cache):
    assert WriteThroughCache(cache, _Store()).stats()["hit_rate_pct"] == 0.0


# ── CacheWarmer ───────────────────────────────────────────────────────────


class _Source:
    def __init__(self, ticks=None, bars=None, fail_on=()):
        self.ticks = ticks or {}
        self.bars = bars or {}
        self.fail_on = set(fail_on)
        self.tick_calls = 0
        self.ohlcv_calls = 0

    def get_latest_tick(self, symbol):
        self.tick_calls += 1
        if symbol in self.fail_on:
            raise RuntimeError(f"feed error for {symbol}")
        return self.ticks.get(symbol)

    def get_ohlcv(self, symbol, timeframe, limit):
        self.ohlcv_calls += 1
        if symbol in self.fail_on:
            raise RuntimeError(f"feed error for {symbol}")
        return self.bars.get((symbol, timeframe))


def test_warm_symbols_counts_only_the_ticks_it_cached(cache):
    source = _Source(ticks={"XAU_USD": {"bid": 1.0}, "EUR_USD": {"bid": 2.0}})
    warmer = CacheWarmer(cache, source)
    assert warmer.warm_symbols(["XAU_USD", "EUR_USD", "NO_SUCH"]) == 2
    assert cache.get_tick("XAU_USD") is not None
    assert warmer.stats()["total_warmed"] == 2
    assert warmer.stats()["last_warm_at"] is not None


def test_a_feed_error_on_one_symbol_does_not_stop_the_others(cache):
    source = _Source(ticks={"EUR_USD": {"bid": 2.0}}, fail_on={"XAU_USD"})
    warmer = CacheWarmer(cache, source)
    assert warmer.warm_symbols(["XAU_USD", "EUR_USD"]) == 1
    assert cache.get_tick("EUR_USD") is not None


def test_warm_ohlcv_counts_pairs_with_bars_and_skips_empty_ones(cache):
    source = _Source(
        bars={("XAU_USD", "1m"): BARS, ("XAU_USD", "1h"): [], ("EUR_USD", "1m"): BARS},
    )
    warmer = CacheWarmer(cache, source)
    warmed = warmer.warm_ohlcv(["XAU_USD", "EUR_USD"], [Timeframe.ONE_MINUTE, Timeframe.ONE_HOUR])
    assert warmed == 2
    assert source.ohlcv_calls == 4


def test_warm_ohlcv_accepts_plain_string_timeframes(cache):
    source = _Source(bars={("XAU_USD", "5m"): BARS})
    assert CacheWarmer(cache, source).warm_ohlcv(["XAU_USD"], ["5m"]) == 1


def test_warm_ohlcv_survives_a_feed_error(cache):
    source = _Source(bars={("EUR_USD", "1m"): BARS}, fail_on={"XAU_USD"})
    assert CacheWarmer(cache, source).warm_ohlcv(["XAU_USD", "EUR_USD"], [Timeframe.ONE_MINUTE]) == 1


def test_the_background_refresh_runs_and_stops(cache):
    source = _Source(ticks={"XAU_USD": {"bid": 1.0}})
    warmer = CacheWarmer(cache, source)
    warmer.schedule_refresh(["XAU_USD"], timeframes=[Timeframe.ONE_MINUTE], interval_s=0.01)
    deadline = time.monotonic() + 5
    while source.tick_calls < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert warmer.stats()["refresh_running"] is True
    warmer.stop()
    assert warmer.stats()["refresh_running"] is False
    assert source.tick_calls >= 2


def test_a_second_schedule_while_running_does_not_start_another_thread(cache):
    source = _Source()
    warmer = CacheWarmer(cache, source)
    warmer.schedule_refresh(["XAU_USD"], interval_s=60)
    first = warmer._refresh_thread
    warmer.schedule_refresh(["XAU_USD"], interval_s=60)
    assert warmer._refresh_thread is first
    warmer.stop()


def test_stop_is_safe_when_nothing_was_scheduled(cache):
    warmer = CacheWarmer(cache, _Source())
    warmer.stop()
    assert warmer.stats()["refresh_running"] is False
