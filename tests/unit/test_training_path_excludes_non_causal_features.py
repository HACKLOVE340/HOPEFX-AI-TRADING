"""A13 (owner decision 2026-10-24): the non-causal data-layer groups stay out of
training. Live inference is unchanged.

``data_layer/orchestrator.py`` says the micro, tick and FRED features are not
honoured by ``as_of``. So the training path (``AdvancedPredictor.update``) must
opt out of the data-layer injection, while ``predict`` keeps it.
"""

from __future__ import annotations

import pandas as pd
import pytest

from ml import advanced_predictor as ap
from ml import features_extended as fe


def _predictor() -> ap.AdvancedPredictor:
    p = ap.AdvancedPredictor.__new__(ap.AdvancedPredictor)
    p._dl_failure_count = 0
    p._last_feature_window = None
    p._min_bars = 1
    p._feature_names = None
    return p


@pytest.fixture
def stub_features(monkeypatch):
    """Base features are a plain frame; the data-layer injection is a spy."""
    base = pd.DataFrame({"f_base": [1.0, 2.0, 3.0]})
    monkeypatch.setattr(fe, "build_extended_features", lambda *a, **k: (base.copy(), None))

    calls: list[object] = []

    def _inject(X, as_of=None):
        calls.append(as_of)
        X = X.copy()
        X["dl_spread"] = 0.35
        return X

    monkeypatch.setattr(fe, "add_data_layer_features", _inject)
    return calls


def test_training_update_opts_out_of_the_data_layer(monkeypatch):
    p = _predictor()
    seen: dict[str, object] = {}

    def _spy(ohlcv, macro_df=None, symbol="XAUUSD", as_of=None, include_data_layer=True):
        seen["include_data_layer"] = include_data_layer

    monkeypatch.setattr(ap, "ONLINE_LEARNING_ENABLED", True)
    monkeypatch.setattr(ap.AdvancedPredictor, "_load", lambda self: True)
    monkeypatch.setattr(p, "_build_features", _spy)

    assert p.update(pd.DataFrame({"close": [1.0, 2.0]}), 1) is False
    assert seen["include_data_layer"] is False


def test_live_predict_path_keeps_the_data_layer(stub_features):
    p = _predictor()
    X = p._build_features(pd.DataFrame({"close": [1.0]}))
    assert stub_features == [None], "inference must still inject the data layer"
    assert "dl_spread" in X.columns


def test_opt_out_really_skips_the_injection(stub_features):
    p = _predictor()
    X = p._build_features(pd.DataFrame({"close": [1.0]}), include_data_layer=False)
    assert stub_features == [], "include_data_layer=False must not call the injection"
    assert "dl_spread" not in X.columns
    assert "f_base" in X.columns
