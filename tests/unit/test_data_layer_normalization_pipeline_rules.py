"""Rules of ``data_layer.normalization.pipeline.NormalizationPipeline``.

Each test drives the real pipeline and asserts the value it returns: tick
rounding and spread floor, provenance surviving a rebuild, and the OHLCV
cleaning rules (aliases, ordering, duplicates, price floor, integrity,
volume, gaps, returns) plus the helpers built on them.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from data_layer.normalization.pipeline import NormalizationPipeline, normalization_pipeline
from data_layer.types import FeedSource, GoldTick, TickQuality

UTC = timezone.utc
PIPE = NormalizationPipeline()


def _tick(**kw) -> GoldTick:
    base = {
        "symbol": "XAU_USD",
        "timestamp": datetime(2026, 1, 5, 12, 0, 0, tzinfo=UTC),
        "bid": 2000.0,
        "ask": 2000.5,
        "mid": 2000.25,
        "source": FeedSource.GOLDAPI,
    }
    base.update(kw)
    return GoldTick(**base)


def _bars(n: int = 60, start: float = 2000.0) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=n, freq="1h", tz="UTC")
    close = start + np.arange(n, dtype=float)
    return pd.DataFrame(
        {
            "open": close - 0.5,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "volume": np.full(n, 10.0),
        },
        index=idx,
    )


# ── tick normalisation ───────────────────────────────────────────────────────


def test_module_singleton_is_a_pipeline() -> None:
    assert isinstance(normalization_pipeline, NormalizationPipeline)


def test_clean_tick_comes_back_as_the_same_object() -> None:
    tick = _tick()
    assert PIPE.normalize_tick(tick) is tick


def test_naive_timestamp_becomes_utc() -> None:
    tick = _tick(timestamp=datetime(2026, 1, 5, 12, 0, 0))
    out = PIPE.normalize_tick(tick)
    assert out.timestamp == datetime(2026, 1, 5, 12, 0, 0, tzinfo=UTC)
    assert out.timestamp.utcoffset() == timedelta(0)


def test_prices_are_rounded_to_four_decimals() -> None:
    out = PIPE.normalize_tick(_tick(bid=2000.123456, ask=2000.623456, mid=2000.373456))
    assert out.bid == 2000.1235
    assert out.ask == 2000.6235
    assert out.mid == 2000.3735
    assert out.spread == 0.5


def test_spread_below_floor_is_widened_around_the_mid() -> None:
    out = PIPE.normalize_tick(_tick(bid=2000.0, ask=2000.0, mid=2000.0))
    assert out.bid == pytest.approx(1999.995)
    assert out.ask == pytest.approx(2000.005)
    assert out.mid == pytest.approx(2000.0)
    assert out.spread == pytest.approx(0.01)


def test_mid_is_recomputed_from_bid_and_ask() -> None:
    out = PIPE.normalize_tick(_tick(bid=2000.0, ask=2001.0, mid=1234.0))
    assert out.mid == 2000.5


@pytest.mark.parametrize(("raw", "expected"), [(1.7, 1.0), (-0.4, 0.0), (0.25, 0.25)])
def test_confidence_is_clamped_to_unit_interval(raw: float, expected: float) -> None:
    assert PIPE.normalize_tick(_tick(confidence=raw)).confidence == expected


def test_provenance_survives_a_rebuild() -> None:
    tick = _tick(
        timestamp=datetime(2026, 1, 5, 12, 0, 0),  # naive: forces a rebuild
        is_synthetic=True,
        source_type="synthetic",
        source_id="fixture-1",
        environment="test",
        data_quality="synthetic_contributor",
        quality=TickQuality.GOOD,
    )
    out = PIPE.normalize_tick(tick)
    assert out is not tick
    assert out.is_synthetic is True
    assert out.source_type == "synthetic"
    assert out.source_id == "fixture-1"
    assert out.environment == "test"
    assert out.data_quality == "synthetic_contributor"
    assert out.quality == TickQuality.GOOD
    assert out.lineage_id == tick.lineage_id


def test_batch_keeps_order_and_length() -> None:
    ticks = [_tick(bid=2000.0 + i, ask=2000.5 + i, mid=2000.25 + i, confidence=2.0) for i in range(3)]
    out = PIPE.normalize_ticks_batch(ticks)
    assert [t.bid for t in out] == [2000.0, 2001.0, 2002.0]
    assert [t.confidence for t in out] == [1.0, 1.0, 1.0]
    assert PIPE.normalize_ticks_batch([]) == []


# ── OHLCV normalisation ──────────────────────────────────────────────────────


def test_empty_and_none_frames_normalise_to_empty() -> None:
    assert PIPE.normalize_ohlcv(None).empty  # type: ignore[arg-type]
    assert PIPE.normalize_ohlcv(pd.DataFrame()).empty


def test_missing_required_columns_returns_empty_and_warns(caplog: pytest.LogCaptureFixture) -> None:
    df = _bars(5).drop(columns=["low"])
    with caplog.at_level(logging.WARNING, logger="data_layer.normalization.pipeline"):
        out = PIPE.normalize_ohlcv(df)
    assert out.empty
    assert "missing columns {'low'}" in caplog.text


def test_capitalised_aliases_are_renamed() -> None:
    df = _bars(5).rename(columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"})
    out = PIPE.normalize_ohlcv(df)
    assert list(out["close"]) == [2000.0, 2001.0, 2002.0, 2003.0, 2004.0]
    assert {"open", "high", "low", "close", "volume"} <= set(out.columns)


def test_timestamp_column_becomes_a_utc_index() -> None:
    df = _bars(5).reset_index(drop=True)
    df["timestamp"] = [f"2026-01-01 0{i}:00:00" for i in range(5)]
    out = PIPE.normalize_ohlcv(df)
    assert str(out.index.tz) == "UTC"
    assert out.index[0] == pd.Timestamp("2026-01-01 00:00:00", tz="UTC")
    assert "timestamp" not in out.columns


def test_unparseable_index_returns_empty_and_warns(caplog: pytest.LogCaptureFixture) -> None:
    df = _bars(3)
    df.index = ["not-a-date", "also-bad", "nope"]
    with caplog.at_level(logging.WARNING, logger="data_layer.normalization.pipeline"):
        out = PIPE.normalize_ohlcv(df)
    assert out.empty
    assert "cannot parse timestamp index" in caplog.text


def test_naive_index_is_localised_and_aware_index_converted_to_utc() -> None:
    naive = _bars(3)
    naive.index = naive.index.tz_localize(None)
    assert str(PIPE.normalize_ohlcv(naive).index.tz) == "UTC"

    aware = _bars(3)
    aware.index = aware.index.tz_convert("Asia/Tokyo")
    out = PIPE.normalize_ohlcv(aware)
    assert str(out.index.tz) == "UTC"
    assert out.index[0] == pd.Timestamp("2026-01-01 00:00:00", tz="UTC")


def test_rows_are_sorted_and_duplicates_keep_the_last_bar() -> None:
    df = _bars(4)
    shuffled = df.iloc[[2, 0, 3, 1]].copy()
    dup = df.iloc[[1]].copy()
    dup["close"] = 2500.0
    dup["high"] = 2501.0
    out = PIPE.normalize_ohlcv(pd.concat([shuffled, dup]))
    assert out.index.is_monotonic_increasing
    assert len(out) == 4
    assert out.loc[df.index[1], "close"] == 2500.0


def test_bars_at_or_below_the_price_floor_are_dropped() -> None:
    df = _bars(4)
    df.iloc[1, df.columns.get_loc("close")] = 50.0
    df.iloc[2, df.columns.get_loc("close")] = -5.0
    out = PIPE.normalize_ohlcv(df)
    assert list(out.index) == [df.index[0], df.index[3]]


def test_all_bars_below_floor_gives_empty_frame() -> None:
    df = _bars(3)
    df["close"] = 10.0
    assert PIPE.normalize_ohlcv(df).empty


def test_high_and_low_are_repaired_to_cover_open_and_close() -> None:
    df = _bars(3)
    df.iloc[0, df.columns.get_loc("high")] = 1900.0  # below open/close
    df.iloc[1, df.columns.get_loc("low")] = 2500.0  # above open/close
    out = PIPE.normalize_ohlcv(df)
    row0, row1 = out.iloc[0], out.iloc[1]
    assert row0["high"] == max(row0["open"], row0["close"])
    assert row1["low"] == min(row1["open"], row1["close"])
    assert (out["high"] >= out["low"]).all()


def test_volume_is_clipped_filled_and_logged() -> None:
    df = _bars(3)
    df["volume"] = [-4.0, np.nan, 9.0]
    out = PIPE.normalize_ohlcv(df)
    assert list(out["volume"]) == [0.0, 0.0, 9.0]
    assert out["log_volume"].iloc[2] == pytest.approx(math.log1p(9.0))


def test_missing_volume_column_defaults_to_zero() -> None:
    out = PIPE.normalize_ohlcv(_bars(3).drop(columns=["volume"]))
    assert list(out["volume"]) == [0.0, 0.0, 0.0]


def test_log_return_is_causal_and_first_bar_is_zero() -> None:
    out = PIPE.normalize_ohlcv(_bars(3))
    assert out["log_return"].iloc[0] == 0.0
    assert out["log_return"].iloc[1] == pytest.approx(math.log(2001.0 / 2000.0))
    assert out["log_return"].iloc[2] == pytest.approx(math.log(2002.0 / 2001.0))


def test_valid_bars_are_flagged_valid() -> None:
    out = PIPE.normalize_ohlcv(_bars(5))
    assert list(out["ohlcv_valid"]) == [1, 1, 1, 1, 1]


def test_a_large_open_gap_is_flagged() -> None:
    n = 8
    df = _bars(n)
    close = np.full(n, 2000.0)
    df["close"] = close
    df["open"] = close
    df["high"] = close + 1
    df["low"] = close - 1
    df.iloc[6, df.columns.get_loc("open")] = 2100.0
    df.iloc[6, df.columns.get_loc("high")] = 2101.0
    out = PIPE.normalize_ohlcv(df)
    assert list(out["gap_flag"]) == [0, 0, 0, 0, 0, 0, 1, 0]


def test_input_frame_is_not_mutated() -> None:
    df = _bars(3).rename(columns={"close": "Close"})
    before = df.copy()
    PIPE.normalize_ohlcv(df)
    pd.testing.assert_frame_equal(df, before)


# ── validate_ohlcv_shape ─────────────────────────────────────────────────────


def test_shape_check_accepts_a_long_clean_frame() -> None:
    assert PIPE.validate_ohlcv_shape(PIPE.normalize_ohlcv(_bars(60))) is True


def test_shape_check_refuses_none_empty_short_and_incomplete_frames() -> None:
    clean = PIPE.normalize_ohlcv(_bars(60))
    assert PIPE.validate_ohlcv_shape(None) is False  # type: ignore[arg-type]
    assert PIPE.validate_ohlcv_shape(pd.DataFrame()) is False
    assert PIPE.validate_ohlcv_shape(clean.iloc[:10]) is False
    assert PIPE.validate_ohlcv_shape(clean.drop(columns=["log_return"])) is False


def test_shape_check_requires_eighty_percent_valid_bars() -> None:
    clean = PIPE.normalize_ohlcv(_bars(60))
    clean["ohlcv_valid"] = 0
    clean.iloc[:39, clean.columns.get_loc("ohlcv_valid")] = 1  # 39 < 0.8 * 50
    assert PIPE.validate_ohlcv_shape(clean, min_bars=50) is False
    clean.iloc[:40, clean.columns.get_loc("ohlcv_valid")] = 1  # 40 == 0.8 * 50
    assert PIPE.validate_ohlcv_shape(clean, min_bars=50) is True


# ── single bars and tick aggregation ─────────────────────────────────────────


def test_normalize_bar_valid_bar_with_previous_close() -> None:
    bar = {"open": 2000.0, "high": 2002.0, "low": 1999.0, "close": 2001.0, "volume": 5.0}
    out = PIPE.normalize_bar(bar, prev_close=2000.0)
    assert out["ohlcv_valid"] == 1
    assert out["log_volume"] == pytest.approx(math.log1p(5.0))
    assert out["log_return"] == pytest.approx(math.log(2001.0 / 2000.0))
    assert out["gap_flag"] == 0
    assert out["close"] == 2001.0
    assert "log_return" not in bar  # input dict untouched


def test_normalize_bar_without_previous_close_has_zero_return() -> None:
    bar = {"open": 2000.0, "high": 2002.0, "low": 1999.0, "close": 2001.0, "volume": 5.0}
    out = PIPE.normalize_bar(bar)
    assert out["log_return"] == 0.0
    assert out["gap_flag"] == 0


def test_normalize_bar_flags_a_large_move_as_a_gap() -> None:
    bar = {"open": 2000.0, "high": 2030.0, "low": 1999.0, "close": 2020.0, "volume": 1.0}
    out = PIPE.normalize_bar(bar, prev_close=2000.0)
    assert out["gap_flag"] == 1


@pytest.mark.parametrize(
    "bar",
    [
        {"open": 2000.0, "high": 1990.0, "low": 1980.0, "close": 2001.0, "volume": 1.0},  # high < close
        {"open": 2000.0, "high": 2002.0, "low": 2000.5, "close": 2001.0, "volume": 1.0},  # low > open
        {"open": 2000.0, "high": 2002.0, "low": 1999.0, "close": 2001.0, "volume": -1.0},  # negative volume
        {"open": 0.0, "high": 2002.0, "low": 1999.0, "close": 2001.0, "volume": 1.0},  # zero open
        {},  # nothing at all
    ],
)
def test_normalize_bar_marks_bad_bars_invalid(bar: dict) -> None:
    assert PIPE.normalize_bar(bar)["ohlcv_valid"] == 0


def test_normalize_bar_negative_volume_logs_as_zero() -> None:
    bar = {"open": 2000.0, "high": 2002.0, "low": 1999.0, "close": 2001.0, "volume": -1.0}
    assert PIPE.normalize_bar(bar)["log_volume"] == 0.0


def test_tick_dicts_aggregate_into_one_bar() -> None:
    ticks = [{"mid": 2000.0, "volume": 2.0}, {"mid": 2003.0}, {"mid": 1999.0, "volume": 3.0}, {"mid": 2001.0}]
    out = PIPE.normalize_tick_to_bar(ticks, prev_close=2000.0)
    assert out is not None
    assert (out["open"], out["high"], out["low"], out["close"]) == (2000.0, 2003.0, 1999.0, 2001.0)
    assert out["volume"] == 2.0 + 1.0 + 3.0 + 1.0
    assert out["ohlcv_valid"] == 1
    assert out["log_return"] == pytest.approx(math.log(2001.0 / 2000.0))


def test_tick_aggregation_falls_back_to_close_key_and_skips_nonpositive_mids() -> None:
    out = PIPE.normalize_tick_to_bar([{"mid": 0.0}, {"close": 2002.0}, {"mid": -3.0}])
    assert out is not None
    assert out["open"] == out["close"] == 2002.0
    assert out["volume"] == 3.0


def test_tick_aggregation_of_nothing_is_none() -> None:
    assert PIPE.normalize_tick_to_bar([]) is None
    assert PIPE.normalize_tick_to_bar([{"mid": 0.0}, {"mid": -1.0}]) is None


# ── tick_to_ohlcv ────────────────────────────────────────────────────────────


def test_tick_to_ohlcv_aggregates_valid_ticks_into_hourly_bars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DQE_STALE_THRESHOLD_S", "0")  # age is not under test here
    base = datetime(2026, 1, 5, 10, 0, 0, tzinfo=UTC)
    mids = [2000.0, 2004.0, 1998.0, 2002.0]
    stamps = [base, base + timedelta(minutes=20), base + timedelta(minutes=40), base + timedelta(hours=1)]
    ticks = [_tick(timestamp=ts, bid=m - 0.2, ask=m + 0.2, mid=m) for ts, m in zip(stamps, mids, strict=True)]
    out = PIPE.tick_to_ohlcv(ticks, timeframe_minutes=60)
    assert len(out) == 2
    first = out.iloc[0]
    assert (first["open"], first["high"], first["low"], first["close"]) == (2000.0, 2004.0, 1998.0, 1998.0)
    assert first["volume"] == 3.0
    assert out.iloc[1]["close"] == 2002.0


def test_tick_to_ohlcv_ignores_rejected_ticks_and_handles_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DQE_STALE_THRESHOLD_S", "0")
    assert PIPE.tick_to_ohlcv([]).empty
    assert PIPE.tick_to_ohlcv([_tick(quality=TickQuality.REJECTED)]).empty


# ── outliers ─────────────────────────────────────────────────────────────────


def _outlier_frame() -> pd.DataFrame:
    n = 130
    idx = pd.date_range("2026-01-01", periods=n, freq="1h", tz="UTC")
    close = 2000.0 + np.sin(np.arange(n)) * 2.0
    close[120] = 3000.0
    return pd.DataFrame({"close": close}, index=idx)


def test_outlier_bar_is_flagged_but_kept() -> None:
    out = PIPE.flag_outlier_bars(_outlier_frame(), window=100)
    flags = out["close_outlier"]
    assert flags.iloc[120] == 1
    assert int(flags.sum()) == 1
    assert len(out) == 130


def test_warmup_bars_are_never_flagged() -> None:
    df = _outlier_frame()
    df.iloc[50, 0] = 5000.0
    out = PIPE.flag_outlier_bars(df, window=100)
    assert out["close_outlier"].iloc[:100].sum() == 0


def test_flagging_returns_input_unchanged_for_empty_or_unknown_column() -> None:
    empty = pd.DataFrame()
    assert PIPE.flag_outlier_bars(empty) is empty
    df = _outlier_frame()
    assert PIPE.flag_outlier_bars(df, column="nope") is df


def test_remove_outlier_bars_drops_row_and_flag_column() -> None:
    out = PIPE.remove_outlier_bars(_outlier_frame(), window=100)
    assert len(out) == 129
    assert "close_outlier" not in out.columns
    assert out["close"].max() < 2100.0


def test_remove_outlier_bars_returns_input_when_column_missing() -> None:
    df = _outlier_frame()
    assert PIPE.remove_outlier_bars(df, column="nope") is df


# ── tick-to-bar alignment ────────────────────────────────────────────────────


def _tick_frame() -> pd.DataFrame:
    idx = pd.DatetimeIndex(
        [
            "2026-01-05 10:05",
            "2026-01-05 10:35",
            "2026-01-05 12:10",  # nothing in the 11:00 hour
        ],
        tz="UTC",
    )
    return pd.DataFrame({"mid": [2000.0, 2004.0, 2010.0], "volume": [2.0, 3.0, 4.0]}, index=idx)


def test_gap_hours_are_forward_filled_and_marked_synthetic() -> None:
    out = PIPE.align_ticks_to_bars(_tick_frame(), timeframe_minutes=60)
    assert list(out["synthetic"]) == [0, 1, 0]
    assert list(out["close"]) == [2004.0, 2004.0, 2010.0]
    gap = out.iloc[1]
    assert gap["open"] == gap["high"] == gap["low"] == 2004.0
    assert gap["volume"] == 0.0
    assert out.iloc[0]["volume"] == 5.0


def test_alignment_without_gap_fill_drops_the_empty_hour() -> None:
    out = PIPE.align_ticks_to_bars(_tick_frame(), timeframe_minutes=60, fill_gaps=False)
    # The empty hour has no price, so normalisation drops it: only real bars remain.
    assert list(out["synthetic"]) == [0, 0]
    assert list(out["close"]) == [2004.0, 2010.0]


def test_alignment_without_volume_column_counts_ticks() -> None:
    out = PIPE.align_ticks_to_bars(_tick_frame().drop(columns=["volume"]), timeframe_minutes=60)
    assert out.iloc[0]["volume"] == 2.0


def test_alignment_refuses_bad_inputs(caplog: pytest.LogCaptureFixture) -> None:
    assert PIPE.align_ticks_to_bars(None).empty  # type: ignore[arg-type]
    assert PIPE.align_ticks_to_bars(pd.DataFrame()).empty
    with caplog.at_level(logging.WARNING, logger="data_layer.normalization.pipeline"):
        assert PIPE.align_ticks_to_bars(_tick_frame().reset_index(drop=True)).empty
        assert PIPE.align_ticks_to_bars(_tick_frame(), price_col="nope").empty
    assert "index is not DatetimeIndex" in caplog.text
    assert "price column 'nope' not found" in caplog.text


# ── scaling and gap detection ────────────────────────────────────────────────


def test_zscore_scaling_uses_only_past_data() -> None:
    idx = pd.date_range("2026-01-01", periods=30, freq="1h", tz="UTC")
    df = pd.DataFrame({"x": np.arange(30, dtype=float)}, index=idx)
    out = PIPE.scale_features(df, columns=["x"], method="zscore", window=10, min_periods=5)
    assert out["x_scaled"].iloc[:5].tolist() == [0.0] * 5  # not enough history yet
    history = df["x"].iloc[10:20]
    expected = (df["x"].iloc[20] - history.mean()) / history.std()
    assert out["x_scaled"].iloc[20] == pytest.approx(expected)
    assert list(out["x"]) == list(df["x"])  # original preserved


def test_minmax_scaling_is_zero_to_one_against_trailing_range() -> None:
    idx = pd.date_range("2026-01-01", periods=12, freq="1h", tz="UTC")
    df = pd.DataFrame({"x": np.arange(12, dtype=float)}, index=idx)
    out = PIPE.scale_features(df, columns=["x"], method="minmax", window=5, min_periods=5)
    # at t=10 the trailing window holds 5..9, so 10 is (10-5)/(9-5)
    assert out["x_scaled"].iloc[10] == pytest.approx(1.25)
    assert out["x_scaled"].iloc[0] == 0.0


def test_scaling_skips_flag_columns_and_defaults_to_numeric() -> None:
    idx = pd.date_range("2026-01-01", periods=5, freq="1h", tz="UTC")
    df = pd.DataFrame({"x": [1.0, 2, 3, 4, 5], "gap_flag": [0, 0, 1, 0, 0]}, index=idx)
    out = PIPE.scale_features(df, min_periods=2)
    assert "x_scaled" in out.columns
    assert "gap_flag_scaled" not in out.columns


def test_unknown_scaling_method_raises() -> None:
    idx = pd.date_range("2026-01-01", periods=5, freq="1h", tz="UTC")
    df = pd.DataFrame({"x": [1.0, 2, 3, 4, 5]}, index=idx)
    with pytest.raises(ValueError, match="Unknown scaling method: 'median'"):
        PIPE.scale_features(df, columns=["x"], method="median")


def test_scaling_empty_frame_is_returned_as_is() -> None:
    empty = pd.DataFrame()
    assert PIPE.scale_features(empty) is empty


def test_detect_gaps_flags_only_moves_over_the_threshold() -> None:
    idx = pd.date_range("2026-01-01", periods=4, freq="1h", tz="UTC")
    df = pd.DataFrame(
        {"open": [2000.0, 2000.0, 2030.0, 2030.5], "close": [2000.0, 2000.0, 2030.0, 2030.5]},
        index=idx,
    )
    gaps = PIPE.detect_gaps(df, threshold_pct=0.5)
    assert list(gaps) == [False, False, True, False]


def test_detect_gaps_without_columns_is_all_false() -> None:
    idx = pd.date_range("2026-01-01", periods=3, freq="1h", tz="UTC")
    gaps = PIPE.detect_gaps(pd.DataFrame({"x": [1, 2, 3]}, index=idx))
    assert list(gaps) == [False, False, False]
