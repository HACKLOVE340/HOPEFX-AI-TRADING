"""MTFFusionStore: what it loads, what it refuses, and what it reports.

`research/pipeline/mtf_fusion.py`'s store had no direct tests: only the regime
functions were exercised. This file drives the store against real CSV files in
a temporary directory, so every assertion is about the bytes it read, not about
a mock answering the question it was asked.
"""

from __future__ import annotations

import asyncio

import numpy as np
import pandas as pd
import pytest

from research.pipeline import mtf_fusion
from research.pipeline.mtf_fusion import MTFFusionStore

pytestmark = pytest.mark.unit


def _ohlc_frame(n: int, freq: str, start: str = "2024-01-01", ts_col: str = "timestamp") -> pd.DataFrame:
    idx = pd.date_range(start, periods=n, freq=freq)
    close = 2000.0 + np.cumsum(np.sin(np.arange(n) / 7.0))
    return pd.DataFrame(
        {
            ts_col: idx,
            "Open": close - 0.5,
            "High": close + 1.0,
            "Low": close - 1.0,
            "Close": close,
            "Volume": np.arange(n) + 1,
        }
    )


def _write(tmp_path, name: str, frame: pd.DataFrame) -> None:
    frame.to_csv(tmp_path / name, index=False)


# ── _load_csv ──────────────────────────────────────────────────────────────────


def test_load_csv_returns_none_for_a_missing_file(tmp_path):
    store = MTFFusionStore(data_dir=str(tmp_path))
    assert store._load_csv(tmp_path / "absent.csv", "D1") is None


def test_load_csv_normalises_columns_and_sorts_a_utc_index(tmp_path):
    frame = _ohlc_frame(5, "D").iloc[::-1]  # written newest-first
    _write(tmp_path, "d.csv", frame)
    df = MTFFusionStore(data_dir=str(tmp_path))._load_csv(tmp_path / "d.csv", "D1")
    assert df is not None
    assert set(df.columns) == {"open", "high", "low", "close", "volume"}
    assert str(df.index.tz) == "UTC"
    assert df.index.is_monotonic_increasing
    assert df["close"].iloc[0] == pytest.approx(frame["Close"].iloc[-1])


def test_load_csv_accepts_the_legacy_time_column(tmp_path):
    _write(tmp_path, "legacy.csv", _ohlc_frame(4, "D", ts_col="time"))
    df = MTFFusionStore(data_dir=str(tmp_path))._load_csv(tmp_path / "legacy.csv", "D1")
    assert df is not None and len(df) == 4


def test_load_csv_refuses_a_file_without_a_timestamp_column(tmp_path):
    frame = _ohlc_frame(3, "D").drop(columns=["timestamp"])
    _write(tmp_path, "nots.csv", frame)
    assert MTFFusionStore(data_dir=str(tmp_path))._load_csv(tmp_path / "nots.csv", "D1") is None


def test_load_csv_refuses_a_file_missing_an_ohlc_column(tmp_path):
    frame = _ohlc_frame(3, "D").drop(columns=["Low"])
    _write(tmp_path, "nolow.csv", frame)
    assert MTFFusionStore(data_dir=str(tmp_path))._load_csv(tmp_path / "nolow.csv", "D1") is None


def test_load_csv_keeps_volume_out_when_the_file_has_none(tmp_path):
    frame = _ohlc_frame(3, "D").drop(columns=["Volume"])
    _write(tmp_path, "novol.csv", frame)
    df = MTFFusionStore(data_dir=str(tmp_path))._load_csv(tmp_path / "novol.csv", "D1")
    assert df is not None
    assert set(df.columns) == {"open", "high", "low", "close"}


# ── bootstrap / _load_data ─────────────────────────────────────────────────────


def _store_with_files(tmp_path, h4_rows: int, d1_rows: int) -> MTFFusionStore:
    _write(tmp_path, "XAU_USD_H4.csv", _ohlc_frame(h4_rows, "4h"))
    _write(tmp_path, "XAU_USD_D.csv", _ohlc_frame(d1_rows, "D"))
    return MTFFusionStore(symbol="XAU_USD", data_dir=str(tmp_path))


def test_load_data_reads_both_timeframes_without_touching_the_network(tmp_path, monkeypatch):
    store = _store_with_files(tmp_path, 30, 20)

    def _no_network(self):  # both CSVs exist, so the fallback must not run
        raise AssertionError("yfinance fallback reached with both CSVs present")

    monkeypatch.setattr(MTFFusionStore, "_load_from_yfinance", _no_network)
    store._load_data()
    assert store.is_ready
    status = store.status()
    assert status == {
        "bootstrapped": True,
        "is_ready": True,
        "h4_bars": 30,
        "d1_bars": 20,
        "symbol": "XAU_USD",
        "data_dir": str(tmp_path),
        "bootstrap_error": None,
    }


def test_load_data_trims_each_timeframe_to_its_maximum(tmp_path, monkeypatch):
    store = _store_with_files(tmp_path, 12, 9)
    monkeypatch.setattr(MTFFusionStore, "MAX_H4_BARS", 5)
    monkeypatch.setattr(MTFFusionStore, "MAX_D1_BARS", 4)
    monkeypatch.setattr(MTFFusionStore, "_load_from_yfinance", lambda self: None)
    store._load_data()
    assert store.status()["h4_bars"] == 5
    assert store.status()["d1_bars"] == 4
    # The NEWEST bars are kept, not the oldest.
    assert store._d1_df.index[-1] == pd.Timestamp("2024-01-09", tz="UTC")


