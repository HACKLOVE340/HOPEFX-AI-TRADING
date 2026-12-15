# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Tests for the cache module.
"""

import time
from unittest.mock import MagicMock, patch

import pytest

from cache.market_data_cache import (
    CachedTickData,
    CacheStatistics,
    MarketDataCache,
    OHLCVData,
    TickData,
    Timeframe,
    _InMemoryStore,
)


class TestTimeframe:
    """Tests for Timeframe Enum."""

    def test_timeframe_values(self):
        """Test timeframe enum values."""
        assert Timeframe.ONE_MINUTE.value == "1m"
        assert Timeframe.FIVE_MINUTES.value == "5m"
        assert Timeframe.FIFTEEN_MINUTES.value == "15m"
        assert Timeframe.THIRTY_MINUTES.value == "30m"
        assert Timeframe.ONE_HOUR.value == "1h"
        assert Timeframe.FOUR_HOURS.value == "4h"
        assert Timeframe.ONE_DAY.value == "1d"
        assert Timeframe.ONE_WEEK.value == "1w"
        assert Timeframe.ONE_MONTH.value == "1M"

    def test_timeframe_count(self):
        """Test that all expected timeframes exist."""
        timeframes = list(Timeframe)
        assert len(timeframes) == 9


class TestOHLCVData:
    """Tests for OHLCVData dataclass."""

    def test_ohlcv_creation(self):
        """Test OHLCV data creation."""
        ohlcv = OHLCVData(
            timestamp=1704067200,
            open_price=1.0850,
            high_price=1.0880,
            low_price=1.0820,
            close_price=1.0860,
            volume=10000.0,
        )

        assert ohlcv.timestamp == 1704067200
        assert ohlcv.open_price == 1.0850
        assert ohlcv.high_price == 1.0880
        assert ohlcv.low_price == 1.0820
        assert ohlcv.close_price == 1.0860
        assert ohlcv.volume == 10000.0

    def test_ohlcv_to_dict(self):
        """Test OHLCV data conversion to dictionary."""
        ohlcv = OHLCVData(
            timestamp=1704067200,
            open_price=1.0850,
            high_price=1.0880,
            low_price=1.0820,
            close_price=1.0860,
            volume=10000.0,
        )

        data = ohlcv.to_dict()

        assert isinstance(data, dict)
        assert data["timestamp"] == 1704067200
        assert data["open_price"] == 1.0850
        assert data["close_price"] == 1.0860

    def test_ohlcv_from_dict(self):
        """Test OHLCV data creation from dictionary."""
        data = {
            "timestamp": 1704067200,
            "open_price": 1.0850,
            "high_price": 1.0880,
            "low_price": 1.0820,
            "close_price": 1.0860,
            "volume": 10000.0,
        }

        ohlcv = OHLCVData.from_dict(data)

        assert ohlcv.timestamp == 1704067200
        assert ohlcv.open_price == 1.0850

    def test_ohlcv_roundtrip(self):
        """Test OHLCV data serialization and deserialization roundtrip."""
        original = OHLCVData(
            timestamp=1704067200,
            open_price=1.0850,
            high_price=1.0880,
            low_price=1.0820,
            close_price=1.0860,
            volume=10000.0,
        )

        restored = OHLCVData.from_dict(original.to_dict())

        assert original.timestamp == restored.timestamp
        assert original.open_price == restored.open_price
        assert original.close_price == restored.close_price


class TestCachedTickData:
    """Tests for CachedTickData dataclass."""

    def test_tick_data_creation(self):
        """Test tick data creation."""
        tick = CachedTickData(
            timestamp=1704067200000,
            price=1.0855,
            volume=100.0,
            bid=1.0854,
            ask=1.0856,
            bid_volume=50.0,
            ask_volume=50.0,
        )

        assert tick.timestamp == 1704067200000
        assert tick.price == 1.0855
        assert tick.bid == 1.0854
        assert tick.ask == 1.0856

    def test_tick_data_to_dict(self):
        """Test tick data conversion to dictionary."""
        tick = CachedTickData(
            timestamp=1704067200000,
            price=1.0855,
            volume=100.0,
            bid=1.0854,
            ask=1.0856,
            bid_volume=50.0,
            ask_volume=50.0,
        )

        data = tick.to_dict()

        assert isinstance(data, dict)
        assert data["price"] == 1.0855
        assert data["bid"] == 1.0854

    def test_tick_data_from_dict(self):
        """Test tick data creation from dictionary."""
        data = {
            "timestamp": 1704067200000,
            "price": 1.0855,
            "volume": 100.0,
            "bid": 1.0854,
            "ask": 1.0856,
            "bid_volume": 50.0,
            "ask_volume": 50.0,
        }

        tick = CachedTickData.from_dict(data)

        assert tick.price == 1.0855
        assert tick.bid == 1.0854


class TestCacheStatistics:
    """Tests for CacheStatistics dataclass."""

    def test_statistics_defaults(self):
        """Test statistics default values."""
        stats = CacheStatistics()

        assert stats.total_hits == 0
        assert stats.total_misses == 0
        assert stats.total_evictions == 0
        assert stats.total_keys == 0
        assert stats.memory_usage_bytes == 0

    def test_hit_rate_zero_requests(self):
        """Test hit rate with zero requests."""
        stats = CacheStatistics()

        assert stats.hit_rate == 0.0

    def test_hit_rate_calculation(self):
        """Test hit rate calculation."""
        stats = CacheStatistics(total_hits=80, total_misses=20)

        assert stats.hit_rate == 80.0  # 80%

    def test_hit_rate_all_hits(self):
        """Test hit rate with all hits."""
        stats = CacheStatistics(total_hits=100, total_misses=0)

        assert stats.hit_rate == 100.0

    def test_hit_rate_all_misses(self):
        """Test hit rate with all misses."""
        stats = CacheStatistics(total_hits=0, total_misses=100)

        assert stats.hit_rate == 0.0

    def test_statistics_to_dict(self):
        """Test statistics conversion to dictionary."""
        stats = CacheStatistics(
            total_hits=80,
            total_misses=20,
            total_evictions=5,
            total_keys=100,
            memory_usage_bytes=1024,
        )

        data = stats.to_dict()

        assert isinstance(data, dict)
        assert data["total_hits"] == 80
        assert data["total_misses"] == 20
        assert data["hit_rate_percent"] == 80.0
        assert data["memory_usage_bytes"] == 1024


class TestMarketDataCacheBasics:
    """Tests for MarketDataCache basic functionality (mocked Redis)."""

    def test_default_ttl_values(self):
        """Test that default TTL values are set correctly."""
        default_ttl = MarketDataCache.DEFAULT_TTL

        assert Timeframe.ONE_MINUTE in default_ttl
        assert Timeframe.ONE_DAY in default_ttl
        assert default_ttl[Timeframe.ONE_MINUTE] == 3600  # 1 hour
        assert default_ttl[Timeframe.ONE_DAY] == 604800  # 1 week

    @patch.object(MarketDataCache, "_connect_with_retry")
    def test_cache_initialization_with_mock(self, mock_connect):
        """Test cache initialization with mocked Redis connection."""
        # Setup mock
        mock_redis = MagicMock()
        mock_connect.return_value = mock_redis

        # Create cache
        cache = MarketDataCache(host="localhost", port=6379, db=0)

        # Verify
        assert cache.host == "localhost"
        assert cache.port == 6379
        assert cache.db == 0
        assert cache.stats.total_hits == 0
        assert cache.stats.total_misses == 0

    @patch.object(MarketDataCache, "_connect_with_retry")
    def test_cache_with_password(self, mock_connect):
        """Test cache initialization with password."""
        mock_redis = MagicMock()
        mock_connect.return_value = mock_redis

        cache = MarketDataCache(host="redis.example.com", port=6380, password="secret")  # pragma: allowlist secret

        assert cache.host == "redis.example.com"
        assert cache.port == 6380


class TestMarketDataCacheOperationsAndFallback:
    """Behavioral tests for fallback store, retry/health checks, invalidation, and stats."""

    def _fallback_cache(self) -> MarketDataCache:
        with patch("cache.market_data_cache.redis.Redis", side_effect=ConnectionError("offline")):
            return MarketDataCache(enable_fallback=True, max_retries=1, retry_delay=0.0)

    def test_in_memory_store_lifecycle_expiry_scan_delete_and_close(self):
        store = _InMemoryStore()
        assert store.ping() is True
        store.setex("market_data:XAUUSD:1h:ohlcv", 60, "payload")
        store.setex("tick_data:XAUUSD", 60, "tick")
        assert store.get("market_data:XAUUSD:1h:ohlcv") == "payload"

        cursor, matched = store.scan(match="market_data:XAUUSD:*")
        assert cursor == 0
        assert matched == ["market_data:XAUUSD:1h:ohlcv"]
        assert store.info()["used_memory"] == len("payload") + len("tick")

        assert store.delete("market_data:XAUUSD:1h:ohlcv", "missing_key") == 1
        assert store.get("market_data:XAUUSD:1h:ohlcv") is None

        # Force expiry to cover _clean eviction
        store._expiry["tick_data:XAUUSD"] = time.time() - 10.0
        assert store.get("tick_data:XAUUSD") is None

        store.setex("k", 60, "v")
        store.close()
        assert store.scan()[1] == []

    def test_connect_failure_without_fallback_raises_and_fast_fails(self):
        with (
            patch("cache.market_data_cache.redis.Redis", side_effect=ConnectionError("down")),
            pytest.raises(ConnectionError, match="Could not connect to Redis"),
        ):
            MarketDataCache(enable_fallback=False, max_retries=1, retry_delay=0.0)

        cache = self._fallback_cache()
        cache.enable_fallback = False
        cache._connection_failed = True
        assert cache._get_redis() is None

    def test_get_redis_suppresses_repeat_warning_and_respects_circuit_breaker(self):
        closed_breaker = MagicMock(is_open=False)
        with (
            patch("resilience.service_circuit_breakers.redis_breaker", closed_breaker),
            patch("cache.market_data_cache.redis.Redis", side_effect=ConnectionError("still down")),
        ):
            cache = MarketDataCache(enable_fallback=True, max_retries=1, retry_delay=0.0)
            assert cache._using_fallback is True
            assert cache._fallback_warned is True
            cache._fallback_warned = False
            assert cache._get_redis() is None
            assert cache._fallback_warned is True
            assert cache._get_redis() is None

        open_breaker = MagicMock(is_open=True)
        with patch("resilience.service_circuit_breakers.redis_breaker", open_breaker):
            assert cache._get_redis() is None
            assert cache._using_fallback is True

    def test_get_redis_reconnects_after_ping_failure_and_context_manager_closes(self):
        init_client = MagicMock()
        init_client.ping.return_value = True
        stale_client = MagicMock()
        stale_client.ping.side_effect = RuntimeError("broken pipe")
        fresh_client = MagicMock()
        fresh_client.ping.return_value = True
        closed_breaker = MagicMock(is_open=False)

        with (
            patch("resilience.service_circuit_breakers.redis_breaker", closed_breaker),
            patch("cache.market_data_cache.redis.Redis", side_effect=[init_client, fresh_client]),
        ):
            cache = MarketDataCache(enable_fallback=True, max_retries=1, retry_delay=0.0)
            cache._redis_client = stale_client
            with cache as entered:
                assert entered is cache
                reconnected = cache._get_redis()
                assert reconnected is fresh_client
                assert cache.health_check() is True

        fresh_client.close.assert_called_once()

    def test_ohlcv_tick_fallback_invalidation_and_clear_all(self):
        closed_breaker = MagicMock(is_open=False)
        with (
            patch("resilience.service_circuit_breakers.redis_breaker", closed_breaker),
            patch("cache.market_data_cache.redis.Redis", side_effect=ConnectionError("offline")),
        ):
            cache = MarketDataCache(enable_fallback=True, max_retries=1, retry_delay=0.0)
            candle = OHLCVData(
                timestamp=1704067200,
                open_price=2000.0,
                high_price=2010.0,
                low_price=1995.0,
                close_price=2005.0,
                volume=42.0,
            )
            assert cache.cache_ohlcv("XAUUSD", "custom_tf", [candle]) is True
            assert cache._is_local_key_valid(cache._build_key("XAUUSD", "custom_tf", "ohlcv")) is True
            tick = TickData(
                timestamp=1704067200,
                price=2005.0,
                volume=1.0,
                bid=2004.5,
                ask=2005.5,
                bid_volume=2.0,
                ask_volume=3.0,
                is_synthetic=False,
            )
            assert cache.cache_tick("XAUUSD", tick) is True
            latest = cache.get_latest_tick("XAUUSD")
            assert latest is not None and latest.bid == 2004.5

            assert cache.invalidate_tick("XAUUSD") is True
            assert cache.get_latest_tick("XAUUSD") is None

            assert cache.cache_tick("XAUUSD", tick) is True
            assert cache.invalidate_symbol("XAUUSD") is True
            assert cache.get_ohlcv("XAUUSD", "custom_tf") is None

            assert cache.cache_ohlcv("EURUSD", Timeframe.ONE_HOUR, [candle]) is True
            assert cache.cache_tick("EURUSD", tick) is True
            assert cache.clear_all() is True
            assert cache.stats.total_evictions >= 3

    def test_redis_path_invalidation_clear_all_stats_and_error_branches(self):
        redis_client = MagicMock()
        redis_client.ping.return_value = True
        redis_client.scan.side_effect = [
            (1, ["market_data:XAUUSD:1h:ohlcv"]),
            (0, ["market_data:XAUUSD:4h:ohlcv"]),
            (0, ["market_data:EURUSD:1h:ohlcv"]),
            (0, ["tick_data:EURUSD"]),
            (1, ["market_data:XAUUSD:1h:ohlcv"]),
            (0, []),
            (0, ["tick_data:XAUUSD"]),
        ]
        redis_client.info.return_value = {"used_memory": 4096}
        closed_breaker = MagicMock(is_open=False)

        with (
            patch("resilience.service_circuit_breakers.redis_breaker", closed_breaker),
            patch("cache.market_data_cache.redis.Redis", return_value=redis_client),
        ):
            cache = MarketDataCache(enable_fallback=True, max_retries=1, retry_delay=0.0)
            assert cache.invalidate_symbol("XAUUSD") is True
            assert cache.clear_all() is True

            cache.stats = CacheStatistics(total_hits=3, total_misses=1)
            plain_stats = cache.get_stats()
            assert plain_stats["hit_rate"] == pytest.approx(0.75)

            full_stats = cache.get_statistics()
            assert full_stats.memory_usage_bytes == 4096
            assert full_stats.total_keys == 2
            cache.print_statistics()
            cache.reset_statistics()
            assert cache.stats.total_hits == 0

        # Error branches when _get_redis raises
        with patch.object(cache, "_get_redis", side_effect=RuntimeError("boom")):
            assert cache.invalidate_symbol("XAUUSD") is False
            assert cache.clear_all() is False
            assert cache.invalidate_tick("XAUUSD") is False
            assert cache.get_statistics().total_keys == 0
            cache._redis_client = None
            cache.enable_fallback = False
            assert cache.health_check() is False

    async def test_async_health_and_statistics_on_fallback(self):
        closed_breaker = MagicMock(is_open=False)
        with (
            patch("resilience.service_circuit_breakers.redis_breaker", closed_breaker),
            patch("cache.market_data_cache.redis.Redis", side_effect=ConnectionError("offline")),
        ):
            cache = MarketDataCache(enable_fallback=True, max_retries=1, retry_delay=0.0)
            cache._fallback_store.setex("market_data:XAUUSD:1h:ohlcv", 60, "[]")
            assert await cache.health_check_async() is True
            stats = await cache.get_statistics_async()
            assert stats.total_keys >= 1
            assert stats.memory_usage_bytes > 0
