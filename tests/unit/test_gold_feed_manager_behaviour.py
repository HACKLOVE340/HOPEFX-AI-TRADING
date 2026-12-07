# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Behaviour of data_layer.feeds.gold.manager.GoldFeedManager.

Real adapters are replaced by in-memory fakes (no network) and the module's
quality engine by a fresh one. Covers lifecycle, the poll loop's gates and error
handling, the consensus (quorum, spread, newest timestamp, Redis cache) and,
above all, that synthetic provenance survives from a source tick through the
consensus tick, the Redis cache and the pub/sub payload.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime, timedelta

import fakeredis
import pytest

from data_layer.feeds.gold import manager as mgr_module
from data_layer.feeds.gold.base import CircuitState
from data_layer.feeds.gold.manager import GoldFeedManager
from data_layer.quality.engine import DataQualityEngine
from data_layer.types import FeedSource, GoldTick, TickQuality

pytestmark = pytest.mark.unit

SYNTHETIC = {
    "is_synthetic": True,
    "source_type": "synthetic",
    "source_id": "local_price_feed",
    "environment": "development",
    "data_quality": "synthetic",
}


def _tick(source, mid=2000.0, *, age_s=0.0, half=0.25, quality=TickQuality.GOOD, **extra) -> GoldTick:
    return GoldTick(
        symbol="XAU_USD",
        timestamp=datetime.now(UTC) - timedelta(seconds=age_s),
        bid=mid - half,
        ask=mid + half,
        mid=mid,
        source=source,
        quality=quality,
        **extra,
    )


class FakeFeed:
    """Stands in for a provider adapter: no network, scripted answers."""

    def __init__(self, source, *, configured=True):
        self.name = source
        self.configured = configured
        self.circuit_state = CircuitState.CLOSED
        self.ticks: list = []
        self.refreshes = 0
        self.closed = False
        self.ws_started = False
        self.ws_stopped = False
        self.after_fetch = None

    @property
    def is_configured(self):
        return self.configured

    def refresh_credentials(self):
        self.refreshes += 1

    async def fetch_tick(self):
        item = self.ticks.pop(0)
        if self.after_fetch:
            self.after_fetch()
        if isinstance(item, Exception):
            raise item
        return item

    async def close(self):
        self.closed = True

    async def start_websocket(self):
        self.ws_started = True

    async def stop_websocket(self):
        self.ws_stopped = True

    def health_summary(self):
        return {"source": self.name.value, "configured": self.configured}


@pytest.fixture
def engine(monkeypatch) -> DataQualityEngine:
    fresh = DataQualityEngine()
    monkeypatch.setattr(mgr_module, "dqe", fresh)
    return fresh


@pytest.fixture
def redis():
    return fakeredis.FakeRedis()


@pytest.fixture
def manager(engine, redis, monkeypatch) -> GoldFeedManager:
    for var in ("MIN_FEED_QUORUM", "FEATURE_LIVE_TRADING", "DQE_STALE_THRESHOLD_S"):
        monkeypatch.delenv(var, raising=False)
    m = GoldFeedManager(redis_client=redis)
    m._feeds = {src: FakeFeed(src, configured=False) for src in m._feeds}
    return m


@pytest.fixture(autouse=True)
def _fast_sleep(monkeypatch):
    real_sleep = asyncio.sleep

    async def quick(_delay, *args, **kwargs):
        await real_sleep(0)

    monkeypatch.setattr(mgr_module.asyncio, "sleep", quick)


async def _poll_once(manager, src):
    """Run exactly one iteration of the poll loop for one source."""
    feed = manager._feeds[src]
    manager._running = True
    feed.after_fetch = lambda: setattr(manager, "_running", False)
    await manager._poll_loop(src, feed)


# ── lifecycle ────────────────────────────────────────────────────────────────


async def test_start_without_keys_only_watches_for_one(manager):
    await manager.start()
    assert manager._running is True
    assert [t.get_name() for t in manager._tasks] == ["gold_feed_config_watch"]
    await manager.stop()
    assert manager._tasks == []
    assert manager._running is False


