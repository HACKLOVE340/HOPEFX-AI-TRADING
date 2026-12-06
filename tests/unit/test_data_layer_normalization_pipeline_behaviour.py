# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Behaviour of data_layer.normalization.pipeline.NormalizationPipeline.

Covers the tick path (UTC, rounding, spread floor, confidence clamp and, above
all, that provenance survives the rebuild), the OHLCV path, bar helpers,
outlier flagging, tick alignment, causal scaling and gap detection.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from data_layer.normalization.pipeline import NormalizationPipeline
from data_layer.types import FeedSource, GoldTick, TickQuality

pytestmark = pytest.mark.unit

PROVENANCE = {
    "is_synthetic": True,
    "source_type": "synthetic",
    "source_id": "local_price_feed",
    "environment": "development",
    "data_quality": "synthetic",
}


def _tick(bid=2000.0, ask=2000.5, mid=2000.25, *, ts=None, confidence=1.0, **extra) -> GoldTick:
    return GoldTick(
        symbol="XAU_USD",
        timestamp=ts or datetime(2026, 1, 5, 12, 0, 0, tzinfo=UTC),
        bid=bid,
        ask=ask,
        mid=mid,
        source=FeedSource.GOLDAPI,
        quality=TickQuality.GOOD,
        confidence=confidence,
        **extra,
    )


@pytest.fixture
def pipe() -> NormalizationPipeline:
    return NormalizationPipeline()


def _ohlcv(n=60, start="2026-01-01", freq="1h") -> pd.DataFrame:
    idx = pd.date_range(start, periods=n, freq=freq, tz="UTC")
    close = 2000.0 + np.arange(n) * 0.5
    return pd.DataFrame(
        {
            "open": close - 0.2,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "volume": np.full(n, 10.0),
        },
        index=idx,
    )


# ── ticks ────────────────────────────────────────────────────────────────────


def test_clean_tick_is_returned_unchanged(pipe):
    tick = _tick()
    assert pipe.normalize_tick(tick) is tick


def test_naive_timestamp_becomes_utc_and_everything_else_is_kept(pipe):
    naive = datetime(2026, 1, 5, 12, 0, 0)
    out = pipe.normalize_tick(_tick(ts=naive))
    assert out.timestamp == datetime(2026, 1, 5, 12, 0, 0, tzinfo=UTC)
    assert out.timestamp.utcoffset() == timedelta(0)
    assert (out.bid, out.ask, out.mid) == (2000.0, 2000.5, 2000.25)


def test_prices_are_rounded_and_mid_recomputed_from_bid_ask(pipe):
    out = pipe.normalize_tick(_tick(bid=2000.123456, ask=2000.654321, mid=1.0))
    assert out.bid == 2000.1235
    assert out.ask == 2000.6543
    assert out.mid == round((2000.1235 + 2000.6543) / 2, 4)
    assert out.spread == round(2000.6543 - 2000.1235, 4)


def test_spread_below_the_floor_is_widened_around_the_mid(pipe):
    out = pipe.normalize_tick(_tick(bid=2000.0, ask=2000.0, mid=2000.0))
    assert out.bid == 1999.995
    assert out.ask == 2000.005
    assert out.mid == 2000.0
    assert out.spread == 0.01


def test_confidence_is_clamped_to_the_unit_interval(pipe):
    assert pipe.normalize_tick(_tick(confidence=7.0)).confidence == 1.0
    assert pipe.normalize_tick(_tick(confidence=-3.0)).confidence == 0.0


def test_synthetic_provenance_survives_a_changed_tick(pipe):
    tick = _tick(bid=2000.123456, ask=2000.654321, confidence=9.0, **PROVENANCE)
    out = pipe.normalize_tick(tick)
    assert out is not tick  # something did change, so a rebuild happened
    assert out.is_synthetic is True
    assert out.source_type == "synthetic"
    assert out.source_id == "local_price_feed"
    assert out.environment == "development"
    assert out.data_quality == "synthetic"
    assert out.lineage_id == tick.lineage_id
    assert out.source is FeedSource.GOLDAPI
    assert out.quality is TickQuality.GOOD


def test_real_tick_stays_non_synthetic_through_a_rebuild(pipe):
    out = pipe.normalize_tick(_tick(bid=2000.123456, ask=2000.654321))
    assert out.is_synthetic is False
    assert out.source_type is None


