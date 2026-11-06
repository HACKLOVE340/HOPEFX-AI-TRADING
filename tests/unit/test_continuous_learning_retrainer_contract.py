from __future__ import annotations

import asyncio
from datetime import UTC

import pandas as pd
import pytest

pytestmark = pytest.mark.unit


class _TickStore:
    def __init__(self):
        self.timeframe_s = None

    async def to_ohlcv_df(self, symbol: str, timeframe_s: int, limit: int):
        assert symbol == "XAU_USD"
        assert limit >= 1000
        self.timeframe_s = timeframe_s
        freq = "1D" if timeframe_s == 86400 else "1h"
        idx = pd.date_range("2022-01-01", periods=1200, freq=freq, tz=UTC)
        base = pd.Series(range(1200), index=idx, dtype=float) / 100 + 2000
        return pd.DataFrame(
            {
                "open": base,
                "high": base + 1,
                "low": base - 1,
                "close": base + 0.25,
                "volume": 100.0,
            },
            index=idx,
        )


def test_retrainer_reads_the_actual_async_tick_store_api():
    from ml.continuous_learning import RetrainingOrchestrator

    import ml.continuous_learning as cl

    retrainer = RetrainingOrchestrator()
    store = _TickStore()
    retrainer._data_store = store
    frame = asyncio.run(retrainer._collect_training_data())

    assert frame is not None
    assert store.timeframe_s == cl._CONTINUOUS_TIMEFRAME_S
    assert len(frame) == 1200
    assert list(frame.columns) == ["open", "high", "low", "close", "volume"]


def test_unnamed_numpy_history_is_refused():
    import numpy as np

    from ml.continuous_learning import RetrainingOrchestrator

    assert RetrainingOrchestrator._as_ohlcv_frame(np.zeros((1200, 5))) is None


def test_shadow_admission_does_not_claim_unmeasured_sharpe(tmp_path, monkeypatch):
    from ml.continuous_learning import RetrainingOrchestrator

    candidate = tmp_path / "candidate.pkl"
    candidate.write_bytes(b"x")
    retrainer = RetrainingOrchestrator()
    metrics = {
        "oos_accuracy": 0.61,
        "oos_majority_baseline_accuracy": 0.55,
        "oos_auc": 0.58,
        "oos_auc_ci_low": 0.52,
    }
    assert asyncio.run(retrainer._validate_model(candidate, metrics)) is True


def test_shadow_admission_refuses_unmeasured_auc_confidence_bound(tmp_path):
    from ml.continuous_learning import RetrainingOrchestrator

    candidate = tmp_path / "candidate.pkl"
    candidate.write_bytes(b"x")
    retrainer = RetrainingOrchestrator()
    metrics = {
        "oos_accuracy": 0.61,
        "oos_majority_baseline_accuracy": 0.55,
        "oos_auc": 0.58,
    }

    assert asyncio.run(retrainer._validate_model(candidate, metrics)) is False


def test_registry_entry_gets_serving_timeframe_and_target_provenance(tmp_path):
    from ml.continuous_learning import RetrainingOrchestrator, _CONTINUOUS_TIMEFRAME_S

    class _Registry:
        def __init__(self):
            self.kwargs = None

        def register(self, **kwargs):
            self.kwargs = kwargs
            return {"name": kwargs["name"]}

    artifact = tmp_path / "challenger.pkl"
    artifact.write_bytes(b"candidate")
    registry = _Registry()
    retrainer = RetrainingOrchestrator()
    retrainer._model_registry = registry
    metrics = {
        "oos_accuracy": 0.61,
        "oos_auc": 0.58,
        "oos_p_value": 0.01,
        "oos_auc_ci_low": 0.52,
        "oos_majority_baseline_accuracy": 0.55,
        "oos_balanced_accuracy": 0.60,
        "oos_base_rate": 0.53,
        "feature_count": 12,
        "data_end": "2026-10-05T00:00:00+00:00",
        "timeframe_s": _CONTINUOUS_TIMEFRAME_S,
        "target_horizon_bars": 1,
    }

    asyncio.run(retrainer._register_model(artifact, metrics))

    assert registry.kwargs["symbol"] == "XAU_USD"
    assert registry.kwargs["timeframe_s"] == _CONTINUOUS_TIMEFRAME_S
    assert registry.kwargs["target_horizon_bars"] == 1


