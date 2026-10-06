from __future__ import annotations

import asyncio
from datetime import UTC, datetime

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
