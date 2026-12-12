# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Behavioural tests for research/pipeline/mtf_fusion.py.

``tests/unit/test_mtf_fusion.py`` pins the column set and shapes. This file pins
what the numbers MEAN and what the store refuses to do:

* the regime features are computed from pandas Series (97108ffcf swapped
  ``.fillna`` for ``np.nan_to_num``, which returns an ndarray with no ``.rolling``,
  so every call raised) and match an independent numpy computation;
* nothing in an aligned row depends on a bar that had not closed (prefix
  invariance and mutation tests, not just "the first row is NaN");
* ``MTFFusionStore`` loads only well-formed CSVs, never substitutes a yfinance
  futures ticker for spot, bounds its buffers, and refuses (``None``) instead
  of raising when it cannot align.

All data is synthetic and seeded.
"""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

import research.pipeline.mtf_fusion as mtf
from research.pipeline.mtf_fusion import (
    MTFFusion,
    MTFFusionStore,
    _align_to_intraday,
    _compute_daily_regime,
    _compute_hourly_regime,
    get_mtf_store,
    init_mtf_store_standalone,
)

pytestmark = pytest.mark.unit


def _ohlcv(n: int, freq: str, start: str, seed: int = 7) -> pd.DataFrame:
    idx = pd.date_range(start, periods=n, freq=freq, tz="UTC")
    rng = np.random.default_rng(seed)
    close = 2000.0 + np.cumsum(rng.normal(0, 5, n))
    return pd.DataFrame(
        {
            "open": close + rng.normal(0, 2, n),
            "high": close + rng.uniform(0.5, 10, n),
            "low": close - rng.uniform(0.5, 10, n),
            "close": close,
            "volume": rng.uniform(1000, 5000, n),
        },
        index=idx,
    )


def _daily(n: int = 400) -> pd.DataFrame:
    return _ohlcv(n, "1D", "2021-01-01")


# --------------------------------------------------------------------------
# _compute_daily_regime / _compute_hourly_regime
# --------------------------------------------------------------------------


class TestRegimeFeatureValues:
    def test_realised_vol_matches_an_independent_numpy_computation(self):
        daily = _daily(80)
        out = _compute_daily_regime(daily)
        close = daily["close"].to_numpy()
        log_ret = np.concatenate([[0.0], np.diff(np.log(close))])  # first return filled with 0
        expected = np.std(log_ret[-20:], ddof=1) * np.sqrt(252)
        assert out["d_realvol_20"].iloc[-1] == pytest.approx(expected, rel=1e-9)

    def test_hourly_realised_vol_uses_the_hourly_annualisation(self):
        hourly = _ohlcv(60, "1h", "2024-01-01")
        out = _compute_hourly_regime(hourly)
        close = hourly["close"].to_numpy()
        log_ret = np.concatenate([[0.0], np.diff(np.log(close))])
        expected = np.std(log_ret[-20:], ddof=1) * np.sqrt(252 * 6.5)
        assert out["h_realvol_20"].iloc[-1] == pytest.approx(expected, rel=1e-9)

    def test_trend_flags_follow_the_moving_average(self):
        # Strictly rising closes: close is above every trailing mean.
        idx = pd.date_range("2022-01-01", periods=260, freq="1D", tz="UTC")
        close = pd.Series(np.linspace(1000.0, 1500.0, 260), index=idx)
        rising = pd.DataFrame({"open": close, "high": close + 1, "low": close - 1, "close": close})
        out = _compute_daily_regime(rising)
        assert (out["d_trend_20"].iloc[-1], out["d_trend_50"].iloc[-1], out["d_trend_200"].iloc[-1]) == (1, 1, 1)
        assert out["d_ma_align"].iloc[-1] == 1
        falling = rising.copy()
        for col in falling.columns:
            falling[col] = falling[col].to_numpy()[::-1]
        out_f = _compute_daily_regime(falling)
        assert (out_f["d_trend_20"].iloc[-1], out_f["d_trend_200"].iloc[-1]) == (-1, -1)
        assert out_f["d_ma_align"].iloc[-1] == 0

    def test_return_columns_are_close_to_close_changes(self):
        daily = _daily(60)
        out = _compute_daily_regime(daily)
        c = daily["close"]
        assert out["d_ret_1d"].iloc[-1] == pytest.approx(c.iloc[-1] / c.iloc[-2] - 1)
        assert out["d_ret_5d"].iloc[-1] == pytest.approx(c.iloc[-1] / c.iloc[-6] - 1)
        assert out["d_ret_20d"].iloc[-1] == pytest.approx(c.iloc[-1] / c.iloc[-21] - 1)

    def test_a_zero_close_does_not_produce_infinite_volatility(self):
        daily = _daily(120)
        daily.iloc[50, daily.columns.get_loc("close")] = 0.0
        out = _compute_daily_regime(daily)  # must not raise
        vol = out["d_realvol_20"].dropna()
        assert len(vol) > 0
        assert np.isfinite(vol.to_numpy()).all()

    def test_flat_prices_have_zero_volatility_and_no_exception(self):
        idx = pd.date_range("2022-01-01", periods=60, freq="1D", tz="UTC")
        flat = pd.DataFrame({"open": 1900.0, "high": 1900.0, "low": 1900.0, "close": 1900.0}, index=idx)
        out = _compute_daily_regime(flat)
        assert out["d_realvol_20"].iloc[-1] == 0.0
        hourly = _compute_hourly_regime(flat)
        assert hourly["h_realvol_20"].iloc[-1] == 0.0

    @pytest.mark.parametrize("cut", [260, 333])
    def test_daily_features_do_not_depend_on_later_bars(self, cut):
        """A feature row computed from a truncated history must equal the same
        row computed from the full history: nothing may peek forward."""
        daily = _daily(400)
        full = _compute_daily_regime(daily)
        part = _compute_daily_regime(daily.iloc[:cut])
        pd.testing.assert_frame_equal(full.iloc[:cut], part, check_exact=False, rtol=1e-9)
        assert len(part) == cut
        assert part.index.equals(daily.index[:cut])

    def test_hourly_features_do_not_depend_on_later_bars(self):
        hourly = _ohlcv(300, "1h", "2024-01-01")
        full = _compute_hourly_regime(hourly)
        part = _compute_hourly_regime(hourly.iloc[:180])
        pd.testing.assert_frame_equal(full.iloc[:180], part, check_exact=False, rtol=1e-9)


# --------------------------------------------------------------------------
# _align_to_intraday and MTFFusion.enrich: no look-ahead
# --------------------------------------------------------------------------


class TestAlignmentHasNoLookAhead:
    def test_a_mutated_daily_bar_only_reaches_the_following_day(self):
        daily = _daily(300)
        regime = _compute_daily_regime(daily)
        start = daily.index[-10]
        intraday_idx = pd.date_range(start, periods=24 * 10, freq="1h", tz="UTC")
        base = _align_to_intraday(intraday_idx, regime, shift_periods=1)

        mutated = daily.copy()
        mutated.iloc[-5, mutated.columns.get_loc("close")] *= 10  # the bar for day offset 5
        regime2 = _compute_daily_regime(mutated)
        moved = _align_to_intraday(intraday_idx, regime2, shift_periods=1)

        day_offset = np.repeat(np.arange(10), 24)
        up_to_mutated_day = day_offset <= 5
        pd.testing.assert_frame_equal(base[up_to_mutated_day], moved[up_to_mutated_day])
        # The bar becomes visible only on the day after it closed.
        assert (base[day_offset == 6]["d_ret_1d"].to_numpy() != moved[day_offset == 6]["d_ret_1d"].to_numpy()).all()

    def test_shift_zero_would_leak_which_is_why_the_default_is_one(self):
        daily = _daily(300)
        regime = _compute_daily_regime(daily)
        idx = pd.date_range(daily.index[-3], periods=24 * 3, freq="1h", tz="UTC")
        leaky = _align_to_intraday(idx, regime, shift_periods=0)
        safe = _align_to_intraday(idx, regime, shift_periods=1)
        # With no shift the first intraday bar of a day already carries that day's close return.
        day0 = daily.index[-3]
        assert leaky.loc[day0, "d_ret_1d"] == pytest.approx(regime.loc[day0, "d_ret_1d"])
        assert safe.loc[day0, "d_ret_1d"] == pytest.approx(regime.iloc[-4]["d_ret_1d"])

    def test_enrich_regime_columns_never_use_the_current_or_later_intraday_bar(self):
        intraday = _ohlcv(12 * 24 * 20, "5min", "2023-03-01")
        daily = _daily(400)
        fusion = MTFFusion()
        base = fusion.enrich(intraday, daily)

        k = 12 * 24 * 12 + 7  # a bar mid-hour, twelve days in
        tampered = intraday.copy()
        for col in ("close", "high"):
            tampered.iloc[k, tampered.columns.get_loc(col)] *= 5
        moved = fusion.enrich(tampered, daily)

        regime_cols = [c for c in base.columns if c.startswith(("d_", "h_"))]
        pd.testing.assert_frame_equal(base.iloc[: k + 1][regime_cols], moved.iloc[: k + 1][regime_cols])

    def test_enrich_without_hourly_source_adds_no_hourly_columns(self):
        intraday = _ohlcv(200, "1h", "2023-03-01")
        out = MTFFusion(resample_hourly_from_5m=False).enrich(intraday, _daily(300))
        assert not [c for c in out.columns if c.startswith("h_")]
        assert [c for c in out.columns if c.startswith("d_")]
        assert not out.filter(regex="^d_").isna().any().any()

    def test_enrich_keeps_original_columns_byte_identical(self):
        intraday = _ohlcv(300, "1h", "2023-03-01")
        out = MTFFusion().enrich(intraday, _daily(300))
        pd.testing.assert_frame_equal(out[intraday.columns], intraday)


# --------------------------------------------------------------------------
# MTFFusionStore: loading
# --------------------------------------------------------------------------


def _write_csv(path, df: pd.DataFrame, ts_name: str = "timestamp", **rename) -> None:
    out = df.reset_index().rename(columns={"index": ts_name, **rename})
    out.to_csv(path, index=False)


class TestStoreCsvLoading:
    def test_loads_scheduler_csv_into_a_utc_sorted_ohlcv_frame(self, tmp_path):
        src = _ohlcv(30, "4h", "2024-01-01")
        shuffled = src.sample(frac=1.0, random_state=1)
        _write_csv(tmp_path / "X_H4.csv", shuffled)
        out = MTFFusionStore()._load_csv(tmp_path / "X_H4.csv", "H4")
        assert out is not None
        assert str(out.index.tz) == "UTC"
        assert out.index.is_monotonic_increasing
        assert set(out.columns) == {"open", "high", "low", "close", "volume"}
        assert list(out.index) == list(src.index)
        np.testing.assert_allclose(out["close"].to_numpy(), src["close"].to_numpy())

    def test_legacy_time_column_and_capitalised_headers_are_accepted(self, tmp_path):
        src = _ohlcv(10, "4h", "2024-01-01")
        _write_csv(tmp_path / "legacy.csv", src, ts_name="time")
        assert MTFFusionStore()._load_csv(tmp_path / "legacy.csv", "H4") is not None

        caps = src.rename(columns=str.capitalize)
        _write_csv(tmp_path / "caps.csv", caps, ts_name="Date")
        out = MTFFusionStore()._load_csv(tmp_path / "caps.csv", "D1")
        assert out is not None and "close" in out.columns

    def test_volume_is_optional(self, tmp_path):
        src = _ohlcv(10, "4h", "2024-01-01").drop(columns=["volume"])
        _write_csv(tmp_path / "novol.csv", src)
        out = MTFFusionStore()._load_csv(tmp_path / "novol.csv", "H4")
        assert out is not None and set(out.columns) == {"open", "high", "low", "close"}

    def test_refuses_a_missing_file_a_missing_timestamp_and_missing_ohlc(self, tmp_path):
        store = MTFFusionStore()
        assert store._load_csv(tmp_path / "absent.csv", "H4") is None

        pd.DataFrame({"open": [1.0], "high": [2.0], "low": [0.5], "close": [1.5]}).to_csv(
            tmp_path / "nots.csv", index=False
        )
        assert store._load_csv(tmp_path / "nots.csv", "H4") is None

        _write_csv(tmp_path / "noclose.csv", _ohlcv(5, "4h", "2024-01-01").drop(columns=["close"]))
        assert store._load_csv(tmp_path / "noclose.csv", "H4") is None

    def test_an_unreadable_csv_is_refused_not_raised(self, tmp_path):
        bad = tmp_path / "bad.csv"
        bad.write_bytes(b"")  # pandas raises EmptyDataError
        assert MTFFusionStore()._load_csv(bad, "H4") is None


class TestStoreLoadData:
    def test_loads_both_timeframes_from_the_scheduler_files(self, tmp_path):
        _write_csv(tmp_path / "XAU_USD_H4.csv", _ohlcv(50, "4h", "2024-01-01"))
        _write_csv(tmp_path / "XAU_USD_D.csv", _ohlcv(60, "1D", "2023-06-01"))
        store = MTFFusionStore(symbol="XAU_USD", data_dir=str(tmp_path))
        store._load_data()
        st = store.status()
        assert st["bootstrapped"] and st["is_ready"]
        assert (st["h4_bars"], st["d1_bars"]) == (50, 60)
        assert st["bootstrap_error"] is None

    def test_missing_files_refuse_the_yfinance_substitute_and_never_call_the_network(self, tmp_path):
        mock_yf = MagicMock()
        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            store = MTFFusionStore(symbol="XAU_USD", data_dir=str(tmp_path))
            store._load_data()
        mock_yf.download.assert_not_called()
        mock_yf.Ticker.assert_not_called()
        st = store.status()
        assert st["bootstrapped"] is True
        assert st["is_ready"] is False  # nothing silently stands in for spot
        assert (st["h4_bars"], st["d1_bars"]) == (0, 0)
        assert "refused" in st["bootstrap_error"] and "XAU_USD" in st["bootstrap_error"]

    def test_buffers_are_trimmed_to_the_most_recent_bars(self, tmp_path, monkeypatch):
        h4 = _ohlcv(80, "4h", "2024-01-01")
        d1 = _ohlcv(90, "1D", "2023-06-01")
        _write_csv(tmp_path / "XAU_USD_H4.csv", h4)
        _write_csv(tmp_path / "XAU_USD_D.csv", d1)
        monkeypatch.setattr(MTFFusionStore, "MAX_H4_BARS", 30)
        monkeypatch.setattr(MTFFusionStore, "MAX_D1_BARS", 40)
        store = MTFFusionStore(symbol="XAU_USD", data_dir=str(tmp_path))
        store._load_data()
        assert list(store._h4_df.index) == list(h4.index[-30:])
        assert list(store._d1_df.index) == list(d1.index[-40:])

    def test_bootstrap_registers_the_process_singleton(self, tmp_path, monkeypatch):
        monkeypatch.setattr(mtf, "_MTF_STORE_SINGLETON", None)
        assert mtf._get_bootstrapped_mtf_store() is None
        _write_csv(tmp_path / "XAU_USD_H4.csv", _ohlcv(20, "4h", "2024-01-01"))
        _write_csv(tmp_path / "XAU_USD_D.csv", _ohlcv(20, "1D", "2024-01-01"))
        store = MTFFusionStore(symbol="XAU_USD", data_dir=str(tmp_path))
        returned = asyncio.run(store.bootstrap())
        assert returned is store
        assert mtf._get_bootstrapped_mtf_store() is store

    def test_standalone_init_bootstraps_and_registers(self, tmp_path, monkeypatch):
        monkeypatch.setattr(mtf, "_MTF_STORE_SINGLETON", None)
        _write_csv(tmp_path / "XAUUSD_H4.csv", _ohlcv(20, "4h", "2024-01-01"))
        _write_csv(tmp_path / "XAUUSD_D.csv", _ohlcv(20, "1D", "2024-01-01"))
        store = asyncio.run(init_mtf_store_standalone(symbol="XAUUSD", data_dir=str(tmp_path)))
        assert store.is_ready
        assert mtf._get_bootstrapped_mtf_store() is store


# --------------------------------------------------------------------------
# MTFFusionStore: push_bar
# --------------------------------------------------------------------------


def _bar(ts: str, close: float = 2000.0) -> pd.Series:
    return pd.Series(
        {"open": close - 1, "high": close + 2, "low": close - 2, "close": close, "volume": 10.0},
        name=pd.Timestamp(ts, tz="UTC"),
    )


class TestPushBar:
    def test_first_bar_creates_the_buffer_and_later_bars_append_in_order(self):
        store = MTFFusionStore()
        store.push_bar(_bar("2024-01-02", 2010.0), "D1")
        store.push_bar(_bar("2024-01-01", 2000.0), "d1")  # earlier bar arrives later; case-insensitive tf
        assert list(store._d1_df["close"]) == [2000.0, 2010.0]
        assert store._d1_df.index.is_monotonic_increasing
        assert store._h4_df is None

    def test_a_duplicate_timestamp_does_not_overwrite_the_recorded_bar(self):
        store = MTFFusionStore()
        store.push_bar(_bar("2024-01-01 04:00", 2000.0), "H4")
        store.push_bar(_bar("2024-01-01 04:00", 9999.0), "H4")
        assert list(store._h4_df["close"]) == [2000.0]

    def test_unknown_timeframe_is_ignored(self):
        store = MTFFusionStore()
        store.push_bar(_bar("2024-01-01"), "M5")
        assert store._h4_df is None and store._d1_df is None

    def test_a_malformed_bar_is_swallowed_and_changes_nothing(self):
        store = MTFFusionStore()
        store.push_bar({"close": 1.0}, "D1")  # a dict has no .name
        assert store._d1_df is None

    def test_buffers_never_grow_past_their_cap(self, monkeypatch):
        monkeypatch.setattr(MTFFusionStore, "MAX_H4_BARS", 5)
        monkeypatch.setattr(MTFFusionStore, "MAX_D1_BARS", 4)
        store = MTFFusionStore()
        for i in range(12):
            store.push_bar(_bar(f"2024-01-{i + 1:02d}", 2000.0 + i), "H4")
            store.push_bar(_bar(f"2024-02-{i + 1:02d}", 2000.0 + i), "D1")
        assert len(store._h4_df) == 5 and len(store._d1_df) == 4
        assert store._h4_df["close"].iloc[-1] == 2011.0  # the newest bar is kept
        assert store._d1_df["close"].iloc[0] == 2008.0


# --------------------------------------------------------------------------
# MTFFusionStore: align_to_h1, status, get
# --------------------------------------------------------------------------


def _ready_store(n_d1: int = 400) -> MTFFusionStore:
    store = MTFFusionStore()
    store._d1_df = _daily(n_d1)
    store._h4_df = _ohlcv(n_d1 * 6, "4h", "2021-01-01")
    store._bootstrapped = True
    return store


class TestAlignToH1:
    def test_none_when_bootstrapped_but_no_data_is_loaded(self):
        store = MTFFusionStore()
        store._bootstrapped = True
        assert store.align_to_h1(_ohlcv(24, "1h", "2024-01-01")) is None
        assert store.is_ready is False

    def test_naive_h1_index_is_localised_to_utc(self):
        store = _ready_store()
        h1 = _ohlcv(48, "1h", "2022-03-01")
        naive = h1.copy()
        naive.index = naive.index.tz_localize(None)
        out = store.align_to_h1(naive)
        assert out is not None and len(out) == 48
        assert str(out.index.tz) == "UTC"
        assert out.isna().sum().sum() == 0

    def test_missing_daily_history_falls_back_to_resampling_the_hourly_frame(self):
        store = MTFFusionStore()
        store._h4_df = _ohlcv(400, "4h", "2024-01-01")
        store._bootstrapped = True
        h1 = _ohlcv(24 * 30, "1h", "2024-01-01")
        out = store.align_to_h1(h1)
        assert out is not None
        assert [c for c in out.columns if c.startswith("d_")]
        assert [c for c in out.columns if c.startswith("h_")]

    def test_daily_only_store_has_no_hourly_columns(self):
        store = MTFFusionStore()
        store._d1_df = _daily(400)
        store._bootstrapped = True
        out = store.align_to_h1(_ohlcv(48, "1h", "2022-03-01"))
        assert out is not None
        assert not [c for c in out.columns if c.startswith("h_")]

    def test_an_unalignable_frame_is_refused_with_none(self):
        store = _ready_store()
        assert store.align_to_h1(pd.DataFrame({"close": [1.0, 2.0, 3.0]})) is None  # RangeIndex has no tz

    def test_the_bar_still_forming_never_reaches_the_features(self):
        store = _ready_store(400)
        last = store._d1_df.index[-1]  # the newest stored daily bar (call it X)
        h1 = pd.DataFrame(
            index=pd.date_range(last - pd.Timedelta(days=2), periods=24 * 6, freq="1h", tz="UTC"),
            columns=["open", "high", "low", "close", "volume"],
            dtype=float,
        )
        d1 = store._d1_df
        expected_stale = d1["close"].iloc[-2] / d1["close"].iloc[-3] - 1  # bar X-1 vs X-2
        expected_last = d1["close"].iloc[-1] / d1["close"].iloc[-2] - 1  # bar X vs X-1

        before = store.align_to_h1(h1)
        # a row on day X only knows bar X-1; the store has not seen day X+1 yet
        assert before.loc[last, "d_ret_1d"] == pytest.approx(expected_stale)

        store.push_bar(_bar(str(last + pd.Timedelta(days=1)).replace("+00:00", ""), close=99999.0), "D1")
        after = store.align_to_h1(h1)
        # bar X+1 (close 99999) is the one still forming relative to every row we hold, so it must not show
        late = after.loc[last + pd.Timedelta(days=2)]
        assert late["d_ret_1d"] == pytest.approx(expected_last)
        assert after["d_ret_1d"].abs().max() < 1.0


class TestStoreStatusAndGet:
    def test_status_reports_counts_and_flags(self):
        store = _ready_store(50)
        st = store.status()
        assert st["bootstrapped"] is True and st["is_ready"] is True
        assert st["d1_bars"] == 50 and st["h4_bars"] == 300
        assert st["symbol"] == "XAU_USD" and st["data_dir"] == "data"

    def test_get_returns_the_default_when_nothing_is_loaded(self):
        store = MTFFusionStore()
        assert store.get("XAU_USD") == {}
        assert store.get("XAU_USD", {"fallback": 1}) == {"fallback": 1}

    def test_get_returns_the_latest_row_with_timeframe_prefixes(self):
        store = _ready_store(50)
        out = store.get("ignored-symbol")
        assert out["d_close"] == store._d1_df["close"].iloc[-1]
        assert out["h_close"] == store._h4_df["close"].iloc[-1]

    def test_get_with_empty_frames_returns_the_default(self):
        store = MTFFusionStore()
        store._d1_df = pd.DataFrame(columns=["close"])
        store._h4_df = pd.DataFrame(columns=["close"])
        assert store.get("x", {"d": 1}) == {"d": 1}

    def test_get_swallows_a_corrupt_buffer(self):
        store = MTFFusionStore()
        store._d1_df = "not a frame"  # type: ignore[assignment]
        assert store.get("x", {"safe": True}) == {"safe": True}


class TestModuleSingleton:
    def test_get_mtf_store_creates_once_and_ignores_later_arguments(self, monkeypatch):
        monkeypatch.setattr(mtf, "_mtf_store_instance", None)
        first = get_mtf_store(symbol="XAU_USD", data_dir="data/historical")
        second = get_mtf_store(symbol="OTHER", data_dir="elsewhere")
        assert first is second
        assert first.symbol == "XAU_USD" and first.data_dir == "data/historical"

    def test_get_mtf_store_returns_none_when_the_store_cannot_be_built(self, monkeypatch):
        monkeypatch.setattr(mtf, "_mtf_store_instance", None)

        def boom(*_a, **_k):
            raise RuntimeError("cannot build")

        monkeypatch.setattr(mtf, "MTFFusionStore", boom)
        assert get_mtf_store() is None
