"""Contract tests for data_layer/validation.py.

This module is the single enforcement point for data leakage and integrity in
the ML pipeline, and until now most of it had no test that failed on a wrong
answer: the OHLCV, feature-matrix, synthetic-bar, tick-spread and
cross-source checks, and the DataValidator bookkeeping. Each test below pins
one documented rule so that a regression in the rule shows up here.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from data_layer.validation import (
    DataValidator,
    NaNLeakError,
    PriceSanityError,
    TemporalOrderError,
    detect_synthetic_bars,
    validate_cross_source_divergence,
    validate_features,
    validate_ohlcv,
    validate_tick_spread,
)


def _ohlcv(closes, *, start="2024-01-01", freq="D", symbol_spread=0.5):
    idx = pd.date_range(start, periods=len(closes), freq=freq)
    c = np.asarray(closes, dtype=float)
    return pd.DataFrame(
        {
            "open": c,
            "high": c + symbol_spread,
            "low": c - symbol_spread,
            "close": c,
            "volume": np.full(len(c), 1000.0),
        },
        index=idx,
    )


# ── validate_ohlcv ────────────────────────────────────────────────────────────


def test_clean_ohlcv_passes_and_is_returned_unchanged():
    df = _ohlcv([1800.0, 1810.0, 1805.0])
    out = validate_ohlcv(df, symbol="XAUUSD", strict=True)
    pd.testing.assert_frame_equal(out, df)


def test_empty_frame_is_returned_as_is():
    df = pd.DataFrame(columns=["open", "high", "low", "close"])
    assert validate_ohlcv(df, symbol="XAUUSD").empty


def test_missing_required_column_refuses_when_strict():
    df = _ohlcv([1800.0, 1810.0]).drop(columns=["close"])
    with pytest.raises(PriceSanityError, match="missing required columns"):
        validate_ohlcv(df, symbol="XAUUSD", strict=True)


def test_missing_required_column_is_logged_not_raised_when_lenient():
    df = _ohlcv([1800.0, 1810.0]).drop(columns=["close"])
    out = validate_ohlcv(df, symbol="XAUUSD", strict=False)
    assert "close" not in out.columns


def test_column_names_are_normalised_to_lowercase():
    df = _ohlcv([1800.0, 1810.0]).rename(columns=str.upper)
    out = validate_ohlcv(df, symbol="XAUUSD", strict=True)
    assert list(out.columns[:4]) == ["open", "high", "low", "close"]


def test_inverted_bar_is_refused():
    df = _ohlcv([1800.0, 1810.0])
    df.iloc[1, df.columns.get_loc("high")] = 1700.0  # high < low
    with pytest.raises(PriceSanityError, match="inverted bars"):
        validate_ohlcv(df, symbol="XAUUSD", strict=True)


def test_close_above_high_is_refused():
    df = _ohlcv([1800.0, 1810.0])
    df.iloc[0, df.columns.get_loc("high")] = 1799.0  # high < close
    with pytest.raises(PriceSanityError, match="high < open or high < close"):
        validate_ohlcv(df, symbol="XAUUSD", strict=True)


def test_open_below_low_is_refused():
    df = _ohlcv([1800.0, 1810.0])
    df.iloc[0, df.columns.get_loc("low")] = 1801.0  # low > close
    with pytest.raises(PriceSanityError, match="low > open or low > close"):
        validate_ohlcv(df, symbol="XAUUSD", strict=True)


def test_close_outside_symbol_bounds_is_refused():
    # EURUSD bounds are (0.5, 2.5); a 3.0 print is not a EURUSD price.
    df = _ohlcv([1.10, 3.00])
    with pytest.raises(PriceSanityError, match="outside"):
        validate_ohlcv(df, symbol="EURUSD", strict=True)


def test_non_positive_price_is_refused_under_default_bounds():
    df = _ohlcv([0.0, 1.0])
    with pytest.raises(PriceSanityError, match="non-positive"):
        validate_ohlcv(df, symbol="UNKNOWN_SYMBOL", strict=True)


def test_nan_in_ohlc_is_reported_as_a_warning_and_dropped_when_asked():
    df = _ohlcv([1800.0, np.nan, 1810.0])
    out = validate_ohlcv(df, symbol="XAUUSD", strict=True, drop_bad_rows=True)
    assert len(out) == 2
    assert out["close"].notna().all()


def test_non_monotonic_timestamps_raise_temporal_order_error():
    df = _ohlcv([1800.0, 1810.0, 1805.0]).iloc[[0, 2, 1]]
    with pytest.raises(TemporalOrderError):
        validate_ohlcv(df, symbol="XAUUSD", strict=True)


def test_drop_bad_rows_removes_the_bad_row_instead_of_raising():
    df = _ohlcv([1800.0, 1810.0, 1820.0])
    df.iloc[1, df.columns.get_loc("high")] = 1700.0  # inverted bar
    out = validate_ohlcv(df, symbol="XAUUSD", strict=True, drop_bad_rows=True)
    assert len(out) == 2
    assert list(out.index) == [df.index[0], df.index[2]]


def test_future_timestamps_are_refused():
    df = _ohlcv([1800.0, 1810.0], start="2099-01-01")
    with pytest.raises(PriceSanityError, match="future timestamps"):
        validate_ohlcv(df, symbol="XAUUSD", strict=True)


def test_input_frame_is_not_mutated():
    df = _ohlcv([1800.0, 1810.0]).rename(columns=str.upper)
    before = df.copy()
    validate_ohlcv(df, symbol="XAUUSD", strict=True)
    pd.testing.assert_frame_equal(df, before)


# ── validate_features ─────────────────────────────────────────────────────────


def test_clean_ndarray_passes_and_is_returned_unchanged():
    X = np.arange(6, dtype=float).reshape(3, 2)
    assert validate_features(X, strict=True) is X


def test_ndarray_with_nan_is_refused_when_strict():
    X = np.array([[1.0, np.nan]])
    with pytest.raises(NaNLeakError, match="NaN"):
        validate_features(X, strict=True)


def test_ndarray_with_nan_passes_through_when_lenient():
    X = np.array([[1.0, np.nan]])
    assert validate_features(X, strict=False) is X


def test_ndarray_with_inf_is_refused_when_strict():
    with pytest.raises(NaNLeakError, match="Inf"):
        validate_features(np.array([[1.0, np.inf]]), strict=True)


def test_label_column_in_features_is_target_leakage():
    X = pd.DataFrame({"f1": [1.0, 2.0], "y": [0, 1]})
    with pytest.raises(NaNLeakError, match="target leakage"):
        validate_features(X, strict=True)


def test_nan_feature_column_is_named_in_the_error():
    X = pd.DataFrame({"f1": [1.0, np.nan], "f2": [1.0, 2.0]})
    with pytest.raises(NaNLeakError, match="f1"):
        validate_features(X, strict=True)


def test_inf_feature_column_is_named_in_the_error():
    X = pd.DataFrame({"f1": [1.0, np.inf], "f2": [1.0, 2.0]})
    with pytest.raises(NaNLeakError, match="Inf values in feature columns"):
        validate_features(X, strict=True)


def test_missing_expected_column_is_refused():
    X = pd.DataFrame({"f1": [1.0, 2.0]})
    with pytest.raises(NaNLeakError, match="Missing expected feature columns"):
        validate_features(X, expected_columns=["f1", "f2"], strict=True)


def test_extra_columns_beyond_the_schema_are_tolerated():
    X = pd.DataFrame({"f1": [1.0, 2.0], "extra": [3.0, 4.0]})
    assert validate_features(X, expected_columns=["f1"], strict=True) is X


def test_future_dated_feature_index_is_refused():
    X = pd.DataFrame({"f1": [1.0, 2.0]}, index=pd.date_range("2099-01-01", periods=2))
    with pytest.raises(NaNLeakError, match="future timestamps"):
        validate_features(X, strict=True)


def test_unknown_input_type_is_returned_unchanged():
    assert validate_features([1, 2, 3], strict=True) == [1, 2, 3]


# ── detect_synthetic_bars ─────────────────────────────────────────────────────


def test_flat_bar_rate_counts_open_high_low_close_equal_bars():
    df = _ohlcv([1800.0] * 10, symbol_spread=0.0)  # all flat
    df.iloc[5:, df.columns.get_loc("high")] = 1801.0  # 5 bars not flat
    df.iloc[5:, df.columns.get_loc("low")] = 1799.0
    report = detect_synthetic_bars(df)
    assert report["flat_count"] == 5
    assert report["flat_rate"] == 0.5


def test_mean_matched_flat_bars_are_counted_on_a_datetime_index():
    # A flat bar whose close equals its own month's mean is the manufactured
    # gap-fill signature described in the module. Two months, each flat at
    # its own mean, so all four bars match.
    idx = pd.DatetimeIndex(["2020-01-01", "2020-01-02", "2020-02-01", "2020-02-02"])
    c = np.array([100.0, 100.0, 110.0, 110.0])
    df = pd.DataFrame({"open": c, "high": c, "low": c, "close": c}, index=idx)
    report = detect_synthetic_bars(df, period="M")
    assert report["flat_count"] == 4
    assert report["mean_matched_count"] == 4
    assert report["period"] == "M"


def test_no_mean_matching_without_a_datetime_index():
    df = pd.DataFrame({"open": [1.0, 1.0], "high": [1.0, 1.0], "low": [1.0, 1.0], "close": [1.0, 1.0]})
    report = detect_synthetic_bars(df)
    assert report["flat_count"] == 2
    assert report["mean_matched_count"] == 0


def test_empty_or_non_ohlc_frame_reports_zeros():
    report = detect_synthetic_bars(pd.DataFrame({"close": [1.0, 2.0]}))
    assert report["total_bars"] == 2
    assert report["flat_count"] == 0
    assert report["flat_rate"] == 0.0


# ── DataValidator ─────────────────────────────────────────────────────────────


def test_passing_pipeline_input_is_recorded_as_passed():
    v = DataValidator(strict=True)
    out = v.validate_pipeline_input(_ohlcv([1800.0, 1810.0]), stage="ingest", symbol="XAUUSD")
    assert len(out) == 2
    status = v.get_status()
    assert status["total_validated"] == 1
    assert status["total_failed"] == 0
    assert status["pass_rate"] == 1.0


def test_failing_pipeline_input_raises_and_is_recorded_exactly_once():
    v = DataValidator(strict=True)
    df = _ohlcv([1800.0, 1810.0])
    df.iloc[0, df.columns.get_loc("high")] = 1700.0  # inverted bar
    with pytest.raises(PriceSanityError):
        v.validate_pipeline_input(df, stage="ingest", symbol="XAUUSD", drop_bad_rows=False)
    status = v.get_status()
    assert status["total_failed"] == 1
    assert status["pass_rate"] == 0.0
    # One failure is one entry in the history. Recording it in both the
    # except branch and the finally clause doubled it.
    assert len(status["recent_failures"]) == 1


def test_failed_validation_publishes_alert_through_sync_redis(monkeypatch):
    from cache import redis_client

    class RecordingRedis:
        def __init__(self):
            self.pushed = []
            self.trimmed = []

        def rpush(self, key, value):
            self.pushed.append((key, value))

        def ltrim(self, key, start, end):
            self.trimmed.append((key, start, end))

    client = RecordingRedis()
    monkeypatch.setattr(redis_client, "get_sync_redis", lambda: client)
    validator = DataValidator(strict=True)
    invalid = _ohlcv([1800.0, 1810.0])
    invalid.iloc[0, invalid.columns.get_loc("high")] = 1700.0

    with pytest.raises(PriceSanityError):
        validator.validate_pipeline_input(invalid, stage="ingest", symbol="XAUUSD")

    assert len(client.pushed) == 1
    key, payload = client.pushed[0]
    assert key == "alerts:critical"
    assert json.loads(payload)["detail"]["stage"] == "ingest"
    assert client.trimmed == [("alerts:critical", -1000, -1)]


def test_failing_feature_input_is_recorded_exactly_once():
    v = DataValidator(strict=True)
    with pytest.raises(NaNLeakError):
        v.validate_features(pd.DataFrame({"f": [np.nan]}), stage="model_input")
    status = v.get_status()
    assert status["total_failed"] == 1
    assert len(status["recent_failures"]) == 1


def test_default_pipeline_mode_refuses_bad_rows_rather_than_dropping():
    # Owner decision: training input refuses by default (drop_bad_rows=False).
    # An inverted bar must raise, not be silently removed.
    v = DataValidator(strict=True)
    df = _ohlcv([1800.0, 1810.0, 1820.0])
    df.iloc[1, df.columns.get_loc("high")] = 1700.0
    with pytest.raises(PriceSanityError):
        v.validate_pipeline_input(df, stage="ingest", symbol="XAUUSD")


def test_explicit_drop_bad_rows_true_still_drops_for_non_training_callers():
    # Non-training callers (backtest loaders, price engine) keep dropping.
    v = DataValidator(strict=True)
    df = _ohlcv([1800.0, 1810.0, 1820.0])
    df.iloc[1, df.columns.get_loc("high")] = 1700.0
    out = v.validate_pipeline_input(df, stage="ingest", symbol="XAUUSD", drop_bad_rows=True)
    assert len(out) == 2


def test_reset_stats_clears_counters_and_history():
    v = DataValidator(strict=True)
    v.validate_pipeline_input(_ohlcv([1800.0, 1810.0]), stage="ingest", symbol="XAUUSD")
    v.reset_stats()
    status = v.get_status()
    assert status["total_validated"] == 0
    assert status["pass_rate"] == 1.0


def test_history_is_bounded():
    v = DataValidator(strict=True)
    for _ in range(510):
        v.validate_pipeline_input(_ohlcv([1800.0, 1810.0]), stage="ingest", symbol="XAUUSD")
    assert len(v._results) == 500


# ── tick spread ───────────────────────────────────────────────────────────────


def test_tick_spread_accepts_a_tight_gold_spread():
    ok, reason = validate_tick_spread(2000.0, 2000.5, symbol="XAUUSD")
    assert ok and reason == ""


def test_tick_spread_refuses_an_inverted_quote():
    ok, reason = validate_tick_spread(2001.0, 2000.0, symbol="XAUUSD")
    assert not ok and "inverted" in reason


def test_tick_spread_refuses_non_positive_quotes():
    ok, reason = validate_tick_spread(0.0, 2000.0, symbol="XAUUSD")
    assert not ok and "non-positive" in reason


def test_tick_spread_refuses_a_wide_spread_for_a_known_symbol():
    # 2% spread on EURUSD (max 0.5%).
    ok, reason = validate_tick_spread(1.00, 1.02, symbol="EURUSD")
    assert not ok and "too wide" in reason


def test_tick_spread_uses_the_five_percent_default_for_unknown_symbols():
    assert validate_tick_spread(100.0, 104.0, symbol="ZZZ")[0] is True
    assert validate_tick_spread(100.0, 110.0, symbol="ZZZ")[0] is False


# ── cross-source divergence ───────────────────────────────────────────────────


def test_sources_within_threshold_agree():
    ok, reason, outliers = validate_cross_source_divergence({"a": 100.0, "b": 100.1, "c": 100.2})
    assert ok and reason == "" and outliers == {}


def test_a_source_outside_threshold_is_named_as_an_outlier():
    ok, reason, outliers = validate_cross_source_divergence({"a": 100.0, "b": 100.0, "c": 102.0})
    assert not ok
    assert outliers == {"c": 102.0}
    assert "outliers" in reason


def test_fewer_than_two_sources_always_agree():
    assert validate_cross_source_divergence({"only": 100.0}) == (True, "", {})


def test_non_positive_median_is_refused():
    ok, reason, outliers = validate_cross_source_divergence({"a": 0.0, "b": 0.0})
    assert not ok and "median" in reason and outliers == {}


def test_explicit_threshold_overrides_the_global_one():
    # 4% apart: outside a 0.5% global threshold, inside an explicit 5% one.
    prices = {"a": 100.0, "b": 100.0, "c": 104.0}
    assert validate_cross_source_divergence(prices)[0] is False
    assert validate_cross_source_divergence(prices, max_divergence_pct=0.05)[0] is True
