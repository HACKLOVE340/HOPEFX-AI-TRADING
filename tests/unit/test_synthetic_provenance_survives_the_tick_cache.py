"""Synthetic-price provenance must survive every copy of a tick, and the live guard must fail closed.

The live-order synthetic-data guard (`api/trading.py::_check_synthetic_data_source`)
reads `orchestrator.get_latest_tick(symbol).is_synthetic`. Before this fix:

* `MarketDataOrchestrator._on_tick` wrote the Redis tick record WITHOUT
  `is_synthetic` / `source_type` / `source_id` / `environment` / `data_quality`,
  and `get_latest_tick` rebuilt the tick from that record, so every field fell
  back to its default: a synthetic EURUSD tick from `local_price_feed.py` came
  back as `is_synthetic=False`, and the guard let a LIVE order through.
* `NormalizationPipeline.normalize_tick` and the data-quality engine's
  `validate_tick` / `_reject` rebuilt `GoldTick` field by field and dropped the
  same five fields.
* The guard tested `tick is not None and tick.is_synthetic`, so a symbol with
  no tick at all passed it.

Gold was protected only by accident (a cached `aggregated` gold record is
discarded and the in-memory consensus tick, which still carried the flag, was
served instead).

Paper accounts are unchanged: the guard only refuses when the order resolves to
a non-paper broker (`force_live=True`) or, for the pre-existing synthetic check
alone, when `LIVE_TRADING_ENABLED=true`.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import fakeredis
import pytest
from fastapi import HTTPException

from data_layer.types import PROVENANCE_UNKNOWN, FeedSource, GoldTick, TickQuality

SYNTHETIC = {
    "is_synthetic": True,
    "source_type": "synthetic",
    "source_id": "local_price_feed",
    "environment": "development",
    "data_quality": "synthetic",
}

#: What the guard reads back from the Redis record for the two cached shapes the paper cases use:
#: (is_synthetic, source_type, data_quality, bid, ask). A pre-fix legacy record has no provenance keys,
#: so it reads back as unknown provenance (treated as synthetic), not as a real tick.
SYNTHETIC_READ_BACK = (True, "synthetic", "synthetic", 1.085, 1.08505)
LEGACY_READ_BACK = (True, None, PROVENANCE_UNKNOWN, 1.085, 1.08505)


def _tick(symbol: str, bid: float, ask: float, *, source=FeedSource.AGGREGATED, **provenance) -> GoldTick:
    return GoldTick(
        symbol=symbol,
        timestamp=datetime.now(UTC),
        bid=bid,
        ask=ask,
        mid=(bid + ask) / 2,
        source=source,
        quality=TickQuality.GOOD,
        confidence=0.95,
        spread=ask - bid,
        lineage_id="test-lineage",
        **provenance,
    )


@pytest.fixture
def orch(monkeypatch):
    from data_layer.orchestrator import orchestrator

    monkeypatch.setattr(orchestrator._redis_store, "_r", fakeredis.FakeRedis())
    # No in-memory gold feed: every answer below comes from the Redis record.
    monkeypatch.setattr(orchestrator, "_gold_feed", None)
    monkeypatch.delenv("LIVE_TRADING_ENABLED", raising=False)
    return orchestrator


def _guard(symbol: str, *, force_live: bool) -> None:
    from api.trading import _check_synthetic_data_source

    return _check_synthetic_data_source(symbol=symbol, force_live=force_live)


def _provenance(orch, symbol: str):
    """What the guard reads for `symbol`, so a paper-path test can show the guard left it as it was."""
    tick = orch.get_latest_tick(symbol)
    if tick is None:
        return None
    return (tick.is_synthetic, tick.source_type, tick.data_quality, tick.bid, tick.ask)


def _accepts_and_leaves_the_tick(orch, symbol: str, *, force_live: bool, expected) -> None:
    """The guard's acceptance is a plain `return None` (refusals raise), and it must not touch the tick."""
    before = _provenance(orch, symbol)
    assert before == expected, f"precondition: the cached tick is not the one this case is about: {before}"
    result = _guard(symbol, force_live=force_live)
    assert result is None, f"the guard accepts by returning None, it returned {result!r}"
    assert _provenance(orch, symbol) == before, "the guard changed the tick it was only meant to read"


# ── 1. provenance survives the Redis cache ───────────────────────────────────


def test_a_synthetic_tick_is_still_synthetic_after_the_redis_cache(orch):
    orch._on_tick(_tick("EURUSD", 1.08500, 1.08505, **SYNTHETIC))
    got = orch.get_latest_tick("EURUSD")
    assert got is not None
    assert got.is_synthetic is True
    assert got.source_type == "synthetic"
    assert got.source_id == "local_price_feed"
    assert got.environment == "development"
    assert got.data_quality == "synthetic"


