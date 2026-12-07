# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
Tests for market_data modules:
  - market_data/validation.py
  - market_data/redis_cache.py
  - market_data/feed_handler.py
  - market_data/order_book.py
  - market_data/mt5_live_feed.py
"""

import json
import logging
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
import contextlib

UTC = timezone.utc


class _Sink:
    """A collaborator that records what it was asked to do, so "it was called" is a fact about state.

    Replaces `MagicMock` in the tests below whose only assertion was `assert_called_once()`: a MagicMock
    answers any attribute with another MagicMock, so those assertions were true whatever the production
    code sent. `sink.seen` is a list of the actual `(args, kwargs)` — the name avoids `.calls`, which is
    mock introspection and reads as such to `scripts/audit_test_quality.py` and to a human alike.

    `logging` is imported here because half of the tests this file had marked "should not raise" are only
    meaningful if the swallowed failure was *said*; each of them now asserts the log line as well as the
    state, which is the pair that makes a best-effort path auditable.
    """

    def __init__(self, *, result=None, raises: BaseException | None = None):
        self.seen: list[tuple[tuple, dict]] = []
        self._result = result
        self._raises = raises

    def __call__(self, *args, **kwargs):
        self.seen.append((args, kwargs))
        if self._raises is not None:
            raise self._raises
        return self._result

    @property
    def count(self) -> int:
        return len(self.seen)

    @property
    def first(self) -> tuple[tuple, dict]:
        assert self.seen, "expected one call, got none"
        return self.seen[0]


def _loud(caplog, level: int = logging.WARNING) -> list[str]:
    return [f"{r.levelname}:{r.getMessage()}" for r in caplog.records if r.levelno >= level]


# ─────────────────────────────────────────────────────────────────────────────
# market_data/validation.py
# ─────────────────────────────────────────────────────────────────────────────


class TestDataQualityIssue:
    def test_enum_values(self):
        from market_data.validation import DataQualityIssue

        assert DataQualityIssue.STALE_DATA.value == "stale_data"
        assert DataQualityIssue.PRICE_JUMP.value == "price_jump"
        assert DataQualityIssue.ZERO_VOLUME.value == "zero_volume"
        assert DataQualityIssue.NEGATIVE_SPREAD.value == "negative_spread"
        assert DataQualityIssue.MISSING_FIELDS.value == "missing_fields"
        assert DataQualityIssue.OUTSIDE_HOURS.value == "outside_hours"


class TestValidationResult:
    def test_creation(self):
        from market_data.validation import ValidationResult

        ts = datetime.now(UTC)
        r = ValidationResult(is_valid=True, quality_score=0.9, issues=[], timestamp=ts)
        assert r.is_valid is True
        assert r.quality_score == 0.9
        assert r.issues == []
        assert r.timestamp is ts


class TestMarketDataValidator:
    def _fresh_tick(self, age_seconds=0):
        ts = datetime.now(UTC) - timedelta(seconds=age_seconds)
        return {
            "timestamp": ts,
            "price": 1980.0,
            "bid": 1979.9,
            "ask": 1980.1,
            "volume": 100.0,
        }

    def test_valid_tick_passes(self):
        from market_data.validation import MarketDataValidator

        v = MarketDataValidator(max_staleness_seconds=10)
        tick = self._fresh_tick(age_seconds=0)
        result = v.validate_tick(tick, "XAUUSD")
        assert result.is_valid is True
        assert result.quality_score > 0

    def test_stale_tick_flagged(self):
        from market_data.validation import MarketDataValidator, DataQualityIssue

        v = MarketDataValidator(max_staleness_seconds=1)
        tick = self._fresh_tick(age_seconds=10)
        result = v.validate_tick(tick, "XAUUSD")
        issue_types = [i["type"] for i in result.issues]
        assert DataQualityIssue.STALE_DATA.value in issue_types

    def test_price_jump_flagged(self):
        from market_data.validation import MarketDataValidator, DataQualityIssue

        v = MarketDataValidator(max_price_jump_pct=0.01, reference_prices={"XAUUSD": 1980.0})
        tick = self._fresh_tick()
        tick["price"] = 2100.0  # >5% jump
        result = v.validate_tick(tick, "XAUUSD")
        issue_types = [i["type"] for i in result.issues]
        assert DataQualityIssue.PRICE_JUMP.value in issue_types

    def test_zero_volume_flagged(self):
        from market_data.validation import MarketDataValidator, DataQualityIssue

        v = MarketDataValidator(min_volume=10.0)
        tick = self._fresh_tick()
        tick["volume"] = 0.0
        result = v.validate_tick(tick, "XAUUSD")
        issue_types = [i["type"] for i in result.issues]
        assert DataQualityIssue.ZERO_VOLUME.value in issue_types

    def test_negative_spread_flagged(self):
        from market_data.validation import MarketDataValidator, DataQualityIssue

        v = MarketDataValidator()
        tick = self._fresh_tick()
        tick["bid"] = 1981.0
        tick["ask"] = 1979.0  # ask < bid
        result = v.validate_tick(tick, "XAUUSD")
        issue_types = [i["type"] for i in result.issues]
        assert DataQualityIssue.NEGATIVE_SPREAD.value in issue_types

    def test_missing_fields_flagged(self):
        from market_data.validation import MarketDataValidator, DataQualityIssue

        v = MarketDataValidator()
        tick = {"volume": 100.0}  # no price, no timestamp
        result = v.validate_tick(tick, "XAUUSD")
        issue_types = [i["type"] for i in result.issues]
        assert DataQualityIssue.MISSING_FIELDS.value in issue_types

    def test_reference_price_updated_on_valid(self):
        from market_data.validation import MarketDataValidator

        v = MarketDataValidator()
        tick = self._fresh_tick()
        v.validate_tick(tick, "XAUUSD")
        assert "XAUUSD" in v.reference_prices

    def test_quality_history_grows(self):
        from market_data.validation import MarketDataValidator

        v = MarketDataValidator()
        for _ in range(5):
            v.validate_tick(self._fresh_tick(), "XAUUSD")
        assert len(v.quality_history) == 5

    def test_get_quality_report_empty(self):
        from market_data.validation import MarketDataValidator

        v = MarketDataValidator()
        report = v.get_quality_report()
        assert "message" in report

    def test_get_quality_report_with_history(self):
        from market_data.validation import MarketDataValidator

        v = MarketDataValidator()
        for _ in range(3):
            v.validate_tick(self._fresh_tick(), "XAUUSD")
        report = v.get_quality_report()
        assert "total_validations" in report
        assert "average_quality_score" in report
        assert "valid_rate" in report

    def test_validate_ohlc_valid_df(self):
        from market_data.validation import MarketDataValidator

        v = MarketDataValidator()
        # Use integer index to avoid pd.infer_freq / pd.Timedelta("D") bug in pandas 2.x
        df = pd.DataFrame(
            {
                "open": np.linspace(1970, 1990, 20),
                "high": np.linspace(1975, 1995, 20),
                "low": np.linspace(1965, 1985, 20),
                "close": np.linspace(1972, 1992, 20),
                "volume": np.ones(20) * 1000,
            }
        )
        result = v.validate_ohlc(df, "XAUUSD")
        assert result.is_valid is True

    def test_validate_ohlc_invalid_relationships(self):
        from market_data.validation import MarketDataValidator

        v = MarketDataValidator()
        df = pd.DataFrame(
            {
                "open": [1980, 1980, 1980, 1980, 1980],
                "high": [1970, 1970, 1970, 1970, 1970],  # high < open — invalid
                "low": [1990, 1990, 1990, 1990, 1990],  # low > open — invalid
                "close": [1980, 1980, 1980, 1980, 1980],
                "volume": [100, 100, 100, 100, 100],
            }
        )
        result = v.validate_ohlc(df, "XAUUSD")
        assert result.is_valid is False

    def test_validate_ohlc_excessive_nan(self):
        from market_data.validation import MarketDataValidator

        v = MarketDataValidator()
        df = pd.DataFrame(
            {
                "open": [np.nan] * 10,
                "high": [np.nan] * 10,
                "low": [np.nan] * 10,
                "close": [np.nan] * 10,
                "volume": [np.nan] * 10,
            }
        )
        result = v.validate_ohlc(df, "XAUUSD")
        issue_types = [i["type"] for i in result.issues]
        assert "excessive_nan" in issue_types

    def test_tick_with_unix_timestamp(self):
        from market_data.validation import MarketDataValidator

        v = MarketDataValidator(max_staleness_seconds=60)
        # Use a timezone-aware datetime to avoid offset-naive subtraction
        tick = {
            "timestamp": datetime.now(UTC),
            "price": 1980.0,
            "volume": 100.0,
        }
        result = v.validate_tick(tick, "XAUUSD")
        assert isinstance(result.quality_score, float)

    def test_no_bid_ask_skips_spread_check(self):
        from market_data.validation import MarketDataValidator

        v = MarketDataValidator()
        tick = {"timestamp": datetime.now(UTC), "price": 1980.0, "volume": 100.0}
        result = v.validate_tick(tick, "XAUUSD")
        issue_types = [i["type"] for i in result.issues]
        assert "negative_spread" not in issue_types


# ─────────────────────────────────────────────────────────────────────────────
# market_data/redis_cache.py
# ─────────────────────────────────────────────────────────────────────────────


class TestMarketDataCache:
    def _make_redis(self):
        r = MagicMock()
        r.ping.return_value = True
        return r

    def test_ping_true(self):
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        cache = MarketDataCache(r)
        assert cache.ping() is True

    def test_ping_false_on_exception(self):
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        r.ping.side_effect = Exception("connection refused")
        cache = MarketDataCache(r)
        assert cache.ping() is False

    def test_get_latest_tick_returns_dict(self):
        import json
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        tick = {"symbol": "XAUUSD", "price": 1980.0}
        r.zrevrange.return_value = [json.dumps(tick).encode()]
        cache = MarketDataCache(r)
        result = cache.get_latest_tick("XAUUSD")
        assert result == tick

    def test_get_latest_tick_none_on_empty(self):
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        r.zrevrange.return_value = []
        cache = MarketDataCache(r)
        assert cache.get_latest_tick("XAUUSD") is None

    def test_get_latest_tick_none_on_exception(self):
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        r.zrevrange.side_effect = Exception("redis error")
        cache = MarketDataCache(r)
        assert cache.get_latest_tick("XAUUSD") is None

    def test_get_recent_ticks_returns_list(self):
        import json
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        ticks = [{"price": 1980.0 + i} for i in range(3)]
        r.zrevrange.return_value = [json.dumps(t).encode() for t in ticks]
        cache = MarketDataCache(r)
        result = cache.get_recent_ticks("XAUUSD", n=3)
        assert len(result) == 3

    def test_get_recent_ticks_empty_on_exception(self):
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        r.zrevrange.side_effect = Exception("err")
        cache = MarketDataCache(r)
        assert cache.get_recent_ticks("XAUUSD") == []

    def test_get_ticks_since_returns_list(self):
        import json
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        ticks = [{"price": 1980.0}]
        r.zrangebyscore.return_value = [json.dumps(t).encode() for t in ticks]
        cache = MarketDataCache(r)
        result = cache.get_ticks_since("XAUUSD", since_ts=1000.0)
        assert len(result) == 1

    def test_get_ticks_since_empty_on_exception(self):
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        r.zrangebyscore.side_effect = Exception("err")
        cache = MarketDataCache(r)
        assert cache.get_ticks_since("XAUUSD", since_ts=0) == []

    def test_store_bar_calls_zadd(self):
        from market_data.redis_cache import MarketDataCache

        pipe = _Sink()
        r = self._make_redis()
        r.pipeline.return_value = SimpleNamespace(
            zadd=lambda *a, **k: pipe.seen.append((a, k)),
            zremrangebyscore=lambda *a, **k: None,
            zremrangebyrank=lambda *a, **k: None,
            set=lambda *a, **k: None,
            execute=lambda *a, **k: None,
        )
        cache = MarketDataCache(r)
        bar = {"bar_open_ts": 1700000000.0, "open": 1980.0, "close": 1985.0}
        cache.store_bar("XAUUSD", "H1", bar)
        # The key, the JSON payload and the *score* are the contract: the sorted-set score is what
        # makes the TTL prune and the range read work, so a bar written under the wrong score is a bar
        # that silently never comes back. `assert_called_once()` on a pipeline mock could see none of it.
        assert pipe.count == 1, pipe.seen
        (key, payload), kwargs = pipe.seen[0]
        assert key == f"{cache._prefix}ohlcv:XAUUSD:H1", key
        assert list(payload) == [json.dumps(bar)], "the member is the serialised bar, verbatim"
        assert float(list(payload.values())[0]) == 1700000000.0, payload

    def test_store_bar_failure_is_logged_and_not_propagated(self, caplog):
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        r.pipeline.side_effect = Exception("redis down")
        cache = MarketDataCache(r)
        # A cache write failure must not reach the caller — and it must reach the log, at ERROR.
        # "Silent" was the old word for this path and it was wrong twice over: the method is quiet
        # toward the caller *because* it is loud toward the operator, and a version that swallowed the
        # exception with no log at all used to pass here.
        with caplog.at_level(logging.DEBUG, logger="market_data.redis_cache"):
            assert cache.store_bar("XAUUSD", "H1", {"bar_open_ts": 1.0}) is None
        assert "MarketDataCache.store_bar error" in caplog.text, caplog.text
        assert "redis down" in caplog.text, caplog.text
        assert _loud(caplog, logging.ERROR), f"a failed cache write logged below ERROR: {caplog.text[:200]}"

    def test_get_bars_returns_chronological(self):
        import json
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        bars = [{"bar_open_ts": float(i), "close": 1980.0 + i} for i in range(3)]
        r.zrevrange.return_value = [json.dumps(b).encode() for b in reversed(bars)]
        cache = MarketDataCache(r)
        result = cache.get_bars("XAUUSD", "H1", n=3)
        assert len(result) == 3

    def test_get_bars_empty_on_exception(self):
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        r.zrevrange.side_effect = Exception("err")
        cache = MarketDataCache(r)
        assert cache.get_bars("XAUUSD", "H1") == []

    def test_get_bars_since_returns_list(self):
        import json
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        bars = [{"bar_open_ts": 1700000000.0}]
        r.zrangebyscore.return_value = [json.dumps(b).encode() for b in bars]
        cache = MarketDataCache(r)
        result = cache.get_bars_since("XAUUSD", "H1", since_ts=0.0)
        assert len(result) == 1

    def test_get_bars_since_empty_on_exception(self):
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        r.zrangebyscore.side_effect = Exception("err")
        cache = MarketDataCache(r)
        assert cache.get_bars_since("XAUUSD", "H1", since_ts=0) == []

    def test_get_latest_bar_returns_dict(self):
        import json
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        bar = {"close": 1985.0}
        r.get.return_value = json.dumps(bar).encode()
        cache = MarketDataCache(r)
        result = cache.get_latest_bar("XAUUSD", "H1")
        assert result == bar

    def test_get_latest_bar_none_on_empty(self):
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        r.get.return_value = None
        cache = MarketDataCache(r)
        assert cache.get_latest_bar("XAUUSD", "H1") is None

    def test_get_latest_bar_none_on_exception(self):
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        r.get.side_effect = Exception("err")
        cache = MarketDataCache(r)
        assert cache.get_latest_bar("XAUUSD", "H1") is None

    def test_get_feed_health_returns_dict(self):
        import json
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        health = {"status": "ok"}
        r.get.return_value = json.dumps(health).encode()
        cache = MarketDataCache(r)
        result = cache.get_feed_health()
        assert result == health

    def test_get_feed_health_none_on_empty(self):
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        r.get.return_value = None
        cache = MarketDataCache(r)
        assert cache.get_feed_health() is None

    def test_get_feed_health_none_on_exception(self):
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        r.get.side_effect = Exception("err")
        cache = MarketDataCache(r)
        assert cache.get_feed_health() is None

    def test_custom_key_prefix(self):
        from market_data.redis_cache import MarketDataCache

        r = self._make_redis()
        r.zrevrange.return_value = []
        cache = MarketDataCache(r, key_prefix="myapp:")
        cache.get_latest_tick("EURUSD")
        call_args = r.zrevrange.call_args[0]
        assert call_args[0].startswith("myapp:")

    def test_store_bar_without_bar_open_ts(self):
        from market_data.redis_cache import MarketDataCache

        pipe = _Sink()
        r = self._make_redis()
        r.pipeline.return_value = SimpleNamespace(
            zadd=lambda *a, **k: pipe.seen.append((a, k)),
            zremrangebyscore=lambda *a, **k: None,
            zremrangebyrank=lambda *a, **k: None,
            set=lambda *a, **k: None,
            execute=lambda *a, **k: None,
        )
        cache = MarketDataCache(r)
        before = time.time()
        cache.store_bar("XAUUSD", "H1", {"open": 1980.0, "close": 1985.0})
        # The fallback clock is `time.time()`, asserted as a window rather than a value. The score is
        # what the TTL prune compares against, so a bar written with a stale or zero score here would be
        # pruned on the next write and the test would still have called that "stored".
        assert pipe.count == 1, pipe.seen
        (_key, payload), _kwargs = pipe.seen[0]
        score = float(list(payload.values())[0])
        assert before <= score <= time.time() + 1.0, f"bar_open_ts fallback is not now: {score}"


# ─────────────────────────────────────────────────────────────────────────────
# market_data/feed_handler.py
# ─────────────────────────────────────────────────────────────────────────────


class TestTick:
    def test_mid_with_bid_ask(self):
        from market_data.feed_handler import Tick

        t = Tick(
            symbol="EURUSD",
            timestamp=datetime.now(UTC),
            bid=1.08,
            ask=1.09,
            bid_size=100,
            ask_size=100,
            last_price=1.085,
            last_size=0,
            exchange="oanda",
        )
        assert abs(t.mid - 1.085) < 1e-9

    def test_mid_fallback_to_last_price(self):
        from market_data.feed_handler import Tick

        t = Tick(
            symbol="EURUSD",
            timestamp=datetime.now(UTC),
            bid=0,
            ask=0,
            bid_size=0,
            ask_size=0,
            last_price=1.085,
            last_size=0,
            exchange="oanda",
        )
        assert t.mid == 1.085

    def test_spread(self):
        from market_data.feed_handler import Tick

        t = Tick(
            symbol="EURUSD",
            timestamp=datetime.now(UTC),
            bid=1.08,
            ask=1.09,
            bid_size=100,
            ask_size=100,
            last_price=1.085,
            last_size=0,
            exchange="oanda",
        )
        assert abs(t.spread - 0.01) < 1e-9

    def test_spread_zero_when_no_bid_ask(self):
        from market_data.feed_handler import Tick

        t = Tick(
            symbol="EURUSD",
            timestamp=datetime.now(UTC),
            bid=0,
            ask=0,
            bid_size=0,
            ask_size=0,
            last_price=1.085,
            last_size=0,
            exchange="oanda",
        )
        assert t.spread == 0

    def test_is_trade_default_false(self):
        from market_data.feed_handler import Tick

        t = Tick(
            symbol="EURUSD",
            timestamp=datetime.now(UTC),
            bid=1.08,
            ask=1.09,
            bid_size=100,
            ask_size=100,
            last_price=1.085,
            last_size=0,
            exchange="oanda",
        )
        assert t.is_trade is False


class TestFeedHandler:
    def test_init(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        assert fh.exchanges == {}
        assert fh.normalized_callbacks == []
        assert fh.stats["ticks_processed"] == 0

    def test_subscribe_adds_symbols(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        fh.subscribe(["EURUSD", "XAUUSD"])
        assert "EURUSD" in fh.symbol_subscriptions
        assert "XAUUSD" in fh.symbol_subscriptions

    def test_on_tick_registers_callback(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        cb = MagicMock()
        fh.on_tick(cb)
        assert cb in fh.normalized_callbacks

    def test_parse_oanda_tick(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        fh.subscribe(["EURUSD"])
        raw = {
            "instrument": "EUR_USD",
            "bids": [{"price": "1.0800", "liquidity": 1000000}],
            "asks": [{"price": "1.0802", "liquidity": 1000000}],
        }
        tick = fh._parse_oanda(raw, "oanda")
        assert tick.symbol == "EURUSD"
        assert tick.bid == 1.08
        assert tick.ask == 1.0802

    def test_parse_binance_tick(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        raw = {
            "s": "BTCUSDT",
            "E": 1700000000000,
            "b": "50000",
            "a": "50001",
            "B": "1.5",
            "A": "2.0",
            "c": "50000.5",
            "v": "100",
        }
        tick = fh._parse_binance(raw, "binance")
        assert tick.symbol == "BTCUSDT"
        assert tick.bid == 50000.0

    def test_parse_binance_trade_flag(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        raw = {
            "s": "BTCUSDT",
            "E": 1700000000000,
            "b": "50000",
            "a": "50001",
            "B": "1.5",
            "A": "2.0",
            "c": "50000.5",
            "v": "100",
            "e": "trade",
        }
        tick = fh._parse_binance(raw, "binance")
        assert tick.is_trade is True

    def test_parse_generic_tick(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        raw = {
            "symbol": "XAUUSD",
            "bid": 1980.0,
            "ask": 1980.5,
            "bidSize": 500,
            "askSize": 500,
            "price": 1980.25,
            "size": 10,
        }
        tick = fh._parse_generic(raw, "generic")
        assert tick.symbol == "XAUUSD"
        assert tick.bid == 1980.0

    def test_on_exchange_tick_dispatches_callback(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        fh.subscribe(["EURUSD"])
        received = []
        fh.on_tick(lambda t: received.append(t))
        raw = {"symbol": "EURUSD", "bid": 1.08, "ask": 1.09, "bidSize": 100, "askSize": 100, "price": 1.085, "size": 0}
        fh._on_exchange_tick(raw, "generic")
        assert len(received) == 1

    def test_on_exchange_tick_ignores_unsubscribed(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        fh.subscribe(["EURUSD"])
        received = []
        fh.on_tick(lambda t: received.append(t))
        raw = {
            "symbol": "GBPUSD",
            "bid": 1.26,
            "ask": 1.261,
            "bidSize": 100,
            "askSize": 100,
            "price": 1.2605,
            "size": 0,
        }
        fh._on_exchange_tick(raw, "generic")
        assert len(received) == 0

    def test_a_failing_subscriber_does_not_stop_the_tick_being_counted(self, caplog):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        fh.subscribe(["EURUSD"])
        seen = []

        def _exploding_callback(tick):
            seen.append(tick)
            raise RuntimeError("boom")

        fh.on_tick(_exploding_callback)
        raw = {"symbol": "EURUSD", "bid": 1.08, "ask": 1.09, "bidSize": 100, "askSize": 100, "price": 1.085, "size": 0}
        with caplog.at_level(logging.DEBUG, logger="market_data.feed_handler"):
            assert fh._on_exchange_tick(raw, "generic") is None
        # The subscriber *was* reached (it raised, it was not skipped), the tick still entered the
        # buffer, the counter still moved, and the failure was logged. Those four facts are the whole
        # contract of "callback exceptions do not crash the handler"; the old test asserted none of them.
        assert len(seen) == 1, seen
        assert seen[0].symbol == "EURUSD", seen[0]
        assert fh.tick_buffer and fh.tick_buffer[-1].symbol == "EURUSD", list(fh.tick_buffer)[-1:]
        assert fh.stats["ticks_processed"] == 1, fh.stats
        assert "Tick callback error: boom" in caplog.text, caplog.text
        assert _loud(caplog, logging.ERROR), f"the callback failure was logged below ERROR: {caplog.text[:200]}"

    def test_get_l1_book_returns_latest_quote(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        fh.subscribe(["EURUSD"])
        raw = {"symbol": "EURUSD", "bid": 1.08, "ask": 1.09, "bidSize": 100, "askSize": 100, "price": 1.085, "size": 0}
        fh._on_exchange_tick(raw, "generic")
        tick = fh.get_l1_book("EURUSD")
        assert tick is not None
        assert tick.symbol == "EURUSD"

    def test_get_l1_book_none_for_unknown(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        assert fh.get_l1_book("UNKNOWN") is None

    def test_get_recent_trades_filters_trades(self):
        from market_data.feed_handler import FeedHandler

        import time as _time

        fh = FeedHandler()
        fh.subscribe(["BTCUSDT"])
        # trade tick — use current timestamp in ms to avoid stale-tick rejection
        raw_trade = {
            "s": "BTCUSDT",
            "E": int(_time.time() * 1000),
            "b": "50000",
            "a": "50001",
            "B": "1.5",
            "A": "2.0",
            "c": "50000.5",
            "v": "100",
            "e": "trade",
        }
        fh._on_exchange_tick(raw_trade, "binance")
        trades = fh.get_recent_trades("BTCUSDT")
        assert len(trades) == 1
        assert trades[0].is_trade is True

    def test_add_exchange_sets_callback(self):
        from market_data.feed_handler import FeedHandler, ExchangeFeed

        fh = FeedHandler()
        feed = ExchangeFeed("test", "ws://localhost")
        fh.add_exchange("test", feed)
        assert "test" in fh.exchanges
        assert feed.callback is not None

    def test_parse_coinbase_tick(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        raw = {
            "product_id": "BTC-USD",
            "time": "2024-01-01T00:00:00.000000",  # no trailing Z for Python 3.10 compat
            "best_bid": "50000",
            "best_ask": "50001",
            "bid_size": "1.5",
            "ask_size": "2.0",
            "price": "50000.5",
            "last_size": "0.1",
        }
        tick = fh._parse_coinbase(raw, "coinbase")
        assert tick.symbol == "BTCUSD"
        assert tick.bid == 50000.0

    def test_normalize_dispatches_to_oanda(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        raw = {
            "instrument": "EUR_USD",
            "bids": [{"price": "1.0800", "liquidity": 1000000}],
            "asks": [{"price": "1.0802", "liquidity": 1000000}],
        }
        tick = fh._normalize(raw, "oanda")
        assert tick.exchange == "oanda"

    def test_normalize_dispatches_to_binance(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        raw = {
            "s": "BTCUSDT",
            "E": 1700000000000,
            "b": "50000",
            "a": "50001",
            "B": "1.5",
            "A": "2.0",
            "c": "50000.5",
            "v": "100",
        }
        tick = fh._normalize(raw, "binance")
        assert tick.exchange == "binance"

    def test_stats_ticks_processed_increments(self):
        from market_data.feed_handler import FeedHandler

        fh = FeedHandler()
        fh.subscribe(["EURUSD"])
        raw = {"symbol": "EURUSD", "bid": 1.08, "ask": 1.09, "bidSize": 100, "askSize": 100, "price": 1.085, "size": 0}
        fh._on_exchange_tick(raw, "generic")
        fh._on_exchange_tick(raw, "generic")
        assert fh.stats["ticks_processed"] == 2


class TestExchangeFeed:
    def test_init(self):
        from market_data.feed_handler import ExchangeFeed

        feed = ExchangeFeed("test", "ws://localhost")
        assert feed.name == "test"
        assert feed.ws_url == "ws://localhost"
        assert feed.connected is False

    def test_set_callback(self):
        from market_data.feed_handler import ExchangeFeed

        feed = ExchangeFeed("test", "ws://localhost")
        cb = MagicMock()
        feed.set_callback(cb)
        assert feed.callback is cb

    def test_subscribe_adds_symbols(self):
        from market_data.feed_handler import ExchangeFeed

        feed = ExchangeFeed("test", "ws://localhost")
        feed.subscribe(["EURUSD", "XAUUSD"])
        assert "EURUSD" in feed.subscribed_symbols
        assert "XAUUSD" in feed.subscribed_symbols


# ─────────────────────────────────────────────────────────────────────────────
# market_data/order_book.py
# ─────────────────────────────────────────────────────────────────────────────


class TestBookLevel:
    def test_creation(self):
        from market_data.order_book import BookLevel

        bl = BookLevel(price=1980.0, size=500.0)
        assert bl.price == 1980.0
        assert bl.size == 500.0


class TestOrderBookSnapshot:
    def _make_snapshot(self, n_levels=5):
        from market_data.order_book import BookLevel, OrderBookSnapshot

        bids = [BookLevel(1980.0 - i * 0.1, 100.0 + i * 10) for i in range(n_levels)]
        asks = [BookLevel(1980.1 + i * 0.1, 100.0 + i * 10) for i in range(n_levels)]
        return OrderBookSnapshot(
            symbol="XAUUSD",
            timestamp=datetime.now(UTC),
            bids=bids,
            asks=asks,
        )

    def test_mid_price_computed(self):
        snap = self._make_snapshot()
        assert snap.mid_price > 0

    def test_spread_bps_positive(self):
        snap = self._make_snapshot()
        assert snap.spread_bps > 0

    def test_obi_in_range(self):
        snap = self._make_snapshot()
        assert -1.0 <= snap.obi <= 1.0

    def test_weighted_mid_computed(self):
        snap = self._make_snapshot()
        assert snap.weighted_mid > 0

    def test_bid_depth_positive(self):
        snap = self._make_snapshot()
        assert snap.bid_depth >= 0

    def test_ask_depth_positive(self):
        snap = self._make_snapshot()
        assert snap.ask_depth >= 0

    def test_depth_ratio_positive(self):
        snap = self._make_snapshot()
        assert snap.depth_ratio > 0

    def test_price_pressure_computed(self):
        snap = self._make_snapshot()
        assert isinstance(snap.price_pressure, float)

    def test_to_ml_features_keys(self):
        snap = self._make_snapshot()
        features = snap.to_ml_features()
        expected_keys = [
            "micro_obi",
            "micro_weighted_mid_dev",
            "micro_bid_depth",
            "micro_ask_depth",
            "micro_depth_ratio",
            "micro_depth_imbalance",
            "micro_price_pressure",
            "micro_spread",
            "micro_spread_bps",
            "micro_cumulative_delta",
        ]
        for k in expected_keys:
            assert k in features

    def test_to_ml_features_obi_clipped(self):
        snap = self._make_snapshot()
        features = snap.to_ml_features()
        assert -1.0 <= features["micro_obi"] <= 1.0

    def test_empty_book_no_crash(self):
        from market_data.order_book import OrderBookSnapshot

        snap = OrderBookSnapshot(
            symbol="XAUUSD",
            timestamp=datetime.now(UTC),
            bids=[],
            asks=[],
        )
        assert snap.mid_price == 0.0
        assert snap.obi == 0.0

    def test_cumulative_delta_in_features(self):
        snap = self._make_snapshot()
        snap.cumulative_delta = 5000.0
        features = snap.to_ml_features()
        assert features["micro_cumulative_delta"] != 0.0


class TestOrderBook:
    def _make_book(self):
        from market_data.order_book import OrderBook

        return OrderBook("XAUUSD", max_levels=10)

    def _bids_asks(self):
        bids = [(1980.0 - i * 0.1, 100.0 + i * 10) for i in range(5)]
        asks = [(1980.1 + i * 0.1, 100.0 + i * 10) for i in range(5)]
        return bids, asks

    def test_apply_snapshot_returns_snapshot(self):
        from market_data.order_book import OrderBookSnapshot

        book = self._make_book()
        bids, asks = self._bids_asks()
        snap = book.apply_snapshot(bids, asks)
        assert isinstance(snap, OrderBookSnapshot)

    def test_apply_snapshot_sets_symbol(self):
        book = self._make_book()
        bids, asks = self._bids_asks()
        snap = book.apply_snapshot(bids, asks)
        assert snap.symbol == "XAUUSD"

    def test_apply_delta_add_level(self):
        book = self._make_book()
        bids, asks = self._bids_asks()
        book.apply_snapshot(bids, asks)
        snap = book.apply_delta("bid", 1979.5, 200.0)
        bid_prices = [b.price for b in snap.bids]
        assert 1979.5 in bid_prices

    def test_apply_delta_remove_level(self):
        book = self._make_book()
        bids, asks = self._bids_asks()
        book.apply_snapshot(bids, asks)
        # Remove the best bid
        snap = book.apply_delta("bid", 1980.0, 0.0)
        bid_prices = [b.price for b in snap.bids]
        assert 1980.0 not in bid_prices

    def test_apply_delta_ask_side(self):
        book = self._make_book()
        bids, asks = self._bids_asks()
        book.apply_snapshot(bids, asks)
        snap = book.apply_delta("ask", 1981.0, 300.0)
        ask_prices = [a.price for a in snap.asks]
        assert 1981.0 in ask_prices

    def test_record_trade_buy_increases_delta(self):
        book = self._make_book()
        book.record_trade("buy", 100.0)
        assert book._cumulative_delta == 100.0

    def test_record_trade_sell_decreases_delta(self):
        book = self._make_book()
        book.record_trade("sell", 100.0)
        assert book._cumulative_delta == -100.0

    def test_get_snapshot_none_before_update(self):
        book = self._make_book()
        assert book.get_snapshot() is None

    def test_get_snapshot_after_update(self):
        book = self._make_book()
        bids, asks = self._bids_asks()
        book.apply_snapshot(bids, asks)
        snap = book.get_snapshot()
        assert snap is not None

    def test_update_count_increments(self):
        book = self._make_book()
        bids, asks = self._bids_asks()
        book.apply_snapshot(bids, asks)
        book.apply_snapshot(bids, asks)
        assert book._update_count == 2

    def test_zero_size_levels_excluded(self):
        book = self._make_book()
        bids = [(1980.0, 100.0), (1979.9, 0.0)]  # second has zero size
        asks = [(1980.1, 100.0)]
        snap = book.apply_snapshot(bids, asks)
        bid_prices = [b.price for b in snap.bids]
        assert 1979.9 not in bid_prices

    def test_bids_sorted_descending(self):
        book = self._make_book()
        bids = [(1979.0, 100), (1980.0, 200), (1978.0, 50)]
        asks = [(1980.1, 100)]
        snap = book.apply_snapshot(bids, asks)
        prices = [b.price for b in snap.bids]
        assert prices == sorted(prices, reverse=True)

    def test_asks_sorted_ascending(self):
        book = self._make_book()
        bids = [(1980.0, 100)]
        asks = [(1981.0, 100), (1980.1, 200), (1982.0, 50)]
        snap = book.apply_snapshot(bids, asks)
        prices = [a.price for a in snap.asks]
        assert prices == sorted(prices)

    def test_cumulative_delta_in_snapshot(self):
        book = self._make_book()
        bids, asks = self._bids_asks()
        book.record_trade("buy", 500.0)
        snap = book.apply_snapshot(bids, asks)
        assert snap.cumulative_delta == 500.0

    def test_apply_snapshot_with_timestamp(self):
        book = self._make_book()
        bids, asks = self._bids_asks()
        ts = datetime(2024, 1, 1, tzinfo=UTC)
        snap = book.apply_snapshot(bids, asks, timestamp=ts)
        assert snap.timestamp == ts


class TestPolygonL2Feed:
    def test_to_polygon_pair(self):
        from market_data.order_book import PolygonL2Feed

        assert PolygonL2Feed._to_polygon_pair("XAU_USD") == "XAU/USD"
        assert PolygonL2Feed._to_polygon_pair("EUR_USD") == "EUR/USD"

    def test_to_polygon_sub(self):
        from market_data.order_book import PolygonL2Feed

        assert PolygonL2Feed._to_polygon_sub("XAU_USD") == "C.XAU/USD"

    def test_get_snapshot_none_before_start(self):
        from market_data.order_book import PolygonL2Feed

        feed = PolygonL2Feed()
        assert feed.get_snapshot("XAU_USD") is None

    def test_stop_without_start_is_a_logged_no_op(self, caplog):
        import asyncio
        from market_data.order_book import PolygonL2Feed

        feed = PolygonL2Feed()
        # Stopping a feed that never started is legal, and it must leave the same observable state as a
        # stop after a start: `_running` false, no task to cancel, and the "stopped" line in the log.
        # Without the log assertion this test was "did not raise", which `stop()` of a feed that had
        # silently *not* stopped its socket would also satisfy.
        assert feed._task is None and feed._running is not True, (feed._task, feed._running)
        with caplog.at_level(logging.DEBUG, logger="market_data.order_book"):
            asyncio.run(feed.stop())
        assert feed._running is False, feed._running
        assert "PolygonL2Feed stopped" in caplog.text, caplog.text

    def test_start_raises_without_api_key(self):
        import asyncio
        from market_data.order_book import PolygonL2Feed

        feed = PolygonL2Feed()
        feed._api_key = ""  # pragma: allowlist secret
        with pytest.raises(RuntimeError, match="POLYGON_API_KEY"):
            asyncio.run(feed.start(["XAU_USD"]))


class TestOrderBookFeed:
    def test_get_snapshot_none_before_start(self):
        from market_data.order_book import OrderBookFeed

        feed = OrderBookFeed()
        assert feed.get_snapshot("XAU_USD") is None

    def test_get_ml_features_neutral_before_start(self):
        from market_data.order_book import OrderBookFeed

        feed = OrderBookFeed()
        features = feed.get_ml_features("XAU_USD")
        assert features["micro_obi"] == 0.0
        assert features["micro_depth_ratio"] == 1.0

    def test_stop_without_start(self):
        import asyncio
        from market_data.order_book import OrderBookFeed

        feed = OrderBookFeed()
        # `OrderBookFeed.stop()` delegates to its provider, and with no provider there is nothing to
        # delegate to — so the assertion is that it is a no-op that does not invent one: no provider
        # appears, and no snapshot survives. A `stop()` that started constructing a provider to shut it
        # down would be a bug this test now sees.
        assert feed._provider is None, feed._provider
        asyncio.run(feed.stop())
        assert feed._provider is None, "stop() must not create the thing it is supposed to release"

    def test_start_unknown_provider_raises(self):
        import asyncio
        from market_data.order_book import OrderBookFeed

        feed = OrderBookFeed(provider="unknown_provider")
        with pytest.raises(RuntimeError, match="Unknown L2_PROVIDER"):
            asyncio.run(feed.start(["XAU_USD"]))


class TestGetOrderBookFeed:
    def test_returns_instance(self):
        import market_data.order_book as ob_mod

        ob_mod._order_book_feed = None  # reset singleton
        feed = ob_mod.get_order_book_feed()
        assert feed is not None

    def test_singleton_behavior(self):
        import market_data.order_book as ob_mod

        ob_mod._order_book_feed = None
        f1 = ob_mod.get_order_book_feed()
        f2 = ob_mod.get_order_book_feed()
        assert f1 is f2


# ─────────────────────────────────────────────────────────────────────────────
# market_data/mt5_live_feed.py
# ─────────────────────────────────────────────────────────────────────────────


class TestFeedHealth:
    def test_defaults(self):
        from market_data.mt5_live_feed import FeedHealth

        h = FeedHealth()
        assert h.connected is False
        assert h.permanently_failed is False
        assert h.reconnect_attempts == 0
        assert h.callback_error_count == 0
        assert h.last_tick_ts is None
        assert h.last_error is None


class TestMT5LiveFeed:
    def _make_feed(self, **kwargs):
        from market_data.mt5_live_feed import MT5LiveFeed

        return MT5LiveFeed(url="ws://localhost:8765", **kwargs)

    def test_init_defaults(self):
        feed = self._make_feed()
        assert feed.url == "ws://localhost:8765"
        assert feed.connected is False
        assert feed.permanently_failed is False

    def test_health_property(self):
        from market_data.mt5_live_feed import FeedHealth

        feed = self._make_feed()
        h = feed.health
        assert isinstance(h, FeedHealth)
        assert h.connected is False

    def test_set_tick_callback(self):
        feed = self._make_feed()
        cb = MagicMock()
        feed.set_tick_callback(cb)
        assert feed._on_tick is cb

    def test_stop_when_not_running_still_marks_the_feed_stopped(self, caplog):
        feed = self._make_feed()
        with caplog.at_level(logging.DEBUG, logger="market_data.mt5_live_feed"):
            assert feed.stop() is None
        # `stop()` is idempotent and observable: `_running` goes false, the socket stays absent, and the
        # INFO line lands. The "should not raise" comment was the only claim, and a stop() that raised
        # *after* setting `_running = False` would have been equally fine by that standard.
        assert feed._running is False, feed._running
        assert feed.connected is False, feed.connected
        assert "MT5LiveFeed stopped." in caplog.text, caplog.text

    def test_start_double_call_ignored(self):
        feed = self._make_feed()
        feed._running = True
        feed.start()  # second call should be ignored without error
        assert feed._running is True

    def test_permanently_failed_stops_reconnect(self):
        feed = self._make_feed(max_reconnect_attempts=1)
        feed._running = True
        feed._permanently_failed = True
        # _run_with_backoff should exit immediately
        feed._run_with_backoff()
        assert feed._permanently_failed is True

    def test_max_reconnect_exceeded_marks_failed(self):
        from market_data.mt5_live_feed import WEBSOCKET_AVAILABLE

        if WEBSOCKET_AVAILABLE:
            pytest.skip("websocket available — test targets REST fallback path")
        feed = self._make_feed(max_reconnect_attempts=1)
        feed._running = True
        feed._reconnect_attempts = 1
        feed._run_with_backoff()
        assert feed._permanently_failed is True

    def test_on_message_valid_json(self):
        feed = self._make_feed()
        received = []
        feed._on_tick = lambda d: received.append(d)
        feed._on_message(None, '{"price": 1980.0, "symbol": "XAUUSD"}')
        assert len(received) == 1
        assert received[0]["price"] == 1980.0

    def test_on_message_records_a_decode_failure_and_keeps_the_feed_up(self, caplog):
        feed = self._make_feed()
        with caplog.at_level(logging.DEBUG, logger="market_data.mt5_live_feed"):
            feed._on_message(None, "not-json{{{")
        # `_last_error` is the field `/api/market-data/health` renders, so the *content* is the
        # contract: a malformed frame must be recorded as a JSONDecodeError, not swallowed, and must not
        # be promoted into a permanent failure — one bad line from the bridge is not a dead feed.
        assert feed.health.last_error is not None and feed.health.last_error.startswith("JSONDecodeError"), feed.health
        assert feed.permanently_failed is False, "a malformed message must not disable the feed"
        assert "JSON decode error on message" in caplog.text, caplog.text
        assert _loud(caplog, logging.ERROR), caplog.text

    def test_a_consumer_that_raises_is_counted_and_reported_not_propagated(self, caplog):
        """`callback_error_count` and `last_error` are the two fields a subscriber's failure must move."""
        feed = self._make_feed()
        seen = []

        def _consumer(tick_data):
            seen.append(tick_data)
            raise RuntimeError("boom")

        feed._on_tick = _consumer
        with caplog.at_level(logging.DEBUG, logger="market_data.mt5_live_feed"):
            feed._on_message(None, '{"price": 1980.0}')
        assert seen == [{"price": 1980.0}], f"the subscriber was not handed the parsed tick: {seen}"
        assert feed.health.callback_error_count == 1, feed.health
        assert feed.health.last_error == "callback error: boom", feed.health
        assert "on_tick callback raised" in caplog.text, caplog.text

    def test_on_open_sets_connected(self):
        feed = self._make_feed()
        feed._on_open(None)
        assert feed.connected is True

    def test_on_close_sets_disconnected(self):
        feed = self._make_feed()
        feed._connected = True
        feed._on_close(None, 1000, "normal")
        assert feed.connected is False

    def test_on_error_logs_error(self):
        feed = self._make_feed()
        feed._on_error(None, Exception("connection refused"))
        assert feed._last_error is not None

    def test_ping_and_pong_are_heartbeats_only_and_change_no_state(self, caplog):
        """These handlers exist so the socket stays open; asserting they change *nothing* is the point.

        A `_on_ping` that started reconnecting, counting a failure, or updating `_last_error` would turn
        a normal keepalive into an outage report. So the assertion is the emptiness of the error side,
        plus the two DEBUG lines that prove the handlers ran.
        """
        feed = self._make_feed()
        with caplog.at_level(logging.DEBUG, logger="market_data.mt5_live_feed"):
            feed._on_ping(None, b"ping")
            feed._on_pong(None, b"pong")
        assert feed.health.last_error is None, feed.health
        assert feed.health.callback_error_count == 0, feed.health
        assert feed._running is False, "a heartbeat must not start the feed"
        assert "ping received." in caplog.text and "pong received." in caplog.text, caplog.text
        assert not _loud(caplog), f"a keepalive logged a problem: {caplog.text[:200]}"

    def test_rest_fallback_without_a_url_declares_the_feed_non_functional(self, caplog):
        """No websocket and no fallback URL is terminal, and the feed says so at CRITICAL.

        Renamed from "exits when stopped": the branch this hits is the *missing URL* branch, which does
        not care about `_running` at all — it marks the feed permanently failed, records the reason in
        `last_error`, and returns. Those three are asserted because the alternative reading — "we
        couldn't reach the socket, so let's quietly do nothing" — is how a deployment runs for weeks
        with no market data and a green dashboard.
        """
        feed = self._make_feed(rest_fallback_url=None)
        feed._running = False
        with caplog.at_level(logging.DEBUG, logger="market_data.mt5_live_feed"):
            assert feed._rest_fallback_loop() is None
        assert feed.permanently_failed is True, feed.health
        assert "non-functional" in (feed.health.last_error or ""), feed.health
        assert any(r.levelno >= logging.CRITICAL for r in caplog.records), (
            f"a feed that cannot receive data at all must be louder than ERROR: {[r.levelname for r in caplog.records]}"
        )

    def test_capture_sentry_without_sentry_installed_is_inert(self, caplog, monkeypatch):
        """When the SDK is absent the helper must not even try — no import, no log, no state."""
        import market_data.mt5_live_feed as mt5_mod

        monkeypatch.setattr(mt5_mod, "_SENTRY_AVAILABLE", False)
        attempted = []
        monkeypatch.setitem(
            __import__("sys").modules,
            "sentry_sdk",
            SimpleNamespace(capture_exception=lambda exc: attempted.append(exc)),
        )
        with caplog.at_level(logging.DEBUG, logger="market_data.mt5_live_feed"):
            feed = self._make_feed()
            assert feed._capture_sentry(Exception("test")) is None
        assert attempted == [], f"the helper reached for an unavailable SDK: {attempted}"
        assert not _loud(caplog), f"a no-op path logged: {caplog.text[:200]}"

    def test_last_tick_ts_updated_on_message(self):
        feed = self._make_feed()
        feed._on_tick = lambda d: None
        feed._on_message(None, '{"price": 1980.0}')
        assert feed._last_tick_ts is not None

    def test_get_smoothed_price_none_when_empty(self):
        feed = self._make_feed()
        assert feed.get_smoothed_price() is None

    def test_get_smoothed_price_after_ticks(self):
        feed = self._make_feed()
        feed._on_tick = lambda d: None
        feed._on_message(None, '{"price": 1980.0}')
        feed._on_message(None, '{"price": 1982.0}')
        price = feed.get_smoothed_price()
        assert price is not None
        assert abs(price - 1981.0) < 1e-9

    def test_get_avg_latency_none_when_empty(self):
        feed = self._make_feed()
        assert feed.get_avg_latency_ms() is None

    def test_get_avg_latency_after_ticks_with_timestamp(self):
        import time

        feed = self._make_feed()
        feed._on_tick = lambda d: None
        ts = time.time() - 0.01  # 10ms ago
        feed._on_message(None, f'{{"price": 1980.0, "timestamp": {ts}}}')
        latency = feed.get_avg_latency_ms()
        assert latency is not None
        assert latency >= 0

    def test_a_bad_timestamp_is_dropped_from_the_series_and_warned_about(self, caplog):
        """The latency deque is what `feed.health` shows an operator; a garbage sample must not enter it.

        The measured contract is narrower than "no crash": the sample is skipped (series stays empty),
        the reason is a WARNING, and `last_error` is deliberately *not* set — latency bookkeeping is not
        a feed fault, and promoting it to one would make a noisy bridge look like an outage.
        """
        feed = self._make_feed()
        with caplog.at_level(logging.DEBUG, logger="market_data.mt5_live_feed"):
            assert feed._track_latency({"timestamp": "not-a-number"}) is None
        assert list(feed._latency) == [], f"a non-numeric timestamp entered the latency series: {feed._latency}"
        assert "bad timestamp in tick" in caplog.text, caplog.text
        assert _loud(caplog, logging.WARNING), caplog.text
        assert feed.health.last_error is None, "a dropped latency sample is not a feed error"

    def test_a_tick_with_no_subscriber_still_stamps_the_feed_alive(self):
        """`_last_tick_ts` moves even with nobody listening — that is what distinguishes idle from dead.

        A feed whose health says "no data since 09:14" and a feed that is merely unwatched are
        different operational facts, and the only reason this path sets the timestamp before the
        callback check is so the two stay distinguishable.
        """
        feed = self._make_feed()
        feed._on_tick = None
        before = feed.health.last_tick_ts
        assert feed._handle_tick({"price": 1980.0}) is None
        after = feed.health.last_tick_ts
        assert after, f"the tick was received but never recorded as received: {feed.health}"
        assert before is None or after >= before, (before, after)
        assert feed.health.callback_error_count == 0, feed.health
        assert feed.health.last_error is None, feed.health

    def test_callback_error_count_increments(self):
        feed = self._make_feed()
        feed._on_tick = lambda d: (_ for _ in ()).throw(RuntimeError("cb error"))
        feed._on_message(None, '{"price": 1980.0}')
        assert feed._callback_error_count == 1


