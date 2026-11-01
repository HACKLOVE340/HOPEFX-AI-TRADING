# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
Coverage for two training-path helpers in ml/train_advanced.py.

``fetch_macro`` must degrade to ``None`` (training continues without macro
features) on an empty response or a fetch error, and return the frame on
success. ``build_stacking_ensemble`` must wrap the base models in the
scaler + isotonic-calibrated stacker that the walk-forward evaluation expects.
Construction only: no data is fitted here.
"""

from datetime import datetime, timezone

import pandas as pd

import ml.train_advanced as ta

_START = datetime(2024, 1, 1, tzinfo=timezone.utc)
_END = datetime(2024, 2, 1, tzinfo=timezone.utc)


def test_fetch_macro_returns_none_on_empty_frame(monkeypatch):
    import ml.macro_features as mf

    monkeypatch.setattr(mf, "fetch_macro_history", lambda *a, **k: pd.DataFrame())
    assert ta.fetch_macro(_START, _END) is None


def test_fetch_macro_returns_none_when_fetch_raises(monkeypatch):
    import ml.macro_features as mf

    def _boom(*a, **k):
        raise ConnectionError("macro feed down")

    monkeypatch.setattr(mf, "fetch_macro_history", _boom)
    assert ta.fetch_macro(_START, _END) is None


def test_fetch_macro_returns_frame_on_success(monkeypatch):
    import ml.macro_features as mf

    frame = pd.DataFrame({"DXY": [1.0, 1.1], "VIX": [15.0, 16.0]})
    seen = {}

    def _ok(start, end, interval):
        seen.update(start=start, end=end, interval=interval)
        return frame

    monkeypatch.setattr(mf, "fetch_macro_history", _ok)
    out = ta.fetch_macro(_START, _END)

    assert out is frame
    assert seen == {"start": _START, "end": _END, "interval": "1d"}


def test_stacking_ensemble_is_scaled_and_calibrated_stacker():
    import importlib

    CalibratedClassifierCV = importlib.import_module("sklearn.calibration").CalibratedClassifierCV
    StackingClassifier = importlib.import_module("sklearn.ensemble").StackingClassifier
    Pipeline = importlib.import_module("sklearn.pipeline").Pipeline
    StandardScaler = importlib.import_module("sklearn.preprocessing").StandardScaler

    pipe = ta.build_stacking_ensemble()

    assert isinstance(pipe, Pipeline)
    assert isinstance(pipe.named_steps["scaler"], StandardScaler)
    calibrated = pipe.named_steps["model"]
    assert isinstance(calibrated, CalibratedClassifierCV)
    assert calibrated.method == "isotonic"
    stacker = calibrated.estimator
    assert isinstance(stacker, StackingClassifier)
    assert stacker.passthrough is True
    assert stacker.stack_method == "predict_proba"
    assert len(stacker.estimators) >= 4  # XGB + RF + ExtraTrees + GBM at minimum