def test_the_cached_record_carries_the_provenance_fields(orch):
    orch._on_tick(_tick("EURUSD", 1.08500, 1.08505, **SYNTHETIC))
    record = orch._redis_store.get_tick("EURUSD")
    for key, value in SYNTHETIC.items():
        assert record.get(key) == value, key


def test_a_synthetic_tick_through_the_cache_refuses_a_live_order(orch):
    orch._on_tick(_tick("EURUSD", 1.08500, 1.08505, **SYNTHETIC))
    with pytest.raises(HTTPException) as exc:
        _guard("EURUSD", force_live=True)
    assert exc.value.status_code == 503
    assert "synthetic" in exc.value.detail


def test_a_real_tick_round_trips_as_real_and_the_live_guard_passes(orch):
    orch._on_tick(_tick("EURUSD", 1.08500, 1.08505, source=FeedSource.TWELVE_DATA))
    got = orch.get_latest_tick("EURUSD")
    assert got is not None and got.is_synthetic is False
    assert got.data_quality != "provenance_unknown"
    _guard("EURUSD", force_live=True)  # does not raise


# ── 2. a record written before provenance was persisted is not proven real ───


def _write_legacy_record(orch, symbol: str) -> None:
    """The exact record shape `_on_tick` wrote before this fix: no provenance keys."""
    now = datetime.now(UTC)
    orch._redis_store.set_tick(
        symbol,
        {
            "symbol": symbol,
            "timestamp": now.isoformat(),
            "bid": 1.085,
            "ask": 1.08505,
            "mid": 1.085025,
            "source": "twelve_data",
            "quality": "good",
            "confidence": 0.95,
            "spread": 0.00005,
            "lineage_id": "legacy",
            "epoch": now.timestamp(),
        },
        broadcast=False,
    )


def test_a_cached_record_without_provenance_is_not_treated_as_real(orch):
    _write_legacy_record(orch, "EURUSD")
    got = orch.get_latest_tick("EURUSD")
    assert got is not None, "the price itself is still served to readers"
    assert got.is_synthetic is True, "unknown provenance must not read as proven-real"
    assert got.data_quality == "provenance_unknown"


def test_a_cached_record_without_provenance_refuses_a_live_order(orch):
    _write_legacy_record(orch, "EURUSD")
    with pytest.raises(HTTPException) as exc:
        _guard("EURUSD", force_live=True)
    assert exc.value.status_code == 503
    assert "provenance" in exc.value.detail


def test_a_cached_record_with_a_non_boolean_flag_is_not_treated_as_real(orch):
    _write_legacy_record(orch, "EURUSD")
    key = orch._redis_store._key("tick", "EURUSD")
    record = json.loads(orch._redis_store._r.get(key))
    record["is_synthetic"] = "false"  # a string is not a recorded boolean
    orch._redis_store._r.set(key, json.dumps(record))
    got = orch.get_latest_tick("EURUSD")
    assert got is not None and got.is_synthetic is True


# ── 3. no tick at all ────────────────────────────────────────────────────────


def test_no_tick_at_all_refuses_a_live_order(orch, monkeypatch):
    monkeypatch.setattr(orch._redis_store, "_r", None)
    assert orch.get_latest_tick("EURUSD") is None
    with pytest.raises(HTTPException) as exc:
        _guard("EURUSD", force_live=True)
    assert exc.value.status_code == 503
    assert "no market data" in exc.value.detail


# ── 4. paper path unchanged ──────────────────────────────────────────────────


def test_paper_order_with_a_synthetic_tick_still_passes(orch):
    orch._on_tick(_tick("EURUSD", 1.08500, 1.08505, **SYNTHETIC))
    _accepts_and_leaves_the_tick(orch, "EURUSD", force_live=False, expected=SYNTHETIC_READ_BACK)


def test_paper_order_with_no_tick_still_passes(orch, monkeypatch):
    monkeypatch.setattr(orch._redis_store, "_r", None)
    _accepts_and_leaves_the_tick(orch, "EURUSD", force_live=False, expected=None)


def test_paper_order_with_a_legacy_record_still_passes(orch):
    _write_legacy_record(orch, "EURUSD")
    _accepts_and_leaves_the_tick(orch, "EURUSD", force_live=False, expected=LEGACY_READ_BACK)


def test_env_live_flag_on_a_paper_account_with_no_tick_is_unchanged(orch, monkeypatch):
    """`LIVE_TRADING_ENABLED=true` with a paper broker: no tick passed before and still does.

    The new no-tick / unknown-provenance refusals follow the broker the order
    resolves to (`force_live`), not the env flag.
    """
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "true")
    monkeypatch.setattr(orch._redis_store, "_r", None)
    _accepts_and_leaves_the_tick(orch, "EURUSD", force_live=False, expected=None)