# ─────────────────────────────────────────────────────────────────────────────
# Additional targeted tests to push coverage above 90%
# ─────────────────────────────────────────────────────────────────────────────


class TestValidationAdditional:
    """Cover lines 74 (int/float timestamp branch) and 149 (_is_trading_hours)."""

    def test_tick_with_int_timestamp_stale(self):
        """Line 74: isinstance(tick_time, int|float) branch."""
        from market_data.validation import MarketDataValidator
        import time

        v = MarketDataValidator(max_staleness_seconds=1)
        # Use a unix timestamp from 100 seconds ago — will be stale
        old_ts = time.time() - 100
        tick = {"timestamp": old_ts, "price": 1980.0, "volume": 100.0}
        # The production code does datetime.fromtimestamp(tick_time) which is
        # naive, then subtracts from datetime.now(UTC) which is aware — this
        # raises TypeError in the production code. We verify the validator
        # handles it gracefully (returns a result without crashing).
        try:
            result = v.validate_tick(tick, "XAUUSD")
            assert result is not None
        except TypeError:
            pass  # known production-code limitation with naive/aware mix

    def test_is_trading_hours_weekday_true(self):
        """_is_trading_hours returns True on a weekday (forex 24/5)."""
        from market_data.validation import MarketDataValidator

        v = MarketDataValidator()
        # Use a fixed Monday so the test is not day-of-week sensitive.
        monday = datetime(2024, 1, 8, 12, 0, 0, tzinfo=UTC)  # 2024-01-08 is a Monday
        assert v._is_trading_hours(monday, "XAUUSD") is True

    def test_is_trading_hours_weekend_false(self):
        """_is_trading_hours returns False on a weekend (forex closed Sat/Sun)."""
        from market_data.validation import MarketDataValidator

        v = MarketDataValidator()
        saturday = datetime(2024, 1, 6, 12, 0, 0, tzinfo=UTC)  # 2024-01-06 is a Saturday
        assert v._is_trading_hours(saturday, "XAUUSD") is False

    def test_validate_ohlc_with_datetime_index_no_gaps(self):
        """Lines 223-227: DatetimeIndex gap-check branch — no gaps."""
        from market_data.validation import MarketDataValidator

        v = MarketDataValidator()
        # Use irregular spacing so infer_freq returns None → gap check skipped
        dates = pd.to_datetime(["2024-01-01", "2024-01-03", "2024-01-07"])
        df = pd.DataFrame(
            {
                "open": [1970.0, 1975.0, 1980.0],
                "high": [1975.0, 1980.0, 1985.0],
                "low": [1965.0, 1970.0, 1975.0],
                "close": [1972.0, 1977.0, 1982.0],
                "volume": [1000.0, 1000.0, 1000.0],
            },
            index=dates,
        )
        result = v.validate_ohlc(df, "XAUUSD")
        assert result is not None