def test_batch_preserves_order_and_provenance(pipe):
    ticks = [_tick(bid=2000.1234567, ask=2000.7, **PROVENANCE), _tick(), _tick(bid=1999.0, ask=1999.0, mid=1999.0)]
    out = pipe.normalize_ticks_batch(ticks)
    assert len(out) == 3
    assert [t.is_synthetic for t in out] == [True, False, False]
    assert out[0].bid == 2000.1235
    assert out[1] is ticks[1]
    assert out[2].spread == 0.01
    assert pipe.normalize_ticks_batch([]) == []


# ── OHLCV ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("empty", [None, pd.DataFrame()])
def test_empty_ohlcv_gives_an_empty_frame(pipe, empty):
    assert pipe.normalize_ohlcv(empty).empty


def test_missing_price_columns_give_an_empty_frame(pipe):
    df = _ohlcv().drop(columns=["high"])
    assert pipe.normalize_ohlcv(df).empty


def test_aliased_columns_and_missing_volume_are_normalised(pipe):
    df = _ohlcv().rename(columns={"open": "Open", "high": "High", "low": "Low", "close": "Adj Close"})
    df = df.drop(columns=["volume"])
    out = pipe.normalize_ohlcv(df)
    assert {"open", "high", "low", "close", "volume", "log_return", "log_volume", "gap_flag", "ohlcv_valid"} <= set(
        out.columns
    )
    assert (out["volume"] == 0.0).all()
    assert (out["log_volume"] == 0.0).all()
    assert len(out) == 60


def test_outputs_are_sorted_deduplicated_and_utc(pipe):
    df = _ohlcv(10)
    dup = df.iloc[[3]].copy()
    dup["close"] = 2222.0
    dup["high"] = 2223.0
    shuffled = pd.concat([df.iloc[::-1], dup])
    out = pipe.normalize_ohlcv(shuffled)
    assert len(out) == 10
    assert out.index.is_monotonic_increasing
    assert str(out.index.tz) == "UTC"
    # keep="last": the duplicate row appended last wins for that timestamp
    assert out.loc[df.index[3], "close"] == 2222.0


def test_naive_index_is_localised_to_utc(pipe):
    df = _ohlcv(5)
    df.index = df.index.tz_localize(None)
    out = pipe.normalize_ohlcv(df)
    assert str(out.index.tz) == "UTC"
    assert out.index[0] == pd.Timestamp("2026-01-01 00:00", tz="UTC")


def test_timestamp_column_becomes_the_index(pipe):
    df = _ohlcv(5).reset_index(drop=True)
    df["timestamp"] = pd.date_range("2026-02-01", periods=5, freq="1h", tz="UTC")
    out = pipe.normalize_ohlcv(df)
    assert out.index[0] == pd.Timestamp("2026-02-01", tz="UTC")
    assert "timestamp" not in out.columns


def test_string_index_is_parsed_and_unparseable_index_is_refused(pipe):
    df = _ohlcv(3)
    df.index = ["2026-03-01 00:00", "2026-03-01 01:00", "2026-03-01 02:00"]
    out = pipe.normalize_ohlcv(df)
    assert len(out) == 3
    assert out.index[0] == pd.Timestamp("2026-03-01", tz="UTC")

    bad = _ohlcv(3)
    bad.index = ["not-a-date", "also-not", "nope"]
    assert pipe.normalize_ohlcv(bad).empty


def test_bars_at_or_below_the_price_floor_are_dropped(pipe):
    df = _ohlcv(10)
    df.iloc[2, df.columns.get_loc("close")] = 50.0
    df.iloc[3, df.columns.get_loc("close")] = float("nan")
    out = pipe.normalize_ohlcv(df)
    assert len(out) == 8
    assert df.index[2] not in out.index
    assert df.index[3] not in out.index

    low = _ohlcv(5)
    low["close"] = 10.0
    assert pipe.normalize_ohlcv(low).empty


def test_high_low_are_repaired_around_open_and_close(pipe):
    df = _ohlcv(5)
    df.iloc[1, df.columns.get_loc("high")] = 1500.0  # below open/close
    df.iloc[1, df.columns.get_loc("low")] = 9000.0  # above open/close
    out = pipe.normalize_ohlcv(df)
    row = out.iloc[1]
    assert row["high"] == max(row["open"], row["close"])
    assert row["low"] == min(row["open"], row["close"])
    assert (out["high"] >= out["low"]).all()


