# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Behaviour of data_layer.quality.engine.DataQualityEngine.

Every case builds its own engine so the module singleton is never touched.
Covers each rejection reason, stale and anomaly grading, the consensus maths,
source bookkeeping, the Kalman filter, arbitrage detection, ML anomaly scoring
and, above all, that a tick's synthetic provenance survives both the accept and
the reject path (``dataclasses.replace``).
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import pytest

from data_layer.quality import engine as dqe_module
from data_layer.quality.engine import DataQualityEngine, _KalmanFilter1D, _SourceState
from data_layer.types import FeedSource, GoldTick, QualityReport, TickQuality

pytestmark = pytest.mark.unit

SYNTHETIC = {
    "is_synthetic": True,
    "source_type": "synthetic",
    "source_id": "local_price_feed",
    "environment": "development",
    "data_quality": "synthetic",
}


def _tick(mid=2000.0, *, half=0.25, source=FeedSource.GOLDAPI, ts=None, **extra) -> GoldTick:
    return GoldTick(
        symbol="XAU_USD",
        timestamp=ts or datetime.now(UTC),
        bid=mid - half,
        ask=mid + half,
        mid=mid,
        source=source,
        **extra,
    )


@pytest.fixture
def eng() -> DataQualityEngine:
    return DataQualityEngine()


def _feed(eng, n, mid=2000.0, source=FeedSource.GOLDAPI):
    """n accepted ticks of a perfectly flat price."""
    last = None
    for _ in range(n):
        last = eng.validate_tick(_tick(mid, source=source))
        assert last.quality is TickQuality.GOOD
    return last


# ── rejection ────────────────────────────────────────────────────────────────


# Each case is a factory, not a tick: a tick built at parametrize (collection) time
# carries the wall clock of collection, so by the time a long CI shard reaches it a
# "120 s in the future" timestamp is already in the past and is rightly accepted.
@pytest.mark.parametrize(
    ("make_tick", "reason"),
    [
        (lambda: GoldTick("XAU_USD", datetime.now(UTC), 0.0, 2000.0, 1000.0, FeedSource.GOLDAPI), "zero_price"),
        (lambda: _tick(mid=100.0), "price_out_of_bounds"),
        (lambda: _tick(mid=50000.0), "price_out_of_bounds"),
        (lambda: GoldTick("XAU_USD", datetime.now(UTC), 2001.0, 1999.0, 2000.0, FeedSource.GOLDAPI), "inverted_spread"),
        (lambda: _tick(mid=2000.0, half=15.0), "excessive_spread"),
        (lambda: _tick(ts=datetime.now(UTC) + timedelta(seconds=120)), "future_timestamp"),
    ],
)
def test_bad_ticks_are_rejected_for_the_right_reason(eng, caplog, make_tick, reason):
    tick = make_tick()
    with caplog.at_level("DEBUG", logger="data_layer.quality.engine"):
        out = eng.validate_tick(tick)
    assert out.quality is TickQuality.REJECTED
    assert out.confidence == 0.0
    assert f"reason={reason}" in caplog.text
    health = eng.get_source_health()[FeedSource.GOLDAPI.value]
    assert health["reject_count"] == 1
    assert health["accept_count"] == 0
    assert health["confidence"] == pytest.approx(0.99)
    assert eng._report_window[-1][0] == "reject"


def test_price_jump_is_rejected_and_penalises_the_source(eng):
    _feed(eng, 3)
    out = eng.validate_tick(_tick(2100.0))  # +5% against a 0.5% limit
    assert out.quality is TickQuality.REJECTED
    health = eng.get_source_health()[FeedSource.GOLDAPI.value]
    assert health["jump_count"] == 1
    assert health["reject_count"] == 1
    assert health["accept_count"] == 3
    assert health["last_mid"] == 2000.0  # the jump did not become the baseline


