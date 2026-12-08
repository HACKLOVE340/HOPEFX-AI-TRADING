# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`InferenceEngine._build_features` on its fallback paths.

The live path builds features with the data-layer-aware builder. When that is
unavailable it falls back to the reduced builder (and says so); an empty result
is an abstention (None), never a vector; the multi-timeframe columns are shifted
one bar so the in-progress higher-timeframe bar cannot leak; only the last bar
is returned; and any failure in the whole build is an abstention. Each test
drives the real method with the two builders replaced, so it pins what the
engine does with what they return rather than the builders themselves.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit


def _ohlcv(n: int = 6) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=n, freq="h", tz="UTC")
    base = np.linspace(2000.0, 2010.0, n)
    return pd.DataFrame(
        {"open": base, "high": base + 1, "low": base - 1, "close": base + 0.5, "volume": 100.0}, index=idx
    )


def _features(index: pd.Index) -> pd.DataFrame:
    return pd.DataFrame({"f_a": np.arange(1.0, len(index) + 1), "f_b": 2.0}, index=index)


@pytest.fixture
def engine():
    from ml.inference_engine import InferenceEngine

    return InferenceEngine.__new__(InferenceEngine)


@pytest.fixture
def builders(monkeypatch):
    import ml.features_extended as fe

    calls: dict[str, int] = {"data_layer": 0, "reduced": 0}
    state: dict[str, object] = {"data_layer": "ok", "reduced": "ok"}

    def _data_layer(ohlcv, **_kw):
        calls["data_layer"] += 1
        if state["data_layer"] == "raise":
            raise RuntimeError("no orchestrator")
        if state["data_layer"] == "empty":
            return pd.DataFrame(), None
        return _features(ohlcv.index), None

    def _reduced(ohlcv, **_kw):
        calls["reduced"] += 1
        if state["reduced"] == "raise":
            raise RuntimeError("reduced builder broken too")
        return _features(ohlcv.index), None

    monkeypatch.setattr(fe, "build_extended_features_with_data_layer", _data_layer)
    monkeypatch.setattr(fe, "build_extended_features", _reduced)
    return calls, state


def test_the_live_builder_is_preferred_and_only_the_last_bar_is_returned(engine, builders):
    calls, _ = builders
    X = engine._build_features(_ohlcv(), None, None, "XAUUSD")
    assert calls == {"data_layer": 1, "reduced": 0}
    assert X is not None and len(X) == 1
    assert X["f_a"].iloc[0] == 6.0, "the newest bar must be the one scored"


def test_an_unavailable_live_builder_falls_back_to_the_reduced_set_and_says_so(engine, builders, caplog):
    calls, state = builders
    state["data_layer"] = "raise"
    with caplog.at_level("WARNING"):
        X = engine._build_features(_ohlcv(), None, None, "XAUUSD")
    assert calls == {"data_layer": 1, "reduced": 1}
    assert X is not None and len(X) == 1
    assert "reduced feature set" in caplog.text


def test_an_empty_build_abstains(engine, builders, caplog):
    _, state = builders
    state["data_layer"] = "empty"
    with caplog.at_level("WARNING"):
        assert engine._build_features(_ohlcv(), None, None, "XAUUSD") is None
    assert "empty/None" in caplog.text


def test_a_failure_of_both_builders_abstains(engine, builders):
    _, state = builders
    state["data_layer"] = "raise"
    state["reduced"] = "raise"
    assert engine._build_features(_ohlcv(), None, None, "XAUUSD") is None


def test_mtf_columns_are_shifted_one_bar_so_the_open_bar_cannot_leak(engine, builders):
    ohlcv = _ohlcv()
    mtf = pd.DataFrame({"mtf_regime": np.arange(10.0, 10.0 + len(ohlcv))}, index=ohlcv.index)
    X = engine._build_features(ohlcv, None, mtf, "XAUUSD")
    assert X is not None
    # The last bar's MTF value is the PREVIOUS bar's (14.0), never its own (15.0).
    assert X["mtf_regime"].iloc[0] == 14.0


def test_duplicate_timestamps_keep_the_last_bar(engine, builders):
    ohlcv = _ohlcv()
    dup = pd.concat([ohlcv, ohlcv.iloc[[-1]]])
    X = engine._build_features(dup, None, None, "XAUUSD")
    assert X is not None and X["f_a"].iloc[0] == 6.0


def test_a_failing_mtf_append_keeps_the_base_features(engine, builders, caplog):
    class _BrokenMTF(pd.DataFrame):
        def shift(self, *a, **k):  # type: ignore[override]
            raise ValueError("misaligned higher-timeframe frame")

    ohlcv = _ohlcv()
    mtf = _BrokenMTF({"mtf_regime": np.arange(len(ohlcv), dtype=float)}, index=ohlcv.index)
    with caplog.at_level("DEBUG", logger="ml.inference_engine"):
        X = engine._build_features(ohlcv, None, mtf, "XAUUSD")
    assert X is not None
    assert "mtf_regime" not in X.columns
    assert X["f_a"].iloc[0] == 6.0


def test_mtf_columns_already_present_are_not_duplicated(engine, builders):
    ohlcv = _ohlcv()
    mtf = pd.DataFrame({"f_a": np.full(len(ohlcv), 99.0)}, index=ohlcv.index)
    X = engine._build_features(ohlcv, None, mtf, "XAUUSD")
    assert X is not None
    assert list(X.columns).count("f_a") == 1
    assert X["f_a"].iloc[0] == 6.0, "an MTF column must never overwrite a base feature"