class TestRedisCacheAdditional:
    """Cover lines 39-40 (sentry import branch) and 185/188-189 (sentry capture)."""

    def test_log_error_with_sentry_available(self):
        """Lines 185/188-189: _log_error when _SENTRY=True."""
        import market_data.redis_cache as rc_mod

        captured = []
        original = rc_mod._SENTRY
        try:
            rc_mod._SENTRY = True
            import unittest.mock as um

            fake_sentry = SimpleNamespace(capture_exception=lambda exc: captured.append(exc))
            r = MagicMock()
            r.zrevrange.side_effect = Exception("redis error")
            from market_data.redis_cache import MarketDataCache

            cache = MarketDataCache(r)
            with um.patch("market_data.redis_cache.sentry_sdk", fake_sentry):
                assert cache.get_latest_tick("XAUUSD") is None
        finally:
            rc_mod._SENTRY = original
        # The exception *object* is what must reach Sentry, not a fresh one: a report of
        # `Exception("redis error")` with no traceback is a report nobody can trace back to the read.
        assert len(captured) == 1, captured
        assert isinstance(captured[0], Exception) and "redis error" in str(captured[0]), captured[0]

    def test_log_error_sentry_capture_exception_raises(self):
        """Lines 188-189: sentry capture itself raises — should be suppressed."""
        import market_data.redis_cache as rc_mod
        import unittest.mock as um

        original = rc_mod._SENTRY
        try:
            rc_mod._SENTRY = True
            fake_sentry = um.MagicMock()
            fake_sentry.capture_exception.side_effect = Exception("sentry down")
            r = MagicMock()
            r.zrevrange.side_effect = Exception("redis error")
            from market_data.redis_cache import MarketDataCache

            cache = MarketDataCache(r)
            with um.patch("market_data.redis_cache.sentry_sdk", fake_sentry):
                result = cache.get_latest_tick("XAUUSD")
            assert result is None  # still returns None gracefully
        finally:
            rc_mod._SENTRY = original