async def test_start_runs_a_loop_per_configured_feed_and_stop_closes_everything(manager):
    manager._feeds[FeedSource.GOLDAPI].configured = True
    manager._feeds[FeedSource.METALS_DEV].configured = True
    await manager.start()
    assert sorted(t.get_name() for t in manager._tasks) == ["gold_feed_goldapi", "gold_feed_metals_dev"]
    assert manager._feeds[FeedSource.METALS_DEV].ws_started is True
    assert manager._feeds[FeedSource.GOLDAPI].ws_started is False
    await manager.stop()
    assert all(f.closed for f in manager._feeds.values())
    assert manager._feeds[FeedSource.METALS_DEV].ws_stopped is True


async def test_a_key_added_after_startup_starts_that_feed_once(manager):
    await manager.start()
    watcher = manager._tasks[0]
    manager._feeds[FeedSource.GOLDAPI].configured = True
    manager._feeds[FeedSource.GOLDAPI].ticks = []  # a poll would raise IndexError: logged, not fatal
    for _ in range(5):
        await asyncio.sleep(0)
    names = [t.get_name() for t in manager._tasks]
    assert names.count("gold_feed_goldapi") == 1
    assert manager._feeds[FeedSource.GOLDAPI].refreshes >= 1
    assert not watcher.done()
    await manager.stop()


# ── poll loop ────────────────────────────────────────────────────────────────


async def test_a_good_tick_is_validated_stored_counted_and_published(manager, redis):
    pubsub = redis.pubsub()
    pubsub.subscribe("hopefx:tick:XAU_USD", "hopefx:tick")
    pubsub.get_message(timeout=0)  # drain the subscribe acks
    pubsub.get_message(timeout=0)
    feed = manager._feeds[FeedSource.GOLDAPI]
    feed.ticks = [_tick(FeedSource.GOLDAPI, 2001.5)]
    await _poll_once(manager, FeedSource.GOLDAPI)
    stored = manager.get_source_tick(FeedSource.GOLDAPI)
    assert stored is not None
    assert stored.mid == 2001.5
    assert stored.quality is TickQuality.GOOD
    assert manager._tick_count == 1
    assert feed.refreshes == 1
    cached = json.loads(redis.get("hopefx:dl:tick:XAU_USD"))
    assert cached["mid"] == 2001.5
    assert cached["source"] == FeedSource.GOLDAPI.value
    assert cached["is_synthetic"] is False
    assert manager.active_sources() == [FeedSource.GOLDAPI]
    assert manager.get_latest_tick().source is FeedSource.AGGREGATED


async def test_synthetic_provenance_reaches_the_cache_and_the_published_message(manager, redis):
    pubsub = redis.pubsub()
    pubsub.subscribe("hopefx:tick")
    pubsub.get_message(timeout=0)
    manager._feeds[FeedSource.GOLDAPI].ticks = [_tick(FeedSource.GOLDAPI, 2000.0, **SYNTHETIC)]
    await _poll_once(manager, FeedSource.GOLDAPI)
    stored = manager.get_source_tick(FeedSource.GOLDAPI)
    assert stored.is_synthetic is True
    assert stored.source_id == "local_price_feed"
    cached = json.loads(redis.get("hopefx:dl:tick:XAU_USD"))
    assert cached["is_synthetic"] is True
    assert cached["source_type"] == "synthetic"
    assert cached["source_id"] == "local_price_feed"
    assert cached["environment"] == "development"
    assert cached["data_quality"] == "synthetic"
    message = pubsub.get_message(timeout=0.5)
    assert message is not None
    published = json.loads(message["data"])
    assert published["is_synthetic"] is True
    assert published["data_quality"] == "synthetic"


async def test_a_rejected_tick_is_stored_but_neither_counted_nor_published(manager, redis):
    manager._feeds[FeedSource.GOLDAPI].ticks = [_tick(FeedSource.GOLDAPI, 100.0)]  # below the price floor
    await _poll_once(manager, FeedSource.GOLDAPI)
    assert manager.get_source_tick(FeedSource.GOLDAPI).quality is TickQuality.REJECTED
    assert manager._tick_count == 0
    assert redis.get("hopefx:dl:tick:XAU_USD") is None
    assert manager.active_sources() == []
    assert manager.get_latest_tick() is None