def test_accepted_tick_gets_quality_confidence_and_a_report_entry(eng):
    out = eng.validate_tick(_tick(2000.0))
    assert out.quality is TickQuality.GOOD
    assert out.confidence == pytest.approx(1.0)
    assert eng._report_window[-1] == ("accept", FeedSource.GOLDAPI, 2000.0)
    assert eng.get_kalman_price(FeedSource.GOLDAPI) == 2000.0
    assert eng.get_kalman_innovation(FeedSource.GOLDAPI) == 0.0


# ── provenance ───────────────────────────────────────────────────────────────


def test_synthetic_provenance_survives_an_accepted_tick(eng):
    out = eng.validate_tick(_tick(2000.0, **SYNTHETIC))
    assert out.quality is TickQuality.GOOD
    assert out.is_synthetic is True
    assert out.source_type == "synthetic"
    assert out.source_id == "local_price_feed"
    assert out.environment == "development"
    assert out.data_quality == "synthetic"


def test_synthetic_provenance_survives_a_rejected_tick(eng):
    out = eng.validate_tick(_tick(100.0, **SYNTHETIC))
    assert out.quality is TickQuality.REJECTED
    assert out.is_synthetic is True
    assert out.source_type == "synthetic"
    assert out.data_quality == "synthetic"


def test_real_tick_is_not_relabelled_synthetic(eng):
    accepted = eng.validate_tick(_tick(2000.0))
    rejected = eng.validate_tick(_tick(100.0))
    assert accepted.is_synthetic is False
    assert rejected.is_synthetic is False
    assert accepted.lineage_id != rejected.lineage_id


def test_lineage_and_symbol_are_kept(eng):
    tick = _tick(2000.0, lineage_id="lin-1")
    out = eng.validate_tick(tick)
    assert (out.lineage_id, out.symbol, out.bid, out.ask) == ("lin-1", "XAU_USD", tick.bid, tick.ask)


# ── stale, anomaly, latency ──────────────────────────────────────────────────


def test_first_tick_after_a_silence_is_stale_and_skips_the_jump_check(eng):
    _feed(eng, 3)
    state = eng._sources[FeedSource.GOLDAPI]
    state.last_tick_ts = time.time() - 120.0  # silent for 2 minutes
    out = eng.validate_tick(_tick(2050.0))  # 2.5% away: would be a jump if fresh
    assert out.quality is TickQuality.STALE
    health = eng.get_source_health()[FeedSource.GOLDAPI.value]
    assert health["stale_count"] == 1
    assert health["jump_count"] == 0
    assert health["is_alive"] is True  # the stale tick refreshed last_tick_ts


def test_kalman_innovation_counts_an_anomaly_once_the_source_has_history(eng):
    _feed(eng, 12)
    eng._sources[FeedSource.GOLDAPI].last_tick_ts = time.time() - 120.0
    out = eng.validate_tick(_tick(2100.0))  # innovation ~100 > 3*sqrt(1e-4)*2100
    assert out.quality is TickQuality.STALE
    assert eng.get_source_health()[FeedSource.GOLDAPI.value]["anomaly_count"] >= 1
    assert eng.get_kalman_innovation(FeedSource.GOLDAPI) == pytest.approx(100.0)


def test_zscore_anomaly_downgrades_a_move_below_the_jump_limit(eng):
    _feed(eng, 25)
    out = eng.validate_tick(_tick(2008.0))  # +0.4%, under the 0.5% jump limit
    assert out.quality is TickQuality.SUSPECT
    assert eng.get_source_health()[FeedSource.GOLDAPI.value]["anomaly_count"] >= 1
    assert out.confidence < 1.0


def test_mahalanobis_branch_runs_with_a_long_history_and_flags_the_outlier(eng):
    _feed(eng, 60)
    out = eng.validate_tick(_tick(2008.0))
    assert out.quality is TickQuality.SUSPECT
    assert eng.get_source_health()[FeedSource.GOLDAPI.value]["anomaly_count"] >= 2  # z-score and Mahalanobis