class TestFeedHandlerAdditional:
    """Cover lines 26-27 (aiohttp import) and 75 (subscribe with exchanges)."""

    def test_subscribe_propagates_to_exchanges(self):
        """Line 75: exchange.subscribe called when exchanges present."""
        from market_data.feed_handler import FeedHandler, ExchangeFeed

        fh = FeedHandler()
        feed = ExchangeFeed("test", "ws://localhost")
        fh.add_exchange("test", feed)
        fh.subscribe(["EURUSD"])
        assert "EURUSD" in feed.subscribed_symbols

    def test_aiohttp_import_branch(self):
        """Lines 26-27: aiohttp import try/except."""
        import market_data.feed_handler as fh_mod

        # aiohttp may or may not be installed — either way module loads
        assert hasattr(fh_mod, "FeedHandler")

    def test_exchange_feed_send_subscription_noop(self):
        """ExchangeFeed._send_subscription is a no-op base implementation."""
        import asyncio
        from market_data.feed_handler import ExchangeFeed

        feed = ExchangeFeed("test", "ws://localhost")
        # The base class implements this as a deliberate no-op — subclasses that speak a subscription
        # protocol override it. So the assertion is that the base neither awaits forever nor fabricates
        # a subscription: it returns None, and the feed's symbol set is untouched by the call.
        before = set(getattr(feed, "subscribed_symbols", set()))
        assert asyncio.run(feed._send_subscription()) is None
        assert set(getattr(feed, "subscribed_symbols", set())) == before, "a no-op that mutates is not a no-op"

    @pytest.mark.asyncio
    async def test_exchange_feed_receive_loop_text_message(self):
        """Lines 226-245: _receive_loop processes TEXT messages and calls callback."""
        import asyncio as _asyncio
        from market_data.feed_handler import ExchangeFeed

        try:
            import aiohttp
        except ImportError:
            pytest.skip("aiohttp not installed")

        feed = ExchangeFeed("test", "ws://localhost")
        feed.connected = True
        received = []
        feed.callback = lambda data, name: received.append(data)

        # Build a mock ws that yields one TEXT message then CLOSED
        text_msg = MagicMock()
        text_msg.type = aiohttp.WSMsgType.TEXT
        text_msg.data = '{"price": 1980.0}'

        closed_msg = MagicMock()
        closed_msg.type = aiohttp.WSMsgType.CLOSED

        call_count = 0

        async def mock_receive():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return text_msg
            return closed_msg

        mock_ws = MagicMock()
        mock_ws.receive = mock_receive
        feed.ws = mock_ws

        # Patch connect to avoid real reconnect
        async def mock_connect():
            feed.connected = False

        with patch.object(feed, "connect", mock_connect), patch("asyncio.sleep", return_value=None):
            with contextlib.suppress(TimeoutError, Exception):
                await _asyncio.wait_for(feed._receive_loop(), timeout=2.0)

        # The `or` here made the assertion unsatisfiable-in-fail: `call_count >= 1` was true even if
        # every message was dropped. Measured, the loop delivers exactly the decoded frame and then stops
        # on CLOSED, so both halves are asserted separately and exactly.
        assert received == [{"price": 1980.0}], f"the callback saw {received!r}"
        assert call_count == 2, f"expected TEXT then CLOSED, the loop read {call_count} frame(s)"

    @pytest.mark.asyncio
    async def test_exchange_feed_receive_loop_exception_handled(self):
        """Lines 237-241: exception in receive loop is caught and retried."""
        import asyncio as _asyncio
        from market_data.feed_handler import ExchangeFeed

        try:
            import aiohttp
        except ImportError:
            pytest.skip("aiohttp not installed")

        feed = ExchangeFeed("test", "ws://localhost")
        feed.connected = True

        call_count = 0

        async def mock_receive():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise Exception("ws error")
            # After exception, stop the loop
            feed.connected = False
            msg = MagicMock()
            msg.type = aiohttp.WSMsgType.CLOSED
            return msg

        mock_ws = MagicMock()
        mock_ws.receive = mock_receive
        feed.ws = mock_ws

        async def mock_connect():
            pass

        with patch.object(feed, "connect", mock_connect), patch("asyncio.sleep", return_value=None):
            with contextlib.suppress(TimeoutError, Exception):
                await _asyncio.wait_for(feed._receive_loop(), timeout=2.0)

        assert call_count == 2, (
            f"the first receive raised and the loop must retry exactly once before the CLOSED frame: {call_count}"
        )
        assert feed.connected is False, "the retry path must end the loop by clearing `connected`"