def test_derived_columns_are_causal_and_correct(pipe):
    df = _ohlcv(30)
    df["volume"] = 3.0
    df.iloc[10, df.columns.get_loc("volume")] = -5.0
    out = pipe.normalize_ohlcv(df)
    assert out["log_return"].iloc[0] == 0.0
    assert out["log_return"].iloc[1] == pytest.approx(math.log(out["close"].iloc[1] / out["close"].iloc[0]))
    assert out["volume"].iloc[10] == 0.0  # negative volume clipped
    assert out["log_volume"].iloc[0] == pytest.approx(math.log1p(3.0))
    assert (out["ohlcv_valid"] == 1).all()
    assert set(out["gap_flag"].unique()) <= {0, 1}


def test_a_price_jump_between_bars_sets_the_gap_flag(pipe):
    df = _ohlcv(30)
    df.iloc[20:, df.columns.get_loc("open")] += 100.0
    df.iloc[20:, df.columns.get_loc("high")] += 100.0
    df.iloc[20:, df.columns.get_loc("close")] += 100.0
    df.iloc[20:, df.columns.get_loc("low")] += 100.0
    out = pipe.normalize_ohlcv(df)
    assert out["gap_flag"].iloc[20] == 1
    assert out["gap_flag"].iloc[:10].sum() == 0


def test_shape_validation(pipe):
    good = pipe.normalize_ohlcv(_ohlcv(60))
    assert pipe.validate_ohlcv_shape(good, min_bars=50) is True
    assert pipe.validate_ohlcv_shape(good, min_bars=100) is False
    assert pipe.validate_ohlcv_shape(None) is False
    assert pipe.validate_ohlcv_shape(pd.DataFrame()) is False
    assert pipe.validate_ohlcv_shape(good.drop(columns=["log_return"]), min_bars=10) is False
    mostly_bad = good.copy()
    mostly_bad.iloc[:15, mostly_bad.columns.get_loc("ohlcv_valid")] = 0
    assert pipe.validate_ohlcv_shape(mostly_bad, min_bars=50) is True  # 45 valid >= 80% of 50
    mostly_bad.iloc[:25, mostly_bad.columns.get_loc("ohlcv_valid")] = 0
    assert pipe.validate_ohlcv_shape(mostly_bad, min_bars=50) is False  # 35 valid < 40


# ── single bars and tick aggregation ─────────────────────────────────────────


def test_normalize_bar_valid_bar_with_previous_close(pipe):
    bar = {"open": 2000.0, "high": 2010.0, "low": 1995.0, "close": 2005.0, "volume": 9.0}
    out = pipe.normalize_bar(bar, prev_close=2000.0)
    assert out["ohlcv_valid"] == 1
    assert out["log_return"] == pytest.approx(math.log(2005.0 / 2000.0))
    assert out["log_volume"] == pytest.approx(math.log1p(9.0))
    assert out["gap_flag"] == 0
    assert out["close"] == 2005.0
    assert "log_return" not in bar  # the input is not mutated


def test_normalize_bar_flags_a_large_move_and_invalid_geometry(pipe):
    big = pipe.normalize_bar({"open": 2000.0, "high": 2100.0, "low": 1990.0, "close": 2050.0, "volume": 1.0}, 2000.0)
    assert big["gap_flag"] == 1
    bad = pipe.normalize_bar({"open": 2000.0, "high": 1990.0, "low": 1980.0, "close": 2005.0, "volume": 1.0})
    assert bad["ohlcv_valid"] == 0
    assert bad["log_return"] == 0.0
    neg = pipe.normalize_bar({"open": 2000.0, "high": 2010.0, "low": 1990.0, "close": 2005.0, "volume": -1.0})
    assert neg["ohlcv_valid"] == 0
    assert neg["log_volume"] == 0.0


def test_normalize_tick_to_bar_aggregates_mids(pipe):
    ticks = [{"mid": 2000.0, "volume": 2.0}, {"mid": 2004.0}, {"mid": 1998.0, "volume": 3.0}, {"mid": 0.0}]
    bar = pipe.normalize_tick_to_bar(ticks, prev_close=2000.0)
    assert bar is not None
    assert (bar["open"], bar["high"], bar["low"], bar["close"]) == (2000.0, 2004.0, 1998.0, 1998.0)
    assert bar["volume"] == 2.0 + 1.0 + 3.0 + 1.0
    assert bar["log_return"] == pytest.approx(math.log(1998.0 / 2000.0))