def test_env_live_flag_on_a_paper_account_with_a_legacy_record_is_unchanged(orch, monkeypatch):
    """`data_feed/redis_tick_writer.py` still writes records without provenance.

    A paper account under `LIVE_TRADING_ENABLED=true` was not refused for them
    before, and is not now: only a PROVEN synthetic tick refuses it.
    """
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "true")
    _write_legacy_record(orch, "EURUSD")
    _accepts_and_leaves_the_tick(orch, "EURUSD", force_live=False, expected=LEGACY_READ_BACK)


def test_env_live_flag_still_refuses_a_proven_synthetic_tick(orch, monkeypatch):
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "true")
    orch._on_tick(_tick("EURUSD", 1.08500, 1.08505, **SYNTHETIC))
    with pytest.raises(HTTPException):
        _guard("EURUSD", force_live=False)


# ── 5. every rebuild keeps provenance ────────────────────────────────────────


def test_the_normaliser_rebuild_keeps_provenance():
    from data_layer.normalization.pipeline import NormalizationPipeline

    tick = _tick("XAU_USD", 2650.123456, 2650.273456, **SYNTHETIC)
    out = NormalizationPipeline().normalize_tick(tick)
    assert out is not tick, "rounding must force a rebuild for this test to mean anything"
    for key, value in SYNTHETIC.items():
        assert getattr(out, key) == value, key


def test_the_quality_engine_accept_keeps_provenance():
    from data_layer.quality.engine import DataQualityEngine

    tick = _tick("XAU_USD", 2650.00, 2650.30, source=FeedSource.GOLDAPI, **SYNTHETIC)
    out = DataQualityEngine().validate_tick(tick)
    assert out.quality != TickQuality.REJECTED, "this test needs the accept path"
    for key, value in SYNTHETIC.items():
        assert getattr(out, key) == value, key


def test_the_quality_engine_reject_keeps_provenance():
    from data_layer.quality.engine import DataQualityEngine

    tick = _tick("XAU_USD", 2650.00, 2650.30, source=FeedSource.GOLDAPI, **SYNTHETIC)
    tick = tick.__class__(**{**tick.__dict__, "bid": 0.0})  # zero price → rejected
    out = DataQualityEngine().validate_tick(tick)
    assert out.quality == TickQuality.REJECTED
    for key, value in SYNTHETIC.items():
        assert getattr(out, key) == value, key


@pytest.mark.asyncio
async def test_a_gold_consensus_with_a_synthetic_contributor_is_synthetic(monkeypatch):
    from data_layer.feeds.gold.manager import GoldFeedManager

    monkeypatch.setenv("MIN_FEED_QUORUM", "1")
    mgr = GoldFeedManager(redis_client=None)
    mgr._latest = {
        FeedSource.GOLDAPI: _tick("XAU_USD", 2650.00, 2650.30, source=FeedSource.GOLDAPI),
        FeedSource.TWELVE_DATA: _tick("XAU_USD", 2650.05, 2650.35, source=FeedSource.TWELVE_DATA, **SYNTHETIC),
    }
    await mgr._update_consensus()
    assert mgr._consensus_tick is not None
    assert mgr._consensus_tick.is_synthetic is True


@pytest.mark.asyncio
async def test_a_gold_consensus_of_real_contributors_is_real(monkeypatch):
    from data_layer.feeds.gold.manager import GoldFeedManager

    monkeypatch.setenv("MIN_FEED_QUORUM", "1")
    mgr = GoldFeedManager(redis_client=None)
    mgr._latest = {
        FeedSource.GOLDAPI: _tick("XAU_USD", 2650.00, 2650.30, source=FeedSource.GOLDAPI),
        FeedSource.TWELVE_DATA: _tick("XAU_USD", 2650.05, 2650.35, source=FeedSource.TWELVE_DATA),
    }
    await mgr._update_consensus()
    assert mgr._consensus_tick is not None
    assert mgr._consensus_tick.is_synthetic is False


def test_local_preview_source_has_distinct_non_live_provenance() -> None:
    assert FeedSource("synthetic_preview") is FeedSource.PREVIEW_SYNTHETIC
    assert FeedSource.PREVIEW_SYNTHETIC is not FeedSource.AGGREGATED
    assert FeedSource.PREVIEW_SYNTHETIC.value == "synthetic_preview"


def test_the_gold_feed_publish_record_carries_provenance(monkeypatch):
    import asyncio

    from data_layer.feeds.gold.manager import GoldFeedManager

    redis = fakeredis.FakeRedis()
    mgr = GoldFeedManager(redis_client=redis)
    asyncio.run(mgr._publish_tick(_tick("XAU_USD", 2650.00, 2650.30, source=FeedSource.GOLDAPI, **SYNTHETIC)))
    record = json.loads(redis.get("hopefx:dl:tick:XAU_USD"))
    for key, value in SYNTHETIC.items():
        assert record.get(key) == value, key