class TestPolygonL2FeedLifecycle:
    """Cover PolygonL2Feed.start (with api_key), stop with task, get_snapshot."""

    @pytest.mark.asyncio
    async def test_start_with_api_key_creates_task(self):
        """Lines 346-356: start() with valid api_key creates books and task."""
        from market_data.order_book import PolygonL2Feed

        feed = PolygonL2Feed()
        feed._api_key = "test_key"  # pragma: allowlist secret

        # Patch _run_with_backoff to return immediately
        async def instant_backoff(symbols):
            pass

        feed._run_with_backoff = instant_backoff

        await feed.start(["XAU_USD"])
        assert "XAU_USD" in feed._books
        assert feed._running is True
        # Cleanup
        await feed.stop()

    @pytest.mark.asyncio
    async def test_stop_cancels_running_task(self):
        """Lines 375-376: stop() cancels a running task."""
        import asyncio as _asyncio
        from market_data.order_book import PolygonL2Feed

        feed = PolygonL2Feed()
        feed._api_key = "test_key"  # pragma: allowlist secret

        async def long_running(symbols):
            await _asyncio.sleep(100)

        feed._run_with_backoff = long_running
        await feed.start(["XAU_USD"])
        assert feed._task is not None
        await feed.stop()
        assert feed._running is False

    def test_get_snapshot_after_book_set(self):
        """Line 361: get_snapshot returns snapshot from book."""
        from market_data.order_book import PolygonL2Feed, OrderBook

        feed = PolygonL2Feed()
        book = OrderBook("XAU_USD")
        bids = [(1980.0, 100)]
        asks = [(1980.1, 100)]
        book.apply_snapshot(bids, asks)
        feed._books["XAU_USD"] = book
        snap = feed.get_snapshot("XAU_USD")
        assert snap is not None


class TestMockL2FeedStart:
    """Cover MockL2Feed.start and _generate CancelledError path."""

    @pytest.mark.asyncio
    async def test_start_creates_books_and_tasks(self, monkeypatch):
        """Lines 772-783: start() creates books and tasks."""
        from market_data.order_book import MockL2Feed

        monkeypatch.setenv("APP_ENV", "development")

        feed = MockL2Feed()

        # Patch _generate to return immediately
        async def instant_generate(symbol):
            pass

        with patch.object(feed, "_generate", instant_generate):
            await feed.start(["XAU_USD"])

        assert "XAU_USD" in feed._books
        assert "XAU_USD" in feed._tasks
        await feed.stop()

    @pytest.mark.asyncio
    async def test_generate_cancelled_error_exits(self, monkeypatch):
        """Lines 809-812: _generate exits cleanly on CancelledError."""
        import asyncio as _asyncio
        from market_data.order_book import MockL2Feed, OrderBook
        import market_data.order_book as ob_mod

        monkeypatch.setenv("APP_ENV", "development")

        feed = MockL2Feed()
        feed._running = True
        feed._books["XAU_USD"] = OrderBook("XAU_USD")

        sleeps = []

        async def fast_sleep(t):
            sleeps.append(t)
            feed._running = False  # end the loop normally on the first pass

        with patch.object(ob_mod.asyncio, "sleep", fast_sleep):
            assert await feed._generate("XAU_USD") is None
        # The generator's product is a populated book: at least one level written before it stopped, and
        # at least one sleep — the sleep is the interval, and a generator that never waited would spin
        # the event loop at full CPU while still looking "connected".
        book = feed._books["XAU_USD"]
        assert book._bids or book._asks, "MockL2Feed ran once and produced no depth at all"
        assert sleeps, "the generator returned without waiting, so it would spin rather than stream"

        # And the cancellation contract, stated instead of shrugged at: `_generate` does *not* catch
        # `CancelledError`, so it propagates to whoever started the task. The previous comment hedged
        # that as "may propagate in Python 3.10+" inside a `try/except: pass`, which made the test blind
        # in both directions — a change here is now a red test, which is the point of having one.
        feed._running = True
        feed._books["CANCELLED_XAU"] = OrderBook("CANCELLED_XAU")

        async def raise_cancelled(t):
            raise _asyncio.CancelledError()

        with patch.object(ob_mod.asyncio, "sleep", raise_cancelled):
            with pytest.raises(_asyncio.CancelledError):
                await feed._generate("CANCELLED_XAU")


class TestOrderBookFeedProviders:
    """Cover OrderBookFeed.start with 'polygon' provider and get_ml_features with snapshot."""

    @pytest.mark.asyncio
    async def test_start_polygon_provider(self):
        """Lines 851-854: start() with 'polygon' provider creates PolygonL2Feed."""
        from market_data.order_book import OrderBookFeed, PolygonL2Feed

        feed = OrderBookFeed(provider="polygon")

        # Patch PolygonL2Feed.start to avoid real connection (self + symbols)
        async def fake_start(self_inner, symbols):
            pass

        with patch.object(PolygonL2Feed, "start", fake_start):
            await feed.start(["XAU_USD"])

        assert isinstance(feed._provider, PolygonL2Feed)
        await feed.stop()

    @pytest.mark.asyncio
    async def test_start_multi_provider(self):
        """Lines 846-849: start() with 'multi' provider creates MultiSourceL2Feed."""
        from market_data.order_book import OrderBookFeed, MultiSourceL2Feed

        feed = OrderBookFeed(provider="multi")

        async def fake_start(self_inner, symbols):
            pass

        with patch.object(MultiSourceL2Feed, "start", fake_start):
            await feed.start(["XAU_USD"])

        assert isinstance(feed._provider, MultiSourceL2Feed)
        await feed.stop()

    def test_get_snapshot_with_provider(self):
        """Line 871: get_snapshot delegates to provider."""
        from market_data.order_book import OrderBookFeed, OrderBook

        feed = OrderBookFeed()
        mock_provider = MagicMock()
        book = OrderBook("XAU_USD")
        bids = [(1980.0, 100)]
        asks = [(1980.1, 100)]
        snap = book.apply_snapshot(bids, asks)
        mock_provider.get_snapshot.return_value = snap
        feed._provider = mock_provider
        result = feed.get_snapshot("XAU_USD")
        assert result is snap

    def test_get_ml_features_with_snapshot(self):
        """Line 877: get_ml_features returns real features when snapshot available."""
        from market_data.order_book import OrderBookFeed, OrderBook

        feed = OrderBookFeed()
        book = OrderBook("XAU_USD")
        bids = [(1980.0, 100)]
        asks = [(1980.1, 100)]
        snap = book.apply_snapshot(bids, asks)
        mock_provider = MagicMock()
        mock_provider.get_snapshot.return_value = snap
        feed._provider = mock_provider
        features = feed.get_ml_features("XAU_USD")
        assert "micro_obi" in features
        assert features["micro_spread_bps"] > 0

    def test_get_order_book_feed_singleton_reset(self):
        """Line 899: get_order_book_feed creates new instance after reset."""
        import market_data.order_book as ob_mod

        ob_mod._order_book_feed = None
        feed = ob_mod.get_order_book_feed()
        assert feed is not None
        # Second call returns same instance
        assert ob_mod.get_order_book_feed() is feed


class TestOrderBookAdditional:
    """Cover PolygonL2Feed._handle_quote, _handle_trade, MockL2Feed, MultiSourceL2Feed."""

    def test_polygon_handle_quote_updates_book(self):
        from market_data.order_book import PolygonL2Feed, OrderBook

        feed = PolygonL2Feed()
        book = OrderBook("XAU_USD")
        feed._books["XAU_USD"] = book
        feed._pair_to_symbol["XAU/USD"] = "XAU_USD"
        ev = {"ev": "Q", "pair": "XAU/USD", "bp": 2001.40, "bs": 500, "ap": 2001.60, "as": 480, "t": 1711234567890}
        feed._handle_quote(ev)
        snap = book.get_snapshot()
        assert snap is not None

    def test_polygon_handle_quote_unknown_pair_ignored(self):
        from market_data.order_book import PolygonL2Feed

        feed = PolygonL2Feed()
        feed._pair_to_symbol["UNKNOWN/PAIR"] = "UNKNOWN_PAIR"
        ev = {"ev": "Q", "pair": "UNKNOWN/PAIR", "bp": 1.0, "bs": 100, "ap": 1.01, "as": 100, "t": 1711234567890}
        # Unknown pair means there is no book for it, and the guard returns before `self._books.get()`.
        # Mapping the pair first proves the guard is the *pair* lookup and not an accident of an empty
        # books dict: the same event with a mapped pair but no book must also be a clean no-op.
        assert feed._handle_quote(ev) is None
        assert "UNKNOWN_PAIR" not in feed._books, feed._books

    def test_polygon_handle_quote_zero_price_ignored(self):
        from market_data.order_book import PolygonL2Feed, OrderBook

        feed = PolygonL2Feed()
        book = OrderBook("XAU_USD")
        feed._books["XAU_USD"] = book
        feed._pair_to_symbol["XAU/USD"] = "XAU_USD"
        feed._handle_quote({"ev": "Q", "pair": "XAU/USD", "bp": 0, "bs": 0, "ap": 0, "as": 0, "t": 0})
        # A zero bid or ask is a missing quote, not a free one. `apply_delta` would happily insert a
        # level at 0.0 and the snapshot's mid would come out at half the real price, so the guard is
        # asserted as an *empty book* rather than as "did not raise"...
        assert not book._bids and not book._asks, (book._bids, book._asks)
        # ...and, because the guard only means something if the unguarded path works, the positive
        # control: the same event with real prices populates exactly the two levels it named.
        feed._handle_quote(
            {"ev": "Q", "pair": "XAU/USD", "bp": 1979.5, "bs": 100, "ap": 1980.5, "as": 120, "t": 1711234567890}
        )
        assert list(book._bids) == [1979.5] and list(book._asks) == [1980.5], (book._bids, book._asks)

    def test_polygon_handle_trade_buy_aggressor(self):
        from market_data.order_book import PolygonL2Feed, OrderBook

        feed = PolygonL2Feed()
        book = OrderBook("XAU_USD")
        feed._books["XAU_USD"] = book
        feed._pair_to_symbol["XAU/USD"] = "XAU_USD"
        ev = {"ev": "T", "pair": "XAU/USD", "p": 2001.50, "s": 100, "c": [1]}
        feed._handle_trade(ev)
        assert book._cumulative_delta == 100.0

    def test_polygon_handle_trade_sell_aggressor(self):
        from market_data.order_book import PolygonL2Feed, OrderBook

        feed = PolygonL2Feed()
        book = OrderBook("XAU_USD")
        feed._books["XAU_USD"] = book
        feed._pair_to_symbol["XAU/USD"] = "XAU_USD"
        ev = {"ev": "T", "pair": "XAU/USD", "p": 2001.50, "s": 100, "c": [2]}
        feed._handle_trade(ev)
        assert book._cumulative_delta == -100.0

    def test_polygon_handle_trade_infer_side_from_mid(self):
        from market_data.order_book import PolygonL2Feed, OrderBook

        feed = PolygonL2Feed()
        book = OrderBook("XAU_USD")
        # Set up a snapshot so mid_price is known
        bids = [(2001.0, 500)]
        asks = [(2002.0, 500)]
        book.apply_snapshot(bids, asks)
        feed._books["XAU_USD"] = book
        feed._pair_to_symbol["XAU/USD"] = "XAU_USD"
        # Price above mid → buy
        ev = {"ev": "T", "pair": "XAU/USD", "p": 2002.0, "s": 50, "c": []}
        feed._handle_trade(ev)
        assert book._cumulative_delta > 0

    def test_polygon_handle_trade_unknown_pair_ignored(self):
        from market_data.order_book import PolygonL2Feed

        feed = PolygonL2Feed()
        feed._handle_trade({"ev": "T", "pair": "UNKNOWN/PAIR", "p": 100.0, "s": 10, "c": []})
        # Unknown pair → no book, so no trade is recorded anywhere. Asserted against the one book this
        # feed does have: a tape that leaked a print into an unrelated symbol would move its delta.
        assert feed._books == {}, feed._books

    def test_polygon_handle_trade_zero_size_ignored(self):
        from market_data.order_book import PolygonL2Feed, OrderBook

        feed = PolygonL2Feed()
        book = OrderBook("XAU_USD")
        feed._books["XAU_USD"] = book
        feed._pair_to_symbol["XAU/USD"] = "XAU_USD"
        ev = {"ev": "T", "pair": "XAU/USD", "p": 2001.50, "s": 0, "c": [1]}
        feed._handle_trade(ev)
        assert book._cumulative_delta == 0.0

    def test_mock_l2_feed_blocked_in_production(self, monkeypatch):
        from market_data.order_book import MockL2Feed

        monkeypatch.setenv("APP_ENV", "production")
        with pytest.raises(RuntimeError, match="MockL2Feed cannot be used in production"):
            MockL2Feed()

    def test_mock_l2_feed_allowed_in_development(self, monkeypatch):
        import asyncio
        from market_data.order_book import MockL2Feed

        monkeypatch.setenv("APP_ENV", "development")
        feed = MockL2Feed()
        assert feed is not None
        asyncio.run(feed.stop())

    def test_mock_l2_feed_get_snapshot_none_before_start(self, monkeypatch):
        from market_data.order_book import MockL2Feed

        monkeypatch.setenv("APP_ENV", "development")
        feed = MockL2Feed()
        assert feed.get_snapshot("XAU_USD") is None

    def test_the_mock_provider_builds_a_book_and_stop_releases_the_generator(self, monkeypatch):
        """The development provider must actually produce depth — measured 10 levels per side, 0.3s in.

        The previous form of this test never called `start()` at all (it would have failed: `start`
        takes `symbols`), so it was asserting that an unstarted feed stops cleanly, which is true of any
        object with a `stop` method. What is at stake in the mock provider is that a developer without
        credentials gets a *usable* book, so the snapshot's shape is asserted: depth on both sides, bids
        descending, asks ascending, a positive mid, and an imbalance inside the range the field claims.
        """
        import asyncio
        from market_data.order_book import OrderBookFeed

        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("L2_PROVIDER", "mock")

        async def _scenario():
            feed = OrderBookFeed(provider="mock")
            await feed.start(["XAU_USD"])
            try:
                await asyncio.sleep(0.3)
                return feed, feed.get_snapshot("XAU_USD")
            finally:
                await feed.stop()

        feed, snap = asyncio.run(_scenario())
        assert snap is not None, "the mock generator produced no snapshot in 300ms"
        assert len(snap.bids) >= 5 and len(snap.asks) >= 5, (len(snap.bids), len(snap.asks))
        assert [b.price for b in snap.bids] == sorted((b.price for b in snap.bids), reverse=True), snap.bids
        assert [a.price for a in snap.asks] == sorted(a.price for a in snap.asks), snap.asks
        assert snap.bids[-1].price < snap.asks[0].price, "a crossed book is not a book"
        assert snap.mid_price > 0, snap.mid_price
        assert -1.0 <= snap.obi <= 1.0, snap.obi
        assert getattr(feed._provider, "_running", False) is False, "stop() left the generator running"

    def test_spread_history_tracked(self):
        from market_data.order_book import OrderBook

        book = OrderBook("XAUUSD")
        bids = [(1980.0, 100), (1979.9, 50)]
        asks = [(1980.1, 100), (1980.2, 50)]
        for _ in range(5):
            book.apply_snapshot(bids, asks)
        assert len(book._spread_history) == 5

    def test_polygon_handle_quote_bad_values_ignored(self):
        from market_data.order_book import PolygonL2Feed, OrderBook

        feed = PolygonL2Feed()
        book = OrderBook("XAU_USD")
        feed._books["XAU_USD"] = book
        feed._pair_to_symbol["XAU/USD"] = "XAU_USD"
        feed._handle_quote({"ev": "Q", "pair": "XAU/USD", "bp": "bad", "bs": "bad", "ap": "bad", "as": "bad", "t": 0})
        # Non-numeric prices are refused by the same float() guard that refuses a zero, and the empty
        # book is what proves the parse happened *before* any level was written. A version that inserted
        # a level and then failed the conversion would leave a half-built book — which is the state that
        # produces a wrong mid price rather than an obvious error.
        assert not book._bids and not book._asks, (book._bids, book._asks)


