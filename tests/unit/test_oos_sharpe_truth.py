# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Regression proof: classification bars cannot certify trade-level Sharpe."""

from __future__ import annotations

import hashlib
import json
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd


def test_oos_bar_count_cannot_pass_trade_sharpe_gate(tmp_path, monkeypatch):
    import importlib

    import ml.calibration_metrics as calibration
    import ml.train_advanced as training

    sklearn_calibration = importlib.import_module("sklearn.calibration")
    sklearn_pipeline = importlib.import_module("sklearn.pipeline")

    class PredictionOnlyModel:
        def __init__(self, steps):
            self.steps = steps

        def fit(self, features, targets):
            return self

        def predict(self, features):
            return np.arange(len(features)) % 2

        def predict_proba(self, features):
            p = np.where(np.arange(len(features)) % 2, 0.9, 0.1)
            return np.column_stack((1 - p, p))

    monkeypatch.setitem(sys.modules, "xgboost", SimpleNamespace(XGBClassifier=lambda **kw: object()))
    monkeypatch.setattr(sklearn_calibration, "CalibratedClassifierCV", lambda *args, **kw: object())
    monkeypatch.setattr(sklearn_pipeline, "Pipeline", PredictionOnlyModel)
    monkeypatch.setattr(training, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(training, "archive_artifact_before_overwrite", lambda *args, **kw: None)
    # The training report now binds its metadata to the saved artifact bytes.
    # Keep model serialization lightweight while producing a real artifact.
    monkeypatch.setattr(training.joblib, "dump", lambda model, path: path.write_bytes(b"test model artifact"))
    monkeypatch.setattr(calibration, "calibration_report", lambda *args, **kw: None)

    # 700 held-out classification bars, with no entries/exits or trade returns.
    dates = pd.date_range("2020-01-01", periods=700, freq="D")
    features = pd.DataFrame({"signal": np.arange(700)}, index=dates)
    labels = pd.Series(np.arange(700) % 2, index=dates)
    result = training.oos_eval_advanced(features.iloc[:100], labels.iloc[:100], features, labels)
    meta = json.loads((tmp_path / "advanced_oos_meta.json").read_text())

    assert result["oos_size"] == meta["oos_n"] == 700
    assert meta["model_sha256"] == hashlib.sha256((tmp_path / "advanced_oos.pkl").read_bytes()).hexdigest()
    for evidence in (result["sharpe_gate"], meta["sharpe_gate"]):
        assert evidence["gate_passed"] is False
        assert evidence["status"] == "unmeasured"
        assert evidence.get("n_trades") is None
        assert evidence.get("sharpe") is None
        assert evidence.get("se") is None
    assert "unmeasured" in meta["sharpe_note"].lower()


def test_trade_level_sharpe_gate_rejects_count_when_se_exceeds_limit():
    from ml.train_advanced import sharpe_gate_check

    gate = sharpe_gate_check(n_trades=600, sharpe=10.0, target_n=600)
    assert gate["n_trades"] == 600
    assert gate["se"] > 0.10
    assert gate["gate_passed"] is False