def test_continuous_challenger_artifact_is_stamped_with_current_feature_set(tmp_path, monkeypatch):
    import importlib
    import numpy as np

    joblib = importlib.import_module("joblib")

    import ml.continuous_learning as cl
    import ml.features_extended as fe
    import ml.oos_skill as oskill
    from ml.feature_set import FEATURE_SET_VERSION, model_feature_set_version

    idx = pd.date_range("2020-01-01", periods=1200, freq="1D", tz=UTC)
    training = pd.DataFrame(
        {
            "open": np.linspace(1800.0, 1900.0, len(idx)),
            "high": np.linspace(1801.0, 1901.0, len(idx)),
            "low": np.linspace(1799.0, 1899.0, len(idx)),
            "close": np.linspace(1800.5, 1900.5, len(idx)),
            "volume": 100.0,
        },
        index=idx,
    )
    X = pd.DataFrame(
        {
            "mom": np.sin(np.arange(1200) / 20.0),
            "vol": np.cos(np.arange(1200) / 17.0),
        },
        index=idx,
    )
    y = pd.Series((np.arange(1200) % 2).astype(int), index=idx)

    monkeypatch.setattr(fe, "build_extended_features", lambda *a, **k: (X, y))
    monkeypatch.setattr(
        oskill,
        "oos_skill_metrics",
        lambda *a, **k: {
            "oos_accuracy": 0.61,
            "oos_balanced_accuracy": 0.61,
            "oos_auc": 0.62,
            "oos_base_rate": 0.5,
            "oos_majority_baseline_accuracy": 0.5,
            "oos_p_value_vs_majority": 0.01,
            "oos_auc_ci_low": 0.53,
            "oos_auc_ci_high": 0.70,
        },
    )
    monkeypatch.setenv("ML_CONTINUOUS_RF_ESTIMATORS", "50")
    monkeypatch.chdir(tmp_path)

    retrainer = cl.RetrainingOrchestrator()
    model_path, metrics = asyncio.run(retrainer._train_model(training))

    assert model_path is not None
    loaded = joblib.load(model_path)
    assert model_feature_set_version(loaded) == FEATURE_SET_VERSION
    assert metrics["feature_set_version"] == FEATURE_SET_VERSION


@pytest.mark.asyncio
async def test_failed_retrain_cooldown_does_not_sleep_or_hold_monitoring(monkeypatch):
    import ml.continuous_learning as cl

    retrainer = cl.RetrainingOrchestrator()

    async def _no_data():
        return None

    sleep_calls: list[float] = []

    async def _sleep(seconds):
        sleep_calls.append(float(seconds))

    monkeypatch.setattr(retrainer, "_collect_training_data", _no_data)
    monkeypatch.setattr(cl.asyncio, "sleep", _sleep)

    report = cl.DriftReport(
        timestamp=cl.datetime.now(cl.UTC),
        drift_type=cl.DriftType.FEATURE_DRIFT,
        score=1.0,
        threshold=0.2,
        is_drifted=True,
    )
    lease = object()  # insufficient-data path never reaches lease.ensure_owned()

    result = await retrainer._trigger_retraining_locked(report, lease)

    assert result is None
    assert sleep_calls == []
    assert retrainer.state == cl.RetrainingState.IDLE
    assert retrainer.can_retrain is False
    assert retrainer.failure_cooldown_remaining_s > 0
    assert retrainer._last_failure_at is not None


def test_failed_retrain_cooldown_expires_without_mutating_success_timestamp():
    import ml.continuous_learning as cl

    retrainer = cl.RetrainingOrchestrator()
    retrainer._last_failure_at = cl.datetime.now(cl.UTC) - cl.timedelta(minutes=2)
    retrainer._failure_cooldown_until = cl.datetime.now(cl.UTC) - cl.timedelta(seconds=1)

    assert retrainer.can_retrain is True
    assert retrainer.failure_cooldown_remaining_s == 0.0
    assert retrainer._last_retrain is None
