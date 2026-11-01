"""Two regressions introduced in 0838b9a, pinned here.

1. fetch_macro_history was lru_cached. A transient empty result stayed for the
   life of the process and silently zeroed every macro feature.
2. add_macro_features always returned a UTC index. A naive caller then got a
   zone-aware frame, which cannot be joined against its own naive index.
"""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd

import ml.macro_features as mf
from ml.macro_features import add_macro_features, fetch_macro_history


def _no_yfinance(monkeypatch):
    import sys

    def _empty(*a, **k):
        return pd.DataFrame()

    monkeypatch.setitem(sys.modules, "yfinance", SimpleNamespace(download=_empty))


def test_a_failed_fetch_is_not_cached_for_the_next_call(monkeypatch) -> None:
    _no_yfinance(monkeypatch)
    calls = {"n": 0}

    def _csv(start, end):
        calls["n"] += 1
        if calls["n"] == 1:
            return pd.DataFrame()  # transient: nothing this time
        idx = pd.date_range("2024-01-01", periods=5, freq="D")
        return pd.DataFrame({"dxy": [100.0, 101.0, 102.0, 103.0, 104.0]}, index=idx)

    monkeypatch.setattr(mf, "_load_macro_from_csv", _csv)
    first = fetch_macro_history(pd.Timestamp("2024-01-01"))
    second = fetch_macro_history(pd.Timestamp("2024-01-01"))
    assert first.empty
    assert not second.empty, "the empty result from the first call was cached"
    assert calls["n"] == 2


def test_naive_index_comes_back_naive() -> None:
    idx = pd.date_range("2024-01-01", periods=60, freq="D")  # naive
    ohlcv = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 0.0}, index=idx)
    out = add_macro_features(ohlcv, macro_df=None)
    assert isinstance(out.index, pd.DatetimeIndex)
    assert out.index.tz is None
    assert out.index.equals(idx)
    # joinable against the caller's own naive index, which is what broke before
    assert ohlcv.join(out[["macro_gold_silver_ratio_ret"]]).shape[0] == 60


def test_aware_index_comes_back_in_its_own_zone() -> None:
    idx = pd.date_range("2024-01-01", periods=60, freq="D", tz="Africa/Lagos")
    ohlcv = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 0.0}, index=idx)
    out = add_macro_features(ohlcv, macro_df=None)
    assert isinstance(out.index, pd.DatetimeIndex)
    assert str(out.index.tz) == "Africa/Lagos"
