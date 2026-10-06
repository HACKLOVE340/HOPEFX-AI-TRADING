from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pandas as pd
import pytest

pytestmark = pytest.mark.unit


class _TickStore:
    async def to_ohlcv_df(self, symbol: str, timeframe_s: int, limit: int):
        assert symbol == "XAU_USD"
        assert timeframe_s == 900
        assert limit >= 1000
        idx = pd.date_range("2026-01-01", periods=1200, freq="15min", tz=UTC)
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

    retrainer = RetrainingOrchestrator()
    retrainer._data_store = _TickStore()
    frame = asyncio.run(retrainer._collect_training_data())

    assert frame is not None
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
    }
    assert asyncio.run(retrainer._validate_model(candidate, metrics)) is True