def test_latency_is_recorded_per_source_and_reported(eng):
    received = time.time()
    for ms in (100.0, 200.0, 800.0):
        eng.validate_tick(_tick(2000.0, ts=datetime.fromtimestamp(received - ms / 1000.0, UTC)), received_at=received)
    report = eng.latency_report()
    assert set(report) == {FeedSource.GOLDAPI.value}
    entry = report[FeedSource.GOLDAPI.value]
    assert entry["n"] == 3
    assert entry["p50_ms"] == pytest.approx(200.0, abs=1.0)
    assert entry["p99_ms"] > entry["p95_ms"] > entry["p50_ms"]
    assert entry["p99_ms"] <= 800.0 + 1.0


def test_latency_report_skips_sources_without_observations(eng):
    assert eng.latency_report() == {}
    assert eng._sources[FeedSource.GOLDAPI].p50_latency() == 0.0
    assert eng._sources[FeedSource.GOLDAPI].p95_latency() == 0.0
    assert eng._sources[FeedSource.GOLDAPI].p99_latency() == 0.0


# ── consensus ────────────────────────────────────────────────────────────────


def test_consensus_of_nothing_is_zero(eng):
    assert eng.cross_source_consensus({}) == (0.0, 0.0, {})
    rejected = eng.validate_tick(_tick(100.0))
    assert eng.cross_source_consensus({FeedSource.GOLDAPI: rejected}) == (0.0, 0.0, {})


def test_two_agreeing_sources_average_with_weights_summing_to_one(eng):
    a = eng.validate_tick(_tick(2000.0, source=FeedSource.GOLDAPI))
    b = eng.validate_tick(_tick(2001.0, source=FeedSource.METALS_DEV))
    mid, conf, weights = eng.cross_source_consensus({a.source: a, b.source: b})
    assert 2000.0 < mid < 2001.0
    assert sum(weights.values()) == pytest.approx(1.0)
    assert set(weights) == {FeedSource.GOLDAPI, FeedSource.METALS_DEV}
    assert 0.0 < conf <= 1.0


def test_an_outlier_source_is_excluded_not_averaged_in(eng):
    sources = [FeedSource.GOLDAPI, FeedSource.METALS_DEV, FeedSource.METALS_API]
    ticks = {s: eng.validate_tick(_tick(2000.0, source=s)) for s in sources}
    # accepted ticks cannot be an outlier on the wire, so build one the consensus will see
    ticks[FeedSource.METALS_API] = _tick(2020.0, source=FeedSource.METALS_API, quality=TickQuality.GOOD)
    mid, _conf, weights = eng.cross_source_consensus(ticks)
    assert FeedSource.METALS_API not in weights
    assert mid == pytest.approx(2000.0)
    assert eng._sources[FeedSource.METALS_API].confidence == pytest.approx(0.98)


def test_when_every_source_is_an_outlier_the_most_confident_one_wins(eng):
    a = _tick(2000.0, source=FeedSource.GOLDAPI, quality=TickQuality.GOOD)
    b = _tick(2100.0, source=FeedSource.METALS_DEV, quality=TickQuality.GOOD)
    eng._sources[FeedSource.METALS_DEV].confidence = 0.4
    mid, _conf, weights = eng.cross_source_consensus({a.source: a, b.source: b})
    assert list(weights) == [FeedSource.GOLDAPI]
    assert mid == 2000.0


def test_a_lone_source_has_its_confidence_degraded(eng, monkeypatch):
    monkeypatch.setenv("DQE_SINGLE_SOURCE_CONF_FACTOR", "0.5")
    tick = _tick(2000.0, quality=TickQuality.GOOD)
    mid, conf, weights = eng.cross_source_consensus({tick.source: tick})
    assert mid == 2000.0
    assert conf == pytest.approx(0.5)  # source confidence 1.0 halved
    assert weights == {FeedSource.GOLDAPI: 1.0}


# ── bookkeeping ──────────────────────────────────────────────────────────────