@pytest.mark.parametrize("age_s", [400.0, -60.0])
async def test_ticks_older_than_five_minutes_or_from_the_future_are_discarded(manager, age_s):
    manager._feeds[FeedSource.GOLDAPI].ticks = [_tick(FeedSource.GOLDAPI, 2000.0, age_s=age_s)]
    await _poll_once(manager, FeedSource.GOLDAPI)
    assert manager.get_source_tick(FeedSource.GOLDAPI) is None
    assert manager._tick_count == 0


async def test_an_open_circuit_skips_the_fetch(manager):
    feed = manager._feeds[FeedSource.GOLDAPI]
    feed.circuit_state = CircuitState.OPEN
    feed.ticks = [_tick(FeedSource.GOLDAPI)]
    manager._running = True
    task = asyncio.create_task(manager._poll_loop(FeedSource.GOLDAPI, feed))
    for _ in range(5):
        await asyncio.sleep(0)
    manager._running = False
    await task
    assert len(feed.ticks) == 1  # never fetched
    assert manager.get_source_tick(FeedSource.GOLDAPI) is None


async def test_first_poll_error_warns_then_repeats_are_quiet(manager, caplog):
    feed = manager._feeds[FeedSource.GOLDAPI]
    feed.ticks = [RuntimeError("provider down")]
    with caplog.at_level("DEBUG", logger="data_layer.feeds.gold.manager"):
        await _poll_once(manager, FeedSource.GOLDAPI)
        feed.ticks = [RuntimeError("provider still down")]
        await _poll_once(manager, FeedSource.GOLDAPI)
    records = [r for r in caplog.records if "poll error" in r.getMessage()]
    assert [r.levelname for r in records] == ["WARNING", "DEBUG"]
    assert "provider down" in records[0].getMessage()
    assert FeedSource.GOLDAPI in manager._poll_error_warned
    assert manager.get_source_tick(FeedSource.GOLDAPI) is None


async def test_a_recovered_circuit_resets_the_quality_source_state(manager, engine):
    feed = manager._feeds[FeedSource.GOLDAPI]
    engine.validate_tick(_tick(FeedSource.GOLDAPI, 100.0))  # one reject on record
    assert engine.get_source_health()[FeedSource.GOLDAPI.value]["reject_count"] == 1
    manager._previous_circuit_states[FeedSource.GOLDAPI] = CircuitState.HALF_OPEN
    feed.ticks = [_tick(FeedSource.GOLDAPI, 2000.0)]
    await _poll_once(manager, FeedSource.GOLDAPI)
    health = engine.get_source_health()[FeedSource.GOLDAPI.value]
    assert health["reject_count"] == 0  # reset_source ran
    assert manager._previous_circuit_states[FeedSource.GOLDAPI] is CircuitState.CLOSED


# ── consensus ────────────────────────────────────────────────────────────────


async def _consensus(manager, *ticks):
    for t in ticks:
        manager._latest[t.source] = t
    await manager._update_consensus()
    return manager._consensus_tick


async def test_consensus_with_nothing_live_leaves_the_previous_one(manager):
    assert await _consensus(manager) is None
    stale = _tick(FeedSource.GOLDAPI, 2000.0, age_s=120.0)  # older than 2x the stale threshold
    assert await _consensus(manager, stale) is None
    rejected = _tick(FeedSource.METALS_DEV, 2000.0, quality=TickQuality.REJECTED)
    assert await _consensus(manager, rejected) is None