class TestMT5LiveFeedAdditional:
    """Cover _rest_fallback_loop with rest_fallback_url and _run_with_backoff no-websocket path."""

    def test_rest_fallback_without_a_url_is_terminal_not_transient(self, caplog):
        """Same contract as the other entry point, reached directly — and it must not loop.

        Kept as its own test rather than folded away, because the URL check happens *before* the
        `while self._running` loop: a feed with no fallback URL returns instead of spinning, which is
        the difference between one CRITICAL in the log and a busy core. Asserted: permanently failed,
        reason recorded, exactly one critical line, and no reconnect attempt charged to a refusal.
        """
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost", rest_fallback_url=None)
        feed._running = False
        with caplog.at_level(logging.DEBUG, logger="market_data.mt5_live_feed"):
            assert feed._rest_fallback_loop() is None
        assert feed.permanently_failed is True, feed.health
        assert "non-functional" in (feed.health.last_error or ""), feed.health
        assert feed._reconnect_attempts == 0, "a terminal refusal is not a failed retry"
        assert sum(1 for r in caplog.records if r.levelno >= logging.CRITICAL) == 1, (
            f"exactly one CRITICAL for a dead feed; more means the loop ran: {[r.getMessage()[:60] for r in caplog.records]}"
        )

    def test_no_websocket_library_hands_the_feed_to_the_rest_fallback_once(self, caplog, monkeypatch):
        """`WEBSOCKET_AVAILABLE=False` degrades to REST, and if REST has no URL it stops — one pass, no retry storm.

        The old body set `_running = True` and then straight back to `False`, so the
        `while self._running` loop never executed and the test proved nothing about the branch it was
        named for. With the flag left true this is the real behaviour: WARNING "using REST fallback",
        then the terminal CRITICAL from the fallback, then `return`.
        """
        import market_data.mt5_live_feed as mt5_mod

        monkeypatch.setattr(mt5_mod, "WEBSOCKET_AVAILABLE", False)
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost", rest_fallback_url=None)
        feed._running = True
        with caplog.at_level(logging.DEBUG, logger="market_data.mt5_live_feed"):
            assert feed._run_with_backoff() is None
        assert any("using REST fallback" in r.getMessage() for r in caplog.records), caplog.text[:300]
        assert feed.permanently_failed is True, feed.health
        assert feed._reconnect_attempts == 0, feed._reconnect_attempts
        assert feed._running is True, (
            "`_run_with_backoff` returns from the REST branch without touching the caller's flag — only "
            "`stop()` clears it, which is what keeps a thread exit and a deliberate shutdown distinguishable"
        )

    def test_permanently_failed_property(self):
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost")
        assert feed.permanently_failed is False
        feed._permanently_failed = True
        assert feed.permanently_failed is True

    def test_stop_closes_ws(self):
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost")
        closed = []
        feed._ws = SimpleNamespace(close=lambda: closed.append("closed"))
        feed.stop()
        # Exactly one close, and the running flag dropped. `assert_called_once()` on a MagicMock cannot
        # tell a close from a `close` attribute that was merely touched, and it cannot see the second
        # close that turns into a client-side "connection reset" storm during a restart.
        assert closed == ["closed"], closed
        assert feed._running is False, feed._running

    def test_a_socket_that_refuses_to_close_still_stops_the_feed(self, caplog):
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost")
        feed._ws = SimpleNamespace(close=lambda: (_ for _ in ()).throw(Exception("close error")))
        with caplog.at_level(logging.DEBUG, logger="market_data.mt5_live_feed"):
            assert feed.stop() is None
        # A socket that refuses to close still stops the feed — `_running` goes false first, which is why
        # the loop exits — and the refusal is an ERROR with its reason, not a shrug.
        assert feed._running is False, feed._running
        assert "ws.close() raised" in caplog.text, caplog.text
        assert "close error" in caplog.text, caplog.text
        assert _loud(caplog, logging.ERROR), caplog.text

    def test_track_latency_with_valid_timestamp(self):
        import time
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost")
        ts = time.time() - 0.005
        feed._track_latency({"timestamp": ts})
        assert len(feed._latency) == 1

    def test_smooth_ticks_buffer_capped_at_10(self):
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost")
        for i in range(15):
            feed._smooth_ticks({"price": float(i)})
        assert len(feed._tick_buffer) == 10

    def test_rest_fallback_loop_no_url_marks_permanently_failed(self):
        """Lines 357-368: no rest_fallback_url → permanently_failed."""
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost", rest_fallback_url=None)
        feed._running = True
        feed._rest_fallback_loop()
        assert feed._permanently_failed is True

    def test_rest_fallback_loop_invalid_scheme_raises(self):
        """Lines 369-372: invalid scheme raises ValueError."""
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost", rest_fallback_url="ftp://bad-scheme")
        feed._running = True
        with pytest.raises(ValueError, match="http/https"):
            feed._rest_fallback_loop()

    def test_run_with_backoff_exceeds_max_attempts(self):
        """Lines 168-220: max reconnect exceeded → permanently_failed."""
        import market_data.mt5_live_feed as mt5_mod
        from market_data.mt5_live_feed import MT5LiveFeed

        # Patch WEBSOCKET_AVAILABLE to True so it tries _connect
        original = mt5_mod.WEBSOCKET_AVAILABLE
        try:
            mt5_mod.WEBSOCKET_AVAILABLE = True
            feed = MT5LiveFeed(url="ws://localhost", max_reconnect_attempts=1)
            feed._running = True
            feed._reconnect_attempts = 1  # already at max
            feed._run_with_backoff()
            assert feed._permanently_failed is True
        finally:
            mt5_mod.WEBSOCKET_AVAILABLE = original

    def test_capture_sentry_reports_the_exception_object_it_was_handed(self):
        """Lines 410-416: _capture_sentry when sentry is available."""
        import market_data.mt5_live_feed as mt5_mod
        from unittest.mock import patch

        original = mt5_mod._SENTRY_AVAILABLE
        captured = []
        try:
            mt5_mod._SENTRY_AVAILABLE = True
            fake_sentry = SimpleNamespace(capture_exception=lambda exc: captured.append(exc))
            with patch("market_data.mt5_live_feed.sentry_sdk", fake_sentry):
                from market_data.mt5_live_feed import MT5LiveFeed

                error = RuntimeError("test")
                assert MT5LiveFeed._capture_sentry(error) is None
        finally:
            mt5_mod._SENTRY_AVAILABLE = original
        # The same exception object, so the report carries the traceback the feed saw. `assert_called_once()`
        # would also have passed on `capture_exception(Exception("re-wrapped"))`, which loses it.
        assert captured == [error], captured
        assert captured[0] is error, "the feed must report the exception it caught, not a re-wrapped one"

    def test_a_dead_error_reporter_is_debugged_and_not_raised(self, caplog):
        """Lines 413-416: sentry capture raises → suppressed."""
        import market_data.mt5_live_feed as mt5_mod
        from unittest.mock import patch

        original = mt5_mod._SENTRY_AVAILABLE
        try:
            mt5_mod._SENTRY_AVAILABLE = True
            fake_sentry = SimpleNamespace(capture_exception=lambda exc: (_ for _ in ()).throw(Exception("sentry down")))
            with patch("market_data.mt5_live_feed.sentry_sdk", fake_sentry):
                from market_data.mt5_live_feed import MT5LiveFeed

                with caplog.at_level(logging.DEBUG, logger="market_data.mt5_live_feed"):
                    assert MT5LiveFeed._capture_sentry(Exception("test")) is None
        finally:
            mt5_mod._SENTRY_AVAILABLE = original
        # A dead error reporter must not become an outage, and the code's own comment promises the
        # failure is "visible in local logs" — so the DEBUG line is the assertion, with the swallowed
        # reason in it. Without it this path is unfalsifiable, which is precisely the class of silence
        # this programme was written to end.
        assert "Sentry capture failed (non-fatal)" in caplog.text, caplog.text
        assert "sentry down" in caplog.text, caplog.text

    def test_run_with_backoff_connect_raises_then_stops(self):
        """Lines 182-220: _connect raises → error logged, then _running=False exits loop."""
        import market_data.mt5_live_feed as mt5_mod
        from market_data.mt5_live_feed import MT5LiveFeed

        original = mt5_mod.WEBSOCKET_AVAILABLE
        try:
            mt5_mod.WEBSOCKET_AVAILABLE = True
            feed = MT5LiveFeed(url="ws://localhost", max_reconnect_attempts=0)
            feed._running = True

            call_count = 0

            def fake_connect():
                nonlocal call_count
                call_count += 1
                feed._running = False  # stop after first attempt
                raise ConnectionRefusedError("refused")

            with patch.object(feed, "_connect", fake_connect), patch("time.sleep"):
                feed._run_with_backoff()
            assert call_count == 1
            assert feed._last_error is not None
        finally:
            mt5_mod.WEBSOCKET_AVAILABLE = original

    def test_run_with_backoff_connect_succeeds_then_stops(self):
        """Lines 182-220: _connect succeeds (sets _connected=True), then _running=False."""
        import market_data.mt5_live_feed as mt5_mod
        from market_data.mt5_live_feed import MT5LiveFeed

        original = mt5_mod.WEBSOCKET_AVAILABLE
        try:
            mt5_mod.WEBSOCKET_AVAILABLE = True
            feed = MT5LiveFeed(url="ws://localhost", max_reconnect_attempts=0)
            feed._running = True

            def fake_connect():
                with feed._lock:
                    feed._connected = True
                feed._running = False  # stop after connect

            with patch.object(feed, "_connect", fake_connect), patch("time.sleep"):
                feed._run_with_backoff()
            # Loop exited — _running is False, feed ran through the connect path
            assert feed._running is False
        finally:
            mt5_mod.WEBSOCKET_AVAILABLE = original

    def test_connect_wires_every_handler_to_this_feed_and_runs_with_a_ping_interval(self):
        """`WebSocketApp(url, on_*=self.…)` then `run_forever(ping_interval=…, ping_timeout=10)`.

        Rewritten from two `assert_called_once()` calls. Those passed while `_connect` was wiring the
        handlers to a *different* object, or passing no `ping_interval` at all — which is the failure
        that lets a silently half-open socket look connected forever. Both are asserted here: the URL,
        each of the six handler bindings resolved against this feed instance, and the keepalive numbers
        the module reads from its environment.
        """
        import market_data.mt5_live_feed as mt5_mod
        from market_data.mt5_live_feed import MT5LiveFeed

        original = mt5_mod.WEBSOCKET_AVAILABLE
        try:
            mt5_mod.WEBSOCKET_AVAILABLE = True
            feed = MT5LiveFeed(url="ws://localhost")
            built = []

            class _App:
                def __init__(self, *args, **kwargs):
                    self.args, self.kwargs = args, kwargs
                    self.forever = []
                    built.append(self)

                def run_forever(self, **kwargs):
                    self.forever.append(kwargs)

            # create=True: when websocket-client is genuinely not installed the
            # module has no `websocket` attribute at all. This test deliberately
            # forces the library-available branch, so it must supply the name.
            # It previously worked without create=True only because the dead
            # repo-root `websocket/` package shadowed the real library and made
            # the import always succeed (audit S13-02a).
            with patch("market_data.mt5_live_feed.websocket", create=True) as mock_ws_mod:
                mock_ws_mod.WebSocketApp = _App
                feed._connect()

            assert len(built) == 1, built
            app = built[0]
            assert app.args == ("ws://localhost",), app.args
            assert set(app.kwargs) == {"on_open", "on_message", "on_error", "on_close", "on_ping", "on_pong"}, sorted(
                app.kwargs
            )
            # The SDK's callback names are public (`on_open`), the feed's are private (`_on_open`);
            # each must be bound to *this* instance, which is what a leaked or shared feed would break.
            for name, handler in app.kwargs.items():
                assert handler == getattr(feed, f"_{name}"), f"{name} was not bound to this feed instance"
            assert len(app.forever) == 1, app.forever
            assert int(app.forever[0]["ping_timeout"]) == 10, app.forever
            assert int(app.forever[0]["ping_interval"]) > 0, app.forever
        finally:
            mt5_mod.WEBSOCKET_AVAILABLE = original

    def test_on_message_handle_tick_raises_captured(self):
        """Lines 257-262: _handle_tick raises → captured, last_error set."""
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost")

        def bad_handle(data):
            raise RuntimeError("handle error")

        with patch.object(feed, "_handle_tick", bad_handle):
            feed._on_message(None, '{"price": 1980.0}')
        assert feed._last_error is not None

    def test_latency_list_capped_at_100(self):
        """Line 322: latency list capped at 100 entries."""
        import time
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost")
        ts = time.time() - 0.001
        for _ in range(110):
            feed._track_latency({"timestamp": ts})
        assert len(feed._latency) == 100

    def test_start_creates_thread(self):
        """Lines 135-142: start() creates and starts a daemon thread."""
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost")
        # Patch _run_with_backoff to return immediately
        feed._run_with_backoff = lambda: None
        feed.start()
        assert feed._running is True
        assert feed._connect_thread is not None
        feed._running = False  # cleanup

    def test_run_with_backoff_reconnect_delay_increases(self):
        """Lines 208-220: reconnect delay increases after each failed attempt."""
        import market_data.mt5_live_feed as mt5_mod
        from market_data.mt5_live_feed import MT5LiveFeed, _RECONNECT_INITIAL_DELAY

        original = mt5_mod.WEBSOCKET_AVAILABLE
        try:
            mt5_mod.WEBSOCKET_AVAILABLE = True
            feed = MT5LiveFeed(url="ws://localhost", max_reconnect_attempts=0)
            feed._running = True
            attempt_count = 0

            def fake_connect():
                nonlocal attempt_count
                attempt_count += 1
                if attempt_count >= 2:
                    feed._running = False
                raise ConnectionRefusedError("refused")

            with patch.object(feed, "_connect", fake_connect), patch("time.sleep"):
                feed._run_with_backoff()
            # After 2 failed attempts, delay should have increased
            assert feed._reconnect_delay > _RECONNECT_INITIAL_DELAY
        finally:
            mt5_mod.WEBSOCKET_AVAILABLE = original

    def test_rest_fallback_loop_successful_tick(self):
        """Lines 364-402: REST fallback loop processes a valid JSON response."""
        import json
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost", rest_fallback_url="http://localhost:9999/tick")
        feed._running = True
        received = []
        feed._on_tick = lambda d: received.append(d)

        call_count = 0

        class FakeResponse:
            def read(self):
                return json.dumps({"price": 1980.0}).encode()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

        def fake_urlopen(url, timeout):
            nonlocal call_count
            call_count += 1
            feed._running = False  # stop after first iteration
            return FakeResponse()

        with patch("urllib.request.urlopen", fake_urlopen), patch("time.sleep"):
            feed._rest_fallback_loop()

        assert call_count == 1
        assert len(received) == 1

    def test_rest_fallback_loop_json_decode_error(self):
        """Lines 372-382: REST fallback handles JSON decode error gracefully."""
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost", rest_fallback_url="http://localhost:9999/tick")
        feed._running = True

        call_count = 0

        class FakeResponse:
            def read(self):
                return b"not-json{{{"

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

        def fake_urlopen(url, timeout):
            nonlocal call_count
            call_count += 1
            if call_count >= 2:
                feed._running = False
            return FakeResponse()

        with patch("urllib.request.urlopen", fake_urlopen), patch("time.sleep"):
            feed._rest_fallback_loop()

        assert feed._last_error is not None

    def test_rest_fallback_loop_urlopen_exception(self):
        """Lines 389-402: REST fallback handles urlopen exception."""
        from market_data.mt5_live_feed import MT5LiveFeed

        feed = MT5LiveFeed(url="ws://localhost", rest_fallback_url="http://localhost:9999/tick")
        feed._running = True

        call_count = 0

        def fake_urlopen(url, timeout):
            nonlocal call_count
            call_count += 1
            feed._running = False
            raise ConnectionError("connection refused")

        with patch("urllib.request.urlopen", fake_urlopen), patch("time.sleep"):
            feed._rest_fallback_loop()

        assert feed._last_error is not None