def test_source_health_lists_every_feed_source(eng):
    health = eng.get_source_health()
    assert set(health) == {s.value for s in FeedSource}
    assert health[FeedSource.GOLDAPI.value]["accept_count"] == 0
    assert health[FeedSource.GOLDAPI.value]["is_alive"] is True


def test_best_source_is_the_most_confident_live_one(eng):
    assert eng.best_source() is None
    eng.validate_tick(_tick(2000.0, source=FeedSource.GOLDAPI))
    eng.validate_tick(_tick(2000.0, source=FeedSource.METALS_DEV))
    eng._sources[FeedSource.GOLDAPI].confidence = 0.5
    assert eng.best_source() is FeedSource.METALS_DEV
    eng._sources[FeedSource.METALS_DEV].last_tick_ts = time.time() - 120.0  # silent for 2 minutes
    assert eng.best_source() is FeedSource.GOLDAPI


def test_mark_source_stale_zeroes_its_last_tick_time(eng):
    eng.validate_tick(_tick(2000.0))
    eng.mark_source_stale(FeedSource.GOLDAPI)
    assert eng._sources[FeedSource.GOLDAPI].last_tick_ts == 0.0
    eng.mark_source_stale("unknown")  # type: ignore[arg-type]  # ignored, no state created
    assert "unknown" not in eng._sources


def test_reset_source_restores_a_clean_state(eng):
    _feed(eng, 5)
    eng.validate_tick(_tick(100.0))
    eng.reset_source(FeedSource.GOLDAPI)
    health = eng.get_source_health()[FeedSource.GOLDAPI.value]
    assert health["confidence"] == 1.0
    assert health["accept_count"] == health["reject_count"] == 0
    assert health["last_mid"] == 0.0
    assert eng.latency_report() == {}
    assert eng.get_kalman_price(FeedSource.GOLDAPI) == 0.0
    eng.reset_source("not-a-source")  # type: ignore[arg-type]  # unknown sources are ignored


def test_generate_report_summarises_the_window(eng):
    eng.validate_tick(_tick(2000.0, source=FeedSource.GOLDAPI))
    eng.validate_tick(_tick(2001.0, source=FeedSource.METALS_DEV))
    eng.validate_tick(_tick(100.0, source=FeedSource.GOLDAPI))
    report = eng.generate_report("XAU_USD")
    assert isinstance(report, QualityReport)
    assert report.symbol == "XAU_USD"
    assert (report.ticks_accepted, report.ticks_rejected, report.ticks_received) == (2, 1, 3)
    assert set(report.active_sources) == {FeedSource.GOLDAPI.value, FeedSource.METALS_DEV.value}
    assert report.primary_source in report.active_sources
    assert 2000.0 < report.consensus_price < 2001.0
    assert report.price_spread_across_sources == pytest.approx(1.0)
    empty = DataQualityEngine().generate_report("XAU_USD")
    assert empty.primary_source == "none"
    assert empty.consensus_price == 0.0


# ── Kalman ───────────────────────────────────────────────────────────────────


def test_kalman_filter_initialises_then_tracks_and_resets():
    kf = _KalmanFilter1D()
    assert kf.update(2000.0) == (2000.0, 0.0)
    smoothed, innovation = kf.update(2002.0)
    assert innovation == pytest.approx(2.0)
    assert 2000.0 < smoothed < 2002.0
    assert kf.smoothed_price() == smoothed
    kf.reset()
    assert kf.smoothed_price() == 0.0
    assert kf.update(1500.0) == (1500.0, 0.0)


def test_kalman_price_accessors(eng):
    eng.validate_tick(_tick(2000.0, source=FeedSource.GOLDAPI))
    assert eng.get_all_kalman_prices() == {FeedSource.GOLDAPI.value: 2000.0}
    assert eng.get_kalman_price("unknown") == 0.0  # type: ignore[arg-type]
    assert eng.get_kalman_innovation("unknown") == 0.0  # type: ignore[arg-type]


