"""Live data-layer features describe one moment, and a missing one stays missing.

Two defects fixed 2026-12-12 (owner asked "fix the data leaks"):

* ``ml/features_extended.py::add_data_layer_features`` copied one snapshot of
  the orchestrator onto EVERY row, so a bar from three weeks ago carried
  today's spread, VIX and news. With ``as_of`` set, the live-only groups
  (microstructure, tick quality, FRED macro), which the orchestrator says it
  cannot filter by ``as_of``, still reached the row labelled causal.
* ``ml/live_inference.py::_FeatureCache.set`` stored NaN and inf as 0.0, so the
  first call refused to score an unmeasured feature and every cache hit after
  it scored a fabricated zero.
"""

from __future__ import annotations

import sys
import types

import numpy as np
import pandas as pd
import pytest

from ml.features_extended import add_data_layer_features
from ml.live_inference import _FeatureCache

LIVE_ONLY = ("dl_spread", "dl_ofi", "dl_tick_confidence", "dl_macro_vix", "dl_macro_dxy")
AS_OF_HONOURED = ("dl_news_sentiment", "dl_macro_impact")


def _ohlcv(n: int = 48) -> pd.DataFrame:
    idx = pd.date_range("2023-01-01", periods=n, freq="1h", tz="UTC")
    close = np.linspace(1900.0, 1910.0, n)
    return pd.DataFrame({"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": 1.0}, index=idx)


@pytest.fixture
def orchestrator(monkeypatch: pytest.MonkeyPatch):
    module = types.ModuleType("data_layer.orchestrator")
    module.payload = {
        "micro_spread": 0.35,
        "micro_ofi": -0.4,
        "tick_confidence": 0.9,
        "macro_vix": 17.9,
        "macro_dxy": 104.2,
        "news_sentiment_score": 0.6,
        "macro_impact_score_now": 2.0,
    }
    module.orchestrator = types.SimpleNamespace(get_ml_features=lambda as_of=None, **kw: dict(module.payload))
    monkeypatch.setitem(sys.modules, "data_layer.orchestrator", module)
    return module


def _dl(frame: pd.DataFrame) -> list[str]:
    return [c for c in frame.columns if c.startswith("dl_")]


def test_a_live_snapshot_reaches_only_the_newest_row(orchestrator):
    out = add_data_layer_features(_ohlcv())
    dl = _dl(out)
    assert out[dl].iloc[:-1].isna().all().all(), "an older bar carries today's data-layer snapshot"
    assert out["dl_spread"].iloc[-1] == pytest.approx(0.35)
    assert out["dl_macro_vix"].iloc[-1] == pytest.approx(17.9)


def test_with_as_of_only_the_row_at_as_of_is_filled_and_live_only_groups_stay_missing(orchestrator):
    frame = _ohlcv()
    as_of = frame.index[20]
    out = add_data_layer_features(frame, as_of=as_of)
    dl = _dl(out)
    others = out.drop(index=as_of)
    assert others[dl].isna().all().all()
    row = out.loc[as_of]
    for col in LIVE_ONLY:
        assert np.isnan(row[col]), f"{col} describes now, not {as_of}"
    for col in AS_OF_HONOURED:
        assert np.isfinite(row[col])


def test_non_finite_orchestrator_values_stay_missing(orchestrator):
    orchestrator.payload = {"micro_spread": float("nan"), "micro_spread_pct": float("inf")}
    out = add_data_layer_features(_ohlcv())
    assert np.isnan(out["dl_spread"].iloc[-1])
    assert np.isnan(out["dl_spread_pct"].iloc[-1])


def test_the_feature_cache_returns_what_it_was_given():
    cache = _FeatureCache()
    cache._connected = True  # no Redis in the test: the in-memory store
    row = pd.DataFrame({"a": [np.nan], "b": [np.inf], "c": [1.5]})
    cache.set("XAUUSD", "ts-1", row)
    hit = cache.get("XAUUSD", "ts-1")
    assert hit is not None
    assert np.isnan(hit.iloc[0]["a"]), "a cache hit turned a missing feature into 0"
    assert np.isnan(hit.iloc[0]["b"])
    assert hit.iloc[0]["c"] == pytest.approx(1.5)


def test_missing_mtf_values_are_not_zero():
    from ml.live_inference import _mtf_for_rows

    idx = pd.date_range("2024-01-01", periods=4, freq="1h", tz="UTC")
    mtf = pd.DataFrame({"d_trend": [0.7]}, index=[idx[2]])
    out = _mtf_for_rows(mtf, idx)
    assert np.isnan(out["d_trend"].iloc[0]) and np.isnan(out["d_trend"].iloc[1])
    assert out["d_trend"].iloc[2] == pytest.approx(0.7)
    assert out["d_trend"].iloc[3] == pytest.approx(0.7)