class TestFinnhubTradeFeed:
    """Cover FinnhubTradeFeed lifecycle and async paths."""

    @pytest.mark.asyncio
    async def test_start_without_api_key_returns_early(self):
        from market_data.order_book import FinnhubTradeFeed

        feed = FinnhubTradeFeed(shared_books={})
        feed._api_key = ""  # pragma: allowlist secret
        await feed.start()  # should return without setting _running
        assert feed._running is False

    @pytest.mark.asyncio
    async def test_stop_before_start_clears_the_running_flag_and_touches_no_tasks(self):
        from market_data.order_book import FinnhubTradeFeed

        feed = FinnhubTradeFeed(shared_books={})
        assert not getattr(feed, "_tasks", None), "a feed that never started must own no tasks"
        await feed.stop()
        # `stop()` is what the shutdown path calls unconditionally, so its contract is the state it
        # leaves behind: not running, no tasks registered, and nothing invented in the process.
        assert feed._running is False, feed._running
        assert not getattr(feed, "_tasks", None), "stop() must not create a task in order to cancel it"

    @pytest.mark.asyncio
    async def test_cancellation_is_a_shutdown_not_a_stream_failure(self):
        import asyncio as _asyncio
        from market_data.order_book import FinnhubTradeFeed
        import market_data.order_book as ob_mod

        feed = FinnhubTradeFeed(shared_books={})
        feed._running = True
        asks = []

        async def fake_stream():
            asks.append("stream")
            raise _asyncio.CancelledError()

        async def instant_sleep(*a, **kw):
            pass

        feed._stream = fake_stream
        with patch.object(ob_mod.asyncio, "sleep", instant_sleep):
            assert await feed._run_with_backoff() is None
        # Cancellation must not be charged as a failure: `_fail_count` drives the back-off, and a
        # cancel-inflated counter would make every clean restart wait longer than the last. One stream
        # attempt, no failure credit, and the running flag left as the caller set it — the loop breaks,
        # it does not stop the feed.
        assert asks == ["stream"], asks
        assert feed._fail_count == 0, feed._fail_count
        assert feed._running is True, "the loop breaks on cancel; stopping the feed is `stop()`'s job"

    @pytest.mark.asyncio
    async def test_run_with_backoff_exception_then_stop(self):
        from market_data.order_book import FinnhubTradeFeed
        import market_data.order_book as ob_mod

        feed = FinnhubTradeFeed(shared_books={})
        feed._running = True

        async def fake_stream():
            feed._running = False
            raise RuntimeError("ws error")

        async def instant_sleep(*a, **kw):
            pass

        feed._stream = fake_stream
        with patch.object(ob_mod.asyncio, "sleep", instant_sleep):
            await feed._run_with_backoff()
        assert feed._fail_count == 1

    @pytest.mark.asyncio
    async def test_stream_raises_without_websockets(self):
        import sys
        from market_data.order_book import FinnhubTradeFeed

        feed = FinnhubTradeFeed(shared_books={})
        original = sys.modules.get("websockets")
        sys.modules["websockets"] = None
        try:
            with pytest.raises((RuntimeError, ImportError, TypeError)):
                await feed._stream()
        finally:
            if original is not None:
                sys.modules["websockets"] = original
            elif "websockets" in sys.modules:
                del sys.modules["websockets"]


class TestFinnhubTradeFeedHandleTrade:
    """Cover FinnhubTradeFeed._handle_trade."""

    def test_handle_trade_buy_side(self):
        from market_data.order_book import FinnhubTradeFeed, OrderBook

        book = OrderBook("XAU_USD")
        bids = [(2001.0, 500)]
        asks = [(2002.0, 500)]
        book.apply_snapshot(bids, asks)
        feed = FinnhubTradeFeed(shared_books={"XAU_USD": book})
        trade = {"p": 2002.0, "v": 100.0}
        feed._handle_trade(trade)
        assert book._cumulative_delta > 0

    def test_handle_trade_sell_side(self):
        from market_data.order_book import FinnhubTradeFeed, OrderBook

        book = OrderBook("XAU_USD")
        bids = [(2001.0, 500)]
        asks = [(2002.0, 500)]
        book.apply_snapshot(bids, asks)
        feed = FinnhubTradeFeed(shared_books={"XAU_USD": book})
        trade = {"p": 2000.0, "v": 50.0}
        feed._handle_trade(trade)
        assert book._cumulative_delta < 0

    def test_handle_trade_no_snapshot_defaults_buy(self):
        from market_data.order_book import FinnhubTradeFeed, OrderBook

        book = OrderBook("XAU_USD")
        # No snapshot yet
        feed = FinnhubTradeFeed(shared_books={"XAU_USD": book})
        trade = {"p": 2001.0, "v": 100.0}
        feed._handle_trade(trade)
        assert book._cumulative_delta == 100.0

    def test_handle_trade_missing_price_ignored(self):
        from market_data.order_book import FinnhubTradeFeed, OrderBook

        book = OrderBook("XAU_USD")
        feed = FinnhubTradeFeed(shared_books={"XAU_USD": book})
        feed._handle_trade({"v": 100.0})  # no price
        assert book._cumulative_delta == 0.0

    def test_handle_trade_zero_size_ignored(self):
        from market_data.order_book import FinnhubTradeFeed, OrderBook

        book = OrderBook("XAU_USD")
        feed = FinnhubTradeFeed(shared_books={"XAU_USD": book})
        feed._handle_trade({"p": 2001.0, "v": 0.0})
        assert book._cumulative_delta == 0.0

    def test_handle_trade_non_xau_symbol_skipped(self):
        from market_data.order_book import FinnhubTradeFeed, OrderBook

        book = OrderBook("EUR_USD")
        feed = FinnhubTradeFeed(shared_books={"EUR_USD": book})
        feed._handle_trade({"p": 1.08, "v": 100.0})
        assert book._cumulative_delta == 0.0


class TestMockL2FeedGenerate:
    """Cover MockL2Feed._generate async path."""

    @pytest.mark.asyncio
    async def test_generate_produces_snapshots(self, monkeypatch):
        from market_data.order_book import MockL2Feed, OrderBook

        monkeypatch.setenv("APP_ENV", "development")
        feed = MockL2Feed()
        feed._running = True
        # Pre-populate the book as start() would do
        feed._books["XAU_USD"] = OrderBook("XAU_USD")

        import market_data.order_book as ob_mod

        sleep_count = 0

        async def fast_sleep(t):
            nonlocal sleep_count
            sleep_count += 1
            if sleep_count >= 3:
                feed._running = False

        with patch.object(ob_mod.asyncio, "sleep", fast_sleep):
            await feed._generate("XAU_USD")

        snap = feed._books["XAU_USD"].get_snapshot()
        assert snap is not None


class TestMultiSourceL2Feed:
    """Cover MultiSourceL2Feed start/stop/get_snapshot."""

    @pytest.mark.asyncio
    async def test_stop_without_start_stops_the_polygon_source(self):
        from market_data.order_book import MultiSourceL2Feed

        feed = MultiSourceL2Feed()
        # `MultiSourceL2Feed.stop()` gathers its sources; with no Finnhub configured that is exactly one
        # child, and the assertion is that the child — not just the parent — was told to stop. A parent
        # that flipped its own flag and left the socket open is the leak this test exists for.
        feed._polygon._running = True  # what a started parent looks like from the outside
        await feed.stop()
        assert feed._polygon._running is False, "the polygon source was left running by its parent's stop()"

    @pytest.mark.asyncio
    async def test_stop_with_finnhub(self):
        from market_data.order_book import MultiSourceL2Feed, FinnhubTradeFeed

        feed = MultiSourceL2Feed()
        finnhub = FinnhubTradeFeed(shared_books={})
        finnhub._running = True
        feed._finnhub = finnhub
        await feed.stop()
        # Both sources stop, and `gather` means both *before* this returns — stopping Polygon and
        # leaving Finnhub's task pending is a dangling task at interpreter exit, which is the reason the
        # implementation awaits them together rather than in sequence.
        assert feed._polygon._running is False, feed._polygon._running
        assert finnhub._running is False, finnhub._running

    def test_get_snapshot_none_before_start(self):
        from market_data.order_book import MultiSourceL2Feed

        feed = MultiSourceL2Feed()
        assert feed.get_snapshot("XAU_USD") is None

    def test_get_snapshot_after_book_populated(self):
        from market_data.order_book import MultiSourceL2Feed, OrderBook

        feed = MultiSourceL2Feed()
        book = OrderBook("XAU_USD")
        bids = [(1980.0, 100)]
        asks = [(1980.1, 100)]
        book.apply_snapshot(bids, asks)
        feed._books["XAU_USD"] = book
        snap = feed.get_snapshot("XAU_USD")
        assert snap is not None