def test_normalize_tick_to_bar_with_nothing_usable_is_none(pipe):
    assert pipe.normalize_tick_to_bar([]) is None
    assert pipe.normalize_tick_to_bar([{"mid": 0.0}, {"mid": -1.0}]) is None
    only_close = pipe.normalize_tick_to_bar([{"close": 2001.0}])
    assert only_close is not None
    assert only_close["close"] == 2001.0


def test_tick_to_ohlcv_aggregates_valid_ticks_and_drops_invalid(pipe, monkeypatch):
    # fixed, old timestamps: switch the age budget off so only quality decides validity
    monkeypatch.setenv("DQE_STALE_THRESHOLD_S", "0")
    now = datetime(2026, 1, 5, 10, 0, 0, tzinfo=UTC)

    def mk(minutes, mid, quality=TickQuality.GOOD):
        return GoldTick(
            symbol="XAU_USD",
            timestamp=now + timedelta(minutes=minutes),
            bid=mid - 0.25,
            ask=mid + 0.25,
            mid=mid,
            source=FeedSource.GOLDAPI,
            quality=quality,
        )

    ticks = [mk(1, 2000.0), mk(10, 2006.0), mk(20, 2003.0), mk(30, 9999.0, TickQuality.REJECTED)]
    out = pipe.tick_to_ohlcv(ticks, timeframe_minutes=60)
    assert len(out) == 1
    row = out.iloc[0]
    assert (row["open"], row["high"], row["low"], row["close"]) == (2000.0, 2006.0, 2000.0, 2003.0)
    assert row["volume"] == 3.0  # one unit per valid tick, never fabricated
    assert pipe.tick_to_ohlcv([]).empty
    assert pipe.tick_to_ohlcv([mk(1, 2000.0, TickQuality.REJECTED)]).empty


# ── outliers ─────────────────────────────────────────────────────────────────


def _outlier_frame() -> pd.DataFrame:
    n = 150
    idx = pd.date_range("2026-01-01", periods=n, freq="1h", tz="UTC")
    close = 2000.0 + (np.arange(n) % 5) * 0.1
    close[120] = 2500.0
    return pd.DataFrame({"close": close}, index=idx)


def test_flag_outlier_bars_marks_only_the_spike(pipe):
    flagged = pipe.flag_outlier_bars(_outlier_frame())
    assert list(np.flatnonzero(flagged["close_outlier"].to_numpy())) == [120]
    assert flagged["close_outlier"].iloc[:100].sum() == 0  # no history yet


def test_remove_outlier_bars_drops_the_spike_and_the_flag_column(pipe):
    df = _outlier_frame()
    clean = pipe.remove_outlier_bars(df)
    assert len(clean) == len(df) - 1
    assert df.index[120] not in clean.index
    assert "close_outlier" not in clean.columns
    assert clean["close"].max() < 2001.0


def test_outlier_helpers_pass_through_unusable_input(pipe):
    assert pipe.flag_outlier_bars(None) is None
    empty = pd.DataFrame()
    assert pipe.flag_outlier_bars(empty) is empty
    df = _outlier_frame()
    assert pipe.flag_outlier_bars(df, column="nope") is df
    assert pipe.remove_outlier_bars(df, column="nope") is df


# ── tick alignment ───────────────────────────────────────────────────────────


def _tick_frame() -> pd.DataFrame:
    idx = pd.DatetimeIndex(
        [
            "2026-01-05 10:05",
            "2026-01-05 10:20",
            "2026-01-05 10:40",
            "2026-01-05 12:10",
            "2026-01-05 12:50",
        ],
        tz="UTC",
    )
    return pd.DataFrame(
        {"mid": [2000.0, 2004.0, 2002.0, 2010.0, 2008.0], "volume": [1.0, 2.0, 3.0, 4.0, 5.0]}, index=idx
    )


