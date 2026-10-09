from __future__ import annotations

import asyncio
from datetime import UTC

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit


def test_legacy_active_registry_horizon_resolves_only_when_provenance_agrees():
    from ml.model_registry import resolve_target_horizon_bars

    assert resolve_target_horizon_bars({"horizon": 5, "hold_period_bars": 5}) == 5
    assert resolve_target_horizon_bars({"target_horizon_bars": 5, "horizon": 5}) == 5
    assert resolve_target_horizon_bars({"target_horizon_bars": 1, "horizon": 5}) is None
    assert resolve_target_horizon_bars({"horizon": 5.5}) is None
    assert resolve_target_horizon_bars({}) is None


def test_retrainer_inherits_active_five_bar_horizon():
    from ml.continuous_learning import RetrainingOrchestrator

    class _Registry:
        def active_version(self):
            return {"name": "xgb_horizon5_v3", "horizon": 5, "hold_period_bars": 5}

    retrainer = RetrainingOrchestrator()
    retrainer._model_registry = _Registry()

    assert retrainer._resolve_retraining_target_horizon() == 5


@pytest.mark.asyncio
async def test_five_bar_shadow_outcome_uses_exact_fifth_bar_not_next_bar():
    from ml.continuous_learning import ContinuousLearningPipeline

    class _Model:
        feature_names_in_ = np.array(["mom"])

        def predict_proba(self, frame):
            return np.array([[0.1, 0.9]])

    class _Store:
        def __init__(self):
            self.index = pd.date_range("2026-09-20", periods=12, freq="1D", tz=UTC)

        async def to_ohlcv_df(self, symbol: str, timeframe_s: int, limit: int):
            close = pd.Series(
                [100.0, 95.0, 94.0, 93.0, 92.0, 110.0, 111.0, 112.0, 113.0, 114.0, 115.0, 116.0],
                index=self.index,
            )
            return pd.DataFrame(
                {
                    "open": close,
                    "high": close + 1.0,
                    "low": close - 1.0,
                    "close": close,
                    "volume": 100.0,
                },
                index=self.index,
            )

    store = _Store()
    pipe = ContinuousLearningPipeline()
    pipe._data_store = store
    pipe._shadow.deploy_shadow(
        "candidate_h5",
        _Model(),
        symbol="XAU_USD",
        timeframe_s=86400,
        target_horizon_bars=5,
    )

    event = {
        "type": "prediction",
        "scored": True,
        "decision_id": "h5-d1",
        "symbol": "XAU_USD",
        "timeframe_s": 86400,
        "target_horizon_bars": 5,
        "bar_timestamp": store.index[0].isoformat(),
        "bar_close": 100.0,
        "features": {"mom": 1.0},
        "probability": 0.2,
        "model_version": "xgb_horizon5_v3",
    }

    await pipe._on_prediction(event)
    await pipe._resolve_pending_outcomes()

    result = pipe._shadow.get_shadow_results()["candidate_h5"]
    assert result.predictions == 1
    assert result.correct_predictions == 1
    assert result.champion_correct_predictions == 0
    assert result.challenger_only_wins == 1


@pytest.mark.asyncio
async def test_shadow_model_with_wrong_horizon_is_not_compared():
    from ml.continuous_learning import ShadowDeployment

    class _Model:
        feature_names_in_ = np.array(["mom"])

        def predict_proba(self, frame):
            return np.array([[0.2, 0.8]])

    shadow = ShadowDeployment()
    shadow.deploy_shadow(
        "one_bar_candidate",
        _Model(),
        symbol="XAU_USD",
        timeframe_s=86400,
        target_horizon_bars=1,
    )

    predictions = await shadow.run_shadow_prediction(
        {"mom": 1.0},
        champion_prediction=0.6,
        symbol="XAU_USD",
        timeframe_s=86400,
        target_horizon_bars=5,
    )

    assert predictions == {}


def test_training_uses_bound_target_horizon(monkeypatch, tmp_path):
    import ml.continuous_learning as cl
    import ml.features_extended as fe
    import ml.oos_skill as skill_mod

    idx = pd.date_range("2020-01-01", periods=1200, freq="1D", tz=UTC)
    training = pd.DataFrame(
        {
            "open": np.linspace(1800.0, 1900.0, 1200),
            "high": np.linspace(1801.0, 1901.0, 1200),
            "low": np.linspace(1799.0, 1899.0, 1200),
            "close": np.linspace(1800.5, 1900.5, 1200),
            "volume": 100.0,
        },
        index=idx,
    )
    X = pd.DataFrame(
        {"mom": np.sin(np.arange(1200) / 20.0), "vol": np.cos(np.arange(1200) / 17.0)},
        index=idx,
    )
    y = pd.Series((np.arange(1200) % 2).astype(int), index=idx)
    seen: dict[str, int] = {}

    def _build(*args, **kwargs):
        seen["horizon"] = kwargs["horizon"]
        return X, y

    def _skill(y_true, proba, pred, *, block_len):
        seen["block_len"] = block_len
        return {
            "oos_accuracy": 0.61,
            "oos_balanced_accuracy": 0.61,
            "oos_auc": 0.62,
            "oos_base_rate": 0.5,
            "oos_majority_baseline_accuracy": 0.5,
            "oos_p_value_vs_majority": 0.01,
            "oos_auc_ci_low": 0.53,
            "oos_auc_ci_high": 0.70,
        }

    monkeypatch.setattr(fe, "build_extended_features", _build)
    monkeypatch.setattr(skill_mod, "oos_skill_metrics", _skill)
    monkeypatch.setenv("ML_CONTINUOUS_RF_ESTIMATORS", "50")
    monkeypatch.chdir(tmp_path)

    retrainer = cl.RetrainingOrchestrator()
    retrainer._target_horizon_bars = 5
    model_path, metrics = asyncio.run(retrainer._train_model(training))

    assert model_path is not None
    assert seen["horizon"] == 5
    assert seen["block_len"] == 5
    assert metrics["target_horizon_bars"] == 5