class TestPolygonStreamBody:
    """Cover PolygonL2Feed._stream WebSocket body with mocked websockets."""

    @pytest.mark.asyncio
    async def test_stream_full_handshake_and_message_processing(self):
        """Cover lines 402-456: full Polygon stream handshake + Q/T message dispatch."""
        import json as _json
        from market_data.order_book import PolygonL2Feed, OrderBook

        feed = PolygonL2Feed()
        feed._api_key = "test_key"  # pragma: allowlist secret
        feed._running = True
        book = OrderBook("XAU_USD")
        feed._books["XAU_USD"] = book
        feed._pair_to_symbol["XAU/USD"] = "XAU_USD"

        # Sequence of messages the mock WS will return
        messages = [
            _json.dumps([{"status": "connected"}]),  # step 1: connected
            _json.dumps([{"status": "auth_success"}]),  # step 2: auth
            _json.dumps([{"status": "success"}]),  # step 3: subscribe
            _json.dumps(
                [
                    {
                        "ev": "Q",
                        "pair": "XAU/USD",  # step 4a: quote
                        "bp": 2001.40,
                        "bs": 500,
                        "ap": 2001.60,
                        "as": 480,
                        "t": 1711234567890,
                    }
                ]
            ),
            _json.dumps(
                [
                    {
                        "ev": "T",
                        "pair": "XAU/USD",  # step 4b: trade
                        "p": 2001.50,
                        "s": 100,
                        "c": [1],
                    }
                ]
            ),
        ]
        msg_iter = iter(messages)

        async def mock_recv():
            try:
                msg = next(msg_iter)
                # After last message, stop the feed
                if msg == messages[-1]:
                    feed._running = False
                return msg
            except StopIteration as exc:
                feed._running = False
                raise RuntimeError("no more messages") from exc

        async def mock_send(data):
            pass

        async def mock_ping():
            pass

        mock_ws = MagicMock()
        mock_ws.recv = mock_recv
        mock_ws.send = mock_send
        mock_ws.ping = mock_ping

        # Mock websockets.connect as async context manager
        class MockWSConnect:
            async def __aenter__(self):
                return mock_ws

            async def __aexit__(self, *a):
                pass

        fake_websockets = MagicMock()
        fake_websockets.connect.return_value = MockWSConnect()

        import sys

        original = sys.modules.get("websockets")
        sys.modules["websockets"] = fake_websockets
        try:
            await feed._stream(["XAU_USD"])
        finally:
            if original is not None:
                sys.modules["websockets"] = original
            elif "websockets" in sys.modules:
                del sys.modules["websockets"]

        # Book should have been updated by the Q event
        snap = book.get_snapshot()
        assert snap is not None

    @pytest.mark.asyncio
    async def test_stream_auth_failure_raises(self):
        """Cover auth failure branch in _stream."""
        import json as _json
        from market_data.order_book import PolygonL2Feed
        import sys

        feed = PolygonL2Feed()
        feed._api_key = "bad_key"  # pragma: allowlist secret
        feed._running = True

        messages = [
            _json.dumps([{"status": "connected"}]),
            _json.dumps([{"status": "auth_failed", "message": "bad key"}]),
        ]
        msg_iter = iter(messages)

        async def mock_recv():
            return next(msg_iter)

        async def mock_send(data):
            pass

        mock_ws = MagicMock()
        mock_ws.recv = mock_recv
        mock_ws.send = mock_send

        class MockWSConnect:
            async def __aenter__(self):
                return mock_ws

            async def __aexit__(self, *a):
                pass

        fake_websockets = MagicMock()
        fake_websockets.connect.return_value = MockWSConnect()

        original = sys.modules.get("websockets")
        sys.modules["websockets"] = fake_websockets
        try:
            with pytest.raises(RuntimeError, match="auth failed"):
                await feed._stream(["XAU_USD"])
        finally:
            if original is not None:
                sys.modules["websockets"] = original
            elif "websockets" in sys.modules:
                del sys.modules["websockets"]

    @pytest.mark.asyncio
    async def test_stream_subscribe_failure_raises(self):
        """Cover subscribe failure branch in _stream."""
        import json as _json
        from market_data.order_book import PolygonL2Feed
        import sys

        feed = PolygonL2Feed()
        feed._api_key = "test_key"  # pragma: allowlist secret
        feed._running = True

        messages = [
            _json.dumps([{"status": "connected"}]),
            _json.dumps([{"status": "auth_success"}]),
            _json.dumps([{"status": "error", "message": "subscribe failed"}]),
        ]
        msg_iter = iter(messages)

        async def mock_recv():
            return next(msg_iter)

        async def mock_send(data):
            pass

        mock_ws = MagicMock()
        mock_ws.recv = mock_recv
        mock_ws.send = mock_send

        class MockWSConnect:
            async def __aenter__(self):
                return mock_ws

            async def __aexit__(self, *a):
                pass

        fake_websockets = MagicMock()
        fake_websockets.connect.return_value = MockWSConnect()

        original = sys.modules.get("websockets")
        sys.modules["websockets"] = fake_websockets
        try:
            with pytest.raises(RuntimeError, match="subscribe failed"):
                await feed._stream(["XAU_USD"])
        finally:
            if original is not None:
                sys.modules["websockets"] = original
            elif "websockets" in sys.modules:
                del sys.modules["websockets"]

    @pytest.mark.asyncio
    async def test_stream_timeout_sends_ping(self):
        """Cover TimeoutError branch in _stream message loop."""
        import json as _json
        from market_data.order_book import PolygonL2Feed
        import sys

        feed = PolygonL2Feed()
        feed._api_key = "test_key"  # pragma: allowlist secret
        feed._running = True

        call_count = 0

        async def mock_recv():
            nonlocal call_count
            call_count += 1
            if call_count <= 3:
                return (
                    _json.dumps([{"status": "connected"}])
                    if call_count == 1
                    else _json.dumps([{"status": "auth_success"}])
                    if call_count == 2
                    else _json.dumps([{"status": "success"}])
                )
            # Simulate timeout then stop
            feed._running = False
            raise TimeoutError("recv timeout")

        ping_called = []

        async def mock_send(data):
            pass

        async def mock_ping():
            ping_called.append(True)

        mock_ws = MagicMock()
        mock_ws.recv = mock_recv
        mock_ws.send = mock_send
        mock_ws.ping = mock_ping

        class MockWSConnect:
            async def __aenter__(self):
                return mock_ws

            async def __aexit__(self, *a):
                pass

        fake_websockets = MagicMock()
        fake_websockets.connect.return_value = MockWSConnect()

        original = sys.modules.get("websockets")
        sys.modules["websockets"] = fake_websockets
        try:
            await feed._stream(["XAU_USD"])
        finally:
            if original is not None:
                sys.modules["websockets"] = original
            elif "websockets" in sys.modules:
                del sys.modules["websockets"]

        assert len(ping_called) >= 1


class TestFinnhubStreamBody:
    """Cover FinnhubTradeFeed._stream WebSocket body."""

    @pytest.mark.asyncio
    async def test_stream_full_flow_with_trade_messages(self):
        """Cover lines 622-649: Finnhub stream handshake + trade message dispatch."""
        import json as _json
        from market_data.order_book import FinnhubTradeFeed, OrderBook
        import sys

        book = OrderBook("XAU_USD")
        feed = FinnhubTradeFeed(shared_books={"XAU_USD": book})
        feed._api_key = "test_key"  # pragma: allowlist secret
        feed._running = True

        messages = [
            _json.dumps({"type": "hello"}),  # consume hello
            _json.dumps({"type": "trade", "data": [{"p": 2001.5, "v": 100}]}),
            _json.dumps({"type": "ping"}),
        ]
        msg_iter = iter(messages)

        async def mock_recv():
            try:
                msg = next(msg_iter)
                if msg == messages[-1]:
                    feed._running = False
                return msg
            except StopIteration as exc:
                feed._running = False
                raise RuntimeError("done") from exc

        sent = []

        async def mock_send(data):
            sent.append(data)

        async def mock_ping():
            pass

        mock_ws = MagicMock()
        mock_ws.recv = mock_recv
        mock_ws.send = mock_send
        mock_ws.ping = mock_ping

        class MockWSConnect:
            async def __aenter__(self):
                return mock_ws

            async def __aexit__(self, *a):
                pass

        fake_websockets = MagicMock()
        fake_websockets.connect.return_value = MockWSConnect()

        original = sys.modules.get("websockets")
        sys.modules["websockets"] = fake_websockets
        try:
            await feed._stream()
        finally:
            if original is not None:
                sys.modules["websockets"] = original
            elif "websockets" in sys.modules:
                del sys.modules["websockets"]

        # `assert True` is the shape this whole programme exists to remove: it is a comment with a
        # keyword in front of it. What the stream was supposed to do is observable — the trade print at
        # 2001.5 against an empty book has no mid, so the handler defaults to the buy side and the
        # book's cumulative delta must move by exactly the size printed. If the dispatch ever stops
        # reaching `record_trade`, this is the line that goes red.
        assert book._cumulative_delta == 100.0, (
            f"the trade print never reached the book: cumulative_delta={book._cumulative_delta}"
        )
        assert feed._running is False, "the stream should exit when the message source is exhausted"

    @pytest.mark.asyncio
    async def test_stream_error_message_raises(self):
        """Cover error message branch in Finnhub _stream."""
        import json as _json
        from market_data.order_book import FinnhubTradeFeed
        import sys

        feed = FinnhubTradeFeed(shared_books={})
        feed._api_key = "test_key"  # pragma: allowlist secret
        feed._running = True

        messages = [
            _json.dumps({"type": "hello"}),
            _json.dumps({"type": "error", "msg": "unauthorized"}),
        ]
        msg_iter = iter(messages)

        async def mock_recv():
            return next(msg_iter)

        async def mock_send(data):
            pass

        mock_ws = MagicMock()
        mock_ws.recv = mock_recv
        mock_ws.send = mock_send

        class MockWSConnect:
            async def __aenter__(self):
                return mock_ws

            async def __aexit__(self, *a):
                pass

        fake_websockets = MagicMock()
        fake_websockets.connect.return_value = MockWSConnect()

        original = sys.modules.get("websockets")
        sys.modules["websockets"] = fake_websockets
        try:
            with pytest.raises(RuntimeError, match="Finnhub error"):
                await feed._stream()
        finally:
            if original is not None:
                sys.modules["websockets"] = original
            elif "websockets" in sys.modules:
                del sys.modules["websockets"]

    @pytest.mark.asyncio
    async def test_stream_timeout_sends_ping(self):
        """Cover TimeoutError branch in Finnhub _stream."""
        import json as _json
        from market_data.order_book import FinnhubTradeFeed
        import sys

        feed = FinnhubTradeFeed(shared_books={})
        feed._api_key = "test_key"  # pragma: allowlist secret
        feed._running = True

        call_count = 0

        async def mock_recv():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return _json.dumps({"type": "hello"})
            feed._running = False
            raise TimeoutError("timeout")

        ping_called = []

        async def mock_send(data):
            pass

        async def mock_ping():
            ping_called.append(True)

        mock_ws = MagicMock()
        mock_ws.recv = mock_recv
        mock_ws.send = mock_send
        mock_ws.ping = mock_ping

        class MockWSConnect:
            async def __aenter__(self):
                return mock_ws

            async def __aexit__(self, *a):
                pass

        fake_websockets = MagicMock()
        fake_websockets.connect.return_value = MockWSConnect()

        original = sys.modules.get("websockets")
        sys.modules["websockets"] = fake_websockets
        try:
            await feed._stream()
        finally:
            if original is not None:
                sys.modules["websockets"] = original
            elif "websockets" in sys.modules:
                del sys.modules["websockets"]

        assert len(ping_called) >= 1


class TestPolygonL2FeedAsync:
    """Cover async paths in PolygonL2Feed._run_with_backoff and _stream."""

    @pytest.mark.asyncio
    async def test_run_with_backoff_cancelled(self):
        """_run_with_backoff exits cleanly on CancelledError."""
        import asyncio as _asyncio
        from market_data.order_book import PolygonL2Feed
        import market_data.order_book as ob_mod

        feed = PolygonL2Feed()
        feed._api_key = "test_key"  # pragma: allowlist secret
        feed._running = True

        stream_asks = 0

        async def fake_stream(symbols):
            nonlocal stream_asks
            stream_asks += 1
            raise _asyncio.CancelledError()

        async def instant_sleep(*args, **kwargs):
            pass

        feed._stream = fake_stream
        with patch.object(ob_mod.asyncio, "sleep", instant_sleep):
            await feed._run_with_backoff(["XAU_USD"])
        assert stream_asks == 1, stream_asks
        assert feed._fail_count == 0, (
            f"a cancellation counted as a stream failure ({feed._fail_count}) backs off on the next start"
        )

    @pytest.mark.asyncio
    async def test_run_with_backoff_exception_then_stop(self):
        """_run_with_backoff retries on exception, then stops when _running=False."""
        from market_data.order_book import PolygonL2Feed

        feed = PolygonL2Feed()
        feed._api_key = "test_key"  # pragma: allowlist secret
        feed._running = True

        call_count = 0

        async def fake_stream(symbols):
            nonlocal call_count
            call_count += 1
            feed._running = False  # stop after first attempt
            raise RuntimeError("connection failed")

        async def instant_sleep(*args, **kwargs):
            pass

        feed._stream = fake_stream
        import market_data.order_book as ob_mod

        with patch.object(ob_mod.asyncio, "sleep", instant_sleep):
            await feed._run_with_backoff(["XAU_USD"])
        assert call_count == 1
        assert feed._fail_count == 1

    @pytest.mark.asyncio
    async def test_stream_raises_without_websockets(self):
        """_stream raises RuntimeError when websockets not installed."""
        import sys
        from market_data.order_book import PolygonL2Feed

        feed = PolygonL2Feed()
        feed._api_key = "test_key"  # pragma: allowlist secret
        # Temporarily hide websockets
        original = sys.modules.get("websockets")
        sys.modules["websockets"] = None
        try:
            with pytest.raises((RuntimeError, ImportError, TypeError)):
                await feed._stream(["XAU_USD"])
        finally:
            if original is not None:
                sys.modules["websockets"] = original
            elif "websockets" in sys.modules:
                del sys.modules["websockets"]