def test_align_ticks_to_bars_fills_the_gap_and_flags_it_synthetic(pipe):
    out = pipe.align_ticks_to_bars(_tick_frame(), timeframe_minutes=60)
    assert list(out.index.hour) == [10, 11, 12]
    assert out["synthetic"].tolist() == [0, 1, 0]
    first = out.iloc[0]
    assert (first["open"], first["high"], first["low"], first["close"]) == (2000.0, 2004.0, 2000.0, 2002.0)
    assert first["volume"] == 6.0
    filled = out.iloc[1]
    assert filled["open"] == filled["high"] == filled["low"] == filled["close"] == 2002.0
    assert filled["volume"] == 0.0


def test_align_ticks_to_bars_without_fill_keeps_the_gap_bar_unpriced(pipe):
    out = pipe.align_ticks_to_bars(_tick_frame(), timeframe_minutes=60, fill_gaps=False)
    # the empty 11:00 bar has no close, so it is dropped before normalisation
    assert list(out.index.hour) == [10, 12]
    assert out["synthetic"].tolist() == [0, 0]


def test_align_ticks_to_bars_unit_volume_when_no_volume_column(pipe):
    out = pipe.align_ticks_to_bars(_tick_frame()[["mid"]], timeframe_minutes=60, volume_col=None)
    assert out["volume"].tolist() == [3.0, 0.0, 2.0]


def test_align_ticks_to_bars_refuses_bad_input(pipe):
    assert pipe.align_ticks_to_bars(None).empty
    assert pipe.align_ticks_to_bars(pd.DataFrame()).empty
    assert pipe.align_ticks_to_bars(_tick_frame().reset_index(drop=True)).empty
    assert pipe.align_ticks_to_bars(_tick_frame(), price_col="absent").empty
    below_floor = _tick_frame()
    below_floor["mid"] = 10.0
    assert pipe.align_ticks_to_bars(below_floor).empty


# ── scaling and gaps ─────────────────────────────────────────────────────────


def test_zscore_scaling_is_causal(pipe):
    n = 60
    idx = pd.date_range("2026-01-01", periods=n, freq="1h", tz="UTC")
    values = np.sin(np.arange(n)) * 5.0 + 100.0
    df = pd.DataFrame({"x": values, "gap_flag": 0}, index=idx)
    out = pipe.scale_features(df, window=30, min_periods=10)
    assert "gap_flag_scaled" not in out.columns
    scaled = out["x_scaled"]
    assert (scaled.iloc[:10] == 0.0).all()  # not enough history yet
    expected = (values[40] - values[10:40].mean()) / values[10:40].std(ddof=1)
    assert scaled.iloc[40] == pytest.approx(expected)
    # changing the future must not change the past
    altered = df.copy()
    altered.iloc[50:, 0] = 9999.0
    again = pipe.scale_features(altered, window=30, min_periods=10)
    assert again["x_scaled"].iloc[:50].tolist() == scaled.iloc[:50].tolist()


def test_minmax_scaling_stays_in_range_and_unknown_method_raises(pipe):
    n = 60
    idx = pd.date_range("2026-01-01", periods=n, freq="1h", tz="UTC")
    df = pd.DataFrame({"x": np.arange(n, dtype=float), "y": np.sin(np.arange(n))}, index=idx)
    out = pipe.scale_features(df, columns=["x", "absent"], method="minmax", window=20, min_periods=5)
    assert "y_scaled" not in out.columns
    # x rises by 1 per bar, so each bar sits just above the window before it
    assert out["x_scaled"].iloc[30] == pytest.approx((30 - 10) / (29 - 10))
    assert (out["x_scaled"].iloc[:5] == 0.0).all()
    with pytest.raises(ValueError, match="Unknown scaling method"):
        pipe.scale_features(df, method="robust")
    assert pipe.scale_features(None) is None
    empty = pd.DataFrame()
    assert pipe.scale_features(empty) is empty


def test_detect_gaps_flags_session_opens_but_never_the_first_bar(pipe):
    df = _ohlcv(10)
    for col in ("open", "high", "low", "close"):
        df.iloc[5:, df.columns.get_loc(col)] += 30.0  # 1.5% jump at bar 5
    gaps = pipe.detect_gaps(df)
    assert gaps.tolist() == [False] * 5 + [True] + [False] * 4
    assert not pipe.detect_gaps(df, threshold_pct=5.0).any()
    missing = pipe.detect_gaps(pd.DataFrame({"x": [1, 2]}))
    assert missing.tolist() == [False, False]
    assert len(pipe.detect_gaps(pd.DataFrame())) == 0