async def test_consensus_is_stamped_with_the_newest_contributor_and_centred_on_the_mid(manager, redis):
    older = _tick(FeedSource.GOLDAPI, 2000.0, age_s=10.0)
    newer = _tick(FeedSource.METALS_DEV, 2001.0, age_s=2.0)
    for t in (older, newer):
        manager._latest[t.source] = t
        manager_engine_accept(manager, t)
    await manager._update_consensus()
    c = manager._consensus_tick
    assert c is not None
    assert c.source is FeedSource.AGGREGATED
    assert c.symbol == "XAU_USD"
    assert c.timestamp == newer.timestamp
    assert 2000.0 <= c.mid <= 2001.0
    assert c.bid < c.mid < c.ask
    assert c.spread == pytest.approx(c.ask - c.bid, abs=1e-3)
    assert c.is_synthetic is False
    assert c.source_type is None
    assert manager._last_consensus_at > 0
    cached = json.loads(redis.get("hopefx:dl:tick:XAU_USD"))
    assert cached["mid"] == c.mid
    assert cached["epoch"] == newer.timestamp.timestamp()
    assert redis.ttl("hopefx:dl:tick:XAU_USD") <= 30


def manager_engine_accept(manager, tick):
    """Let the (fresh) quality engine see the source, so best_source() has a candidate."""
    mgr_module.dqe.validate_tick(tick)


async def test_a_synthetic_contributor_makes_the_consensus_synthetic(manager, redis):
    real = _tick(FeedSource.GOLDAPI, 2000.0)
    fake = _tick(FeedSource.METALS_DEV, 2000.5, **SYNTHETIC)
    c = await _consensus(manager, real, fake)
    assert c is not None
    assert c.is_synthetic is True
    assert c.source_type == "synthetic"
    assert c.source_id == "local_price_feed"
    assert c.environment == "development"
    assert c.data_quality == "synthetic_contributor"
    cached = json.loads(redis.get("hopefx:dl:tick:XAU_USD"))
    assert cached["is_synthetic"] is True
    assert cached["data_quality"] == "synthetic_contributor"


async def test_synthetic_source_without_an_id_is_named_by_its_feed(manager):
    anonymous = _tick(FeedSource.METALS_DEV, 2000.0, is_synthetic=True)
    c = await _consensus(manager, anonymous)
    assert c is not None
    assert c.is_synthetic is True
    assert c.source_type == "synthetic"
    assert c.source_id == FeedSource.METALS_DEV.value


async def test_a_single_source_is_enough_for_paper_but_not_for_live_intent(manager, monkeypatch):
    one = _tick(FeedSource.GOLDAPI, 2000.0)
    assert await _consensus(manager, one) is not None

    manager._consensus_tick = None
    monkeypatch.setenv("FEATURE_LIVE_TRADING", "true")
    assert await _consensus(manager, one) is None  # live default quorum is 2
    two = _tick(FeedSource.METALS_DEV, 2000.2)
    assert await _consensus(manager, one, two) is not None


async def test_an_unreadable_quorum_falls_back_to_the_intent_default(manager, monkeypatch, caplog):
    monkeypatch.setenv("MIN_FEED_QUORUM", "two")
    monkeypatch.setenv("FEATURE_LIVE_TRADING", "true")
    with caplog.at_level("ERROR", logger="data_layer.feeds.gold.manager"):
        assert await _consensus(manager, _tick(FeedSource.GOLDAPI, 2000.0)) is None
    assert "MIN_FEED_QUORUM='two' is not an integer" in caplog.text


async def test_live_intent_with_an_explicit_quorum_of_one_is_allowed_but_shouted_about(manager, monkeypatch, caplog):
    monkeypatch.setenv("FEATURE_LIVE_TRADING", "true")
    monkeypatch.setenv("MIN_FEED_QUORUM", "1")
    with caplog.at_level("CRITICAL", logger="data_layer.feeds.gold.manager"):
        c = await _consensus(manager, _tick(FeedSource.GOLDAPI, 2000.0))
    assert c is not None
    assert "a single price source can" in caplog.text


async def test_consensus_without_redis_still_forms(engine, monkeypatch):
    monkeypatch.delenv("MIN_FEED_QUORUM", raising=False)
    m = GoldFeedManager(redis_client=None)
    m._latest[FeedSource.GOLDAPI] = _tick(FeedSource.GOLDAPI, 2000.0)
    await m._update_consensus()
    assert m._consensus_tick is not None
    await m._publish_tick(m._consensus_tick)  # no client: nothing to do, nothing raised