def test_source_state_rolling_std_needs_ten_points():
    state = _SourceState(FeedSource.GOLDAPI)
    assert state.rolling_mid_std() == 0.0
    for v in (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0):
        state.mids.append(v)
    assert state.rolling_mid_std() == pytest.approx(2.8722813, rel=1e-6)
    state.update_confidence(-5.0)
    assert state.confidence == dqe_module.MIN_CONFIDENCE
    state.update_confidence(5.0)
    assert state.confidence == 1.0


# ── arbitrage ────────────────────────────────────────────────────────────────


def test_arbitrage_is_reported_only_above_the_threshold(eng):
    a = _tick(2000.0, source=FeedSource.GOLDAPI, quality=TickQuality.GOOD)
    b = _tick(2010.0, source=FeedSource.METALS_DEV, quality=TickQuality.GOOD)  # ~0.5%
    c = _tick(2000.5, source=FeedSource.METALS_API, quality=TickQuality.GOOD)
    records = eng.detect_arbitrage({a.source: a, b.source: b, c.source: c})
    pairs = {(r["source_a"], r["source_b"]) for r in records}
    assert pairs == {
        (FeedSource.GOLDAPI.value, FeedSource.METALS_DEV.value),
        (FeedSource.METALS_DEV.value, FeedSource.METALS_API.value),
    }
    first = next(r for r in records if r["source_b"] == FeedSource.METALS_DEV.value)
    assert first["price_a"] == 2000.0
    assert first["price_b"] == 2010.0
    assert first["diff_pct"] == pytest.approx(10.0 / 2005.0 * 100, abs=1e-3)
    assert first["threshold_pct"] == round(dqe_module.ARBITRAGE_THRESHOLD_PCT * 100, 4)


def test_arbitrage_needs_two_valid_sources(eng):
    a = _tick(2000.0, source=FeedSource.GOLDAPI, quality=TickQuality.GOOD)
    assert eng.detect_arbitrage({a.source: a}) == []
    bad = _tick(2100.0, source=FeedSource.METALS_DEV, quality=TickQuality.REJECTED)
    assert eng.detect_arbitrage({a.source: a, bad.source: bad}) == []


# ── ML anomaly scoring ───────────────────────────────────────────────────────


def test_ml_score_is_zero_without_enough_samples(eng):
    _feed(eng, 5)
    assert eng.compute_ml_anomaly_score(FeedSource.GOLDAPI) == 0.0
    assert eng.get_all_ml_anomaly_scores() == {}
    assert eng.compute_ml_anomaly_score("unknown") == 0.0  # type: ignore[arg-type]


def test_ml_score_is_a_bounded_number_and_the_model_is_cached(eng):
    _feed(eng, 60)
    score = eng.compute_ml_anomaly_score(FeedSource.GOLDAPI)
    assert 0.0 <= score <= 1.0
    model = eng._if_model_goldapi  # type: ignore[attr-defined]
    eng.compute_ml_anomaly_score(FeedSource.GOLDAPI)
    assert eng._if_model_goldapi is model  # type: ignore[attr-defined]  # not retrained between intervals
    assert eng._if_count_goldapi == 2  # type: ignore[attr-defined]
    assert set(eng.get_all_ml_anomaly_scores()) == {FeedSource.GOLDAPI.value}


def test_ml_score_degrades_to_zero_when_sklearn_is_missing(eng, monkeypatch):
    _feed(eng, 60)

    def boom(name):
        raise ImportError(name)

    monkeypatch.setattr(dqe_module.importlib, "import_module", boom)
    assert eng.compute_ml_anomaly_score(FeedSource.GOLDAPI) == 0.0


def test_ml_score_degrades_to_zero_when_the_model_fails(eng, monkeypatch):
    _feed(eng, 60)

    class Broken:
        def __init__(self, **_kwargs):
            pass

        def fit(self, _x):
            raise RuntimeError("fit failed")

    class FakeModule:
        IsolationForest = Broken

    monkeypatch.setattr(dqe_module.importlib, "import_module", lambda _name: FakeModule)
    assert eng.compute_ml_anomaly_score(FeedSource.GOLDAPI) == 0.0