def test_load_data_falls_back_when_a_csv_is_missing(tmp_path, monkeypatch):
    _write(tmp_path, "XAU_USD_D.csv", _ohlc_frame(10, "D"))
    store = MTFFusionStore(data_dir=str(tmp_path))
    called = []
    monkeypatch.setattr(MTFFusionStore, "_load_from_yfinance", lambda self: called.append(True))
    store._load_data()
    assert called == [True]
    assert store.is_ready  # D1 alone is enough to be ready
    assert store.status()["h4_bars"] == 0


def test_bootstrap_registers_the_store_as_the_module_singleton(tmp_path, monkeypatch):
    store = _store_with_files(tmp_path, 10, 10)
    monkeypatch.setattr(MTFFusionStore, "_load_from_yfinance", lambda self: None)
    monkeypatch.setattr(mtf_fusion, "_MTF_STORE_SINGLETON", None, raising=False)
    returned = asyncio.run(store.bootstrap())
    assert returned is store
    assert mtf_fusion._MTF_STORE_SINGLETON is store
    assert store.is_ready


# ── push_bar ───────────────────────────────────────────────────────────────────


def _bar(ts: str, close: float) -> pd.Series:
    return pd.Series(
        {"Open": close - 1, "High": close + 2, "Low": close - 2, "Close": close, "Volume": 3.0},
        name=pd.Timestamp(ts),
    )


def test_push_bar_starts_a_buffer_and_appends_in_time_order():
    store = MTFFusionStore()
    store.push_bar(_bar("2024-03-02", 2010.0), "D1")
    store.push_bar(_bar("2024-03-01", 2005.0), "d1")  # lower-case timeframe accepted
    assert store.status()["d1_bars"] == 2
    assert list(store._d1_df["close"]) == [2005.0, 2010.0]
    assert str(store._d1_df.index.tz) == "UTC"


def test_push_bar_ignores_a_duplicate_timestamp():
    store = MTFFusionStore()
    store.push_bar(_bar("2024-03-01 04:00", 2000.0), "H4")
    store.push_bar(_bar("2024-03-01 08:00", 2001.0), "H4")
    store.push_bar(_bar("2024-03-01 08:00", 9999.0), "H4")
    assert store.status()["h4_bars"] == 2
    assert store._h4_df["close"].iloc[-1] == 2001.0


def test_push_bar_rejects_an_unknown_timeframe():
    store = MTFFusionStore()
    store.push_bar(_bar("2024-03-01", 2000.0), "M5")
    assert store.status()["h4_bars"] == 0 and store.status()["d1_bars"] == 0


def test_push_bar_trims_to_the_maximum(monkeypatch):
    monkeypatch.setattr(MTFFusionStore, "MAX_H4_BARS", 3)
    monkeypatch.setattr(MTFFusionStore, "MAX_D1_BARS", 2)
    store = MTFFusionStore()
    for hour in range(0, 24, 4):
        store.push_bar(_bar(f"2024-03-01 {hour:02d}:00", 2000.0 + hour), "H4")
    for day in range(1, 5):
        store.push_bar(_bar(f"2024-03-0{day}", 2000.0 + day), "D1")
    assert store.status()["h4_bars"] == 3
    assert store.status()["d1_bars"] == 2
    assert list(store._d1_df["close"]) == [2003.0, 2004.0]


# ── align_to_h1 / get / is_ready ───────────────────────────────────────────────


def test_align_to_h1_refuses_before_bootstrap():
    hourly = _ohlc_frame(50, "h").set_index("timestamp")
    assert MTFFusionStore().align_to_h1(hourly) is None


def test_align_to_h1_returns_regime_columns_on_the_requested_index(tmp_path, monkeypatch):
    store = _store_with_files(tmp_path, 400, 300)
    monkeypatch.setattr(MTFFusionStore, "_load_from_yfinance", lambda self: None)
    store._load_data()
    hourly = _ohlc_frame(48, "h", start="2024-09-01").set_index("timestamp")
    out = store.align_to_h1(hourly)
    assert out is not None
    assert len(out) == 48
    assert any(c.startswith("d_") for c in out.columns)
    assert any(c.startswith("h_") for c in out.columns)
    regime = [c for c in out.columns if c.startswith(("d_", "h_"))]
    assert not out[regime].isna().any().any()


def test_align_to_h1_returns_none_when_nothing_loaded(tmp_path, monkeypatch):
    store = MTFFusionStore(data_dir=str(tmp_path))
    monkeypatch.setattr(MTFFusionStore, "_load_from_yfinance", lambda self: None)
    store._load_data()
    assert store.is_ready is False
    hourly = _ohlc_frame(10, "h").set_index("timestamp")
    assert store.align_to_h1(hourly) is None


def test_get_returns_the_latest_bar_of_each_timeframe_prefixed():
    store = MTFFusionStore()
    assert store.get("XAU_USD", {"none": True}) == {"none": True}
    store.push_bar(_bar("2024-03-01", 2000.0), "D1")
    store.push_bar(_bar("2024-03-02", 2002.0), "D1")
    store.push_bar(_bar("2024-03-02 04:00", 2003.0), "H4")
    got = store.get("XAU_USD")
    assert got["d_close"] == 2002.0
    assert got["h_close"] == 2003.0


def test_get_mtf_store_returns_one_process_wide_instance(monkeypatch):
    monkeypatch.setattr(mtf_fusion, "_mtf_store_instance", None)
    first = mtf_fusion.get_mtf_store("XAU_USD", data_dir="data/historical")
    second = mtf_fusion.get_mtf_store("EUR_USD", data_dir="elsewhere")
    assert first is second
    assert first.symbol == "XAU_USD"