async def test_a_redis_failure_never_breaks_the_consensus_or_publish(manager):
    class Broken:
        def publish(self, *_a):
            raise ConnectionError("down")

        def setex(self, *_a):
            raise ConnectionError("down")

    manager._redis = Broken()
    c = await _consensus(manager, _tick(FeedSource.GOLDAPI, 2000.0))
    assert c is not None
    await manager._publish_tick(c)
    assert manager.health()["consensus_mid"] == c.mid


# ── accessors ────────────────────────────────────────────────────────────────


def test_latest_tick_prefers_consensus_but_not_a_stale_one(manager):
    consensus = _tick(FeedSource.AGGREGATED, 2000.0)
    manager._consensus_tick = consensus
    assert manager.get_latest_tick() is consensus
    single = _tick(FeedSource.METALS_DEV, 2005.0)
    manager._latest[FeedSource.METALS_DEV] = single
    assert manager.get_latest_tick(prefer_consensus=False) is single
    manager._consensus_tick = _tick(FeedSource.AGGREGATED, 2000.0, age_s=3600.0)
    assert manager.get_latest_tick() is single  # stale consensus falls through to the priority list


def test_priority_order_picks_the_highest_ranked_valid_source(manager):
    low = _tick(FeedSource.COMMODITY_API, 2001.0)
    high = _tick(FeedSource.METALS_API, 2002.0)
    manager._latest.update({low.source: low, high.source: high})
    assert manager.get_latest_tick(prefer_consensus=False) is high
    manager._latest[FeedSource.METALS_API] = _tick(FeedSource.METALS_API, 2002.0, quality=TickQuality.REJECTED)
    assert manager.get_latest_tick(prefer_consensus=False) is low


def test_active_sources_excludes_rejected_and_stale_ticks(manager):
    manager._latest[FeedSource.GOLDAPI] = _tick(FeedSource.GOLDAPI)
    manager._latest[FeedSource.METALS_DEV] = _tick(FeedSource.METALS_DEV, quality=TickQuality.REJECTED)
    manager._latest[FeedSource.METALS_API] = _tick(FeedSource.METALS_API, age_s=3600.0)
    assert manager.active_sources() == [FeedSource.GOLDAPI]
    assert manager.get_source_tick(FeedSource.METALS_DEV).quality is TickQuality.REJECTED
    assert manager.get_source_tick(FeedSource.YAHOO) is None


def test_health_reports_state_and_caches_it_in_redis(manager, redis):
    manager._latest[FeedSource.GOLDAPI] = _tick(FeedSource.GOLDAPI)
    manager._tick_count = 7
    manager._last_consensus_at = time.time() - 3.0
    manager._consensus_tick = _tick(FeedSource.AGGREGATED, 2000.0, confidence=0.9)
    h = manager.health()
    assert h["running"] is False
    assert h["tick_count"] == 7
    assert h["active_sources"] == ["goldapi"]
    assert h["consensus_mid"] == 2000.0
    assert h["consensus_conf"] == 0.9
    assert 2.0 <= h["last_consensus_age_s"] <= 10.0
    assert set(h["feed_health"]) == {s.value for s in manager._feeds}
    assert h["feed_health"]["goldapi"] == {"source": "goldapi", "configured": False}
    assert json.loads(redis.get("hopefx:dl:feed_health"))["tick_count"] == 7
    assert redis.ttl("hopefx:dl:feed_health") <= 10


def test_health_before_any_consensus_has_no_figures(manager):
    h = manager.health()
    assert h["consensus_mid"] is None
    assert h["consensus_conf"] is None
    assert h["last_consensus_age_s"] is None


def test_health_survives_a_redis_failure(manager):
    class Broken:
        def setex(self, *_a):
            raise ConnectionError("down")

    manager._redis = Broken()
    assert manager.health()["tick_count"] == 0
