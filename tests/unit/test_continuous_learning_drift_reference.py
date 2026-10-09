from __future__ import annotations

from datetime import UTC

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit


class _ReferenceStore:
    def __init__(self, bars: int = 400):
        self.bars = bars
        self.calls: list[tuple[str, int, int]] = []

    async def to_ohlcv_df(self, symbol: str, timeframe_s: int, limit: int):
        self.calls.append((symbol, timeframe_s, limit))
        idx = pd.date_range("2025-01-01", periods=self.bars, freq="1D", tz=UTC)
        base = pd.Series(np.linspace(2000.0, 2100.0, self.bars), index=idx)
        return pd.DataFrame(
            {
                "open": base,
                "high": base + 1.0,
                "low": base - 1.0,
                "close": base + 0.25,
                "volume": 100.0,
            },
            index=idx,
        )


@pytest.mark.asyncio
async def test_drift_reference_uses_real_async_tick_store_and_canonical_features(monkeypatch):
    import ml.continuous_learning as cl
    import ml.features_extended as features_module

    store = _ReferenceStore(bars=400)

    def _build(frame, **kwargs):
        assert len(frame) == 400
        assert kwargs["horizon"] == 1
        assert kwargs["drop_unlabelled"] is False
        idx = frame.index[-300:]
        return (
            pd.DataFrame(
                {
                    "mom": np.linspace(-1.0, 1.0, len(idx)),
                    "vol": np.linspace(0.1, 0.8, len(idx)),
                },
                index=idx,
            ),
            pd.Series(np.zeros(len(idx)), index=idx),
        )

    monkeypatch.setattr(features_module, "build_extended_features", _build)
    monkeypatch.setattr(cl, "_DRIFT_REFERENCE_BARS", 400)
    monkeypatch.setattr(cl, "_DRIFT_REFERENCE_MIN_SAMPLES", 100)

    pipe = cl.ContinuousLearningPipeline()
    pipe._data_store = store
    await pipe._initialize_reference_distributions()

    assert store.calls == [("XAU_USD", cl._CONTINUOUS_TIMEFRAME_S, 400)]
    refs = pipe._drift_detector._reference_distributions
    assert set(refs) == {"mom", "vol"}
    assert len(refs["mom"]) == 300
    health = pipe.health()
    assert health["drift_reference_ready"] is True
    assert health["drift_reference_feature_count"] == 2


@pytest.mark.asyncio
async def test_drift_reference_stays_unmeasured_when_real_history_is_insufficient(monkeypatch):
    import ml.continuous_learning as cl

    store = _ReferenceStore(bars=80)
    monkeypatch.setattr(cl, "_DRIFT_REFERENCE_BARS", 400)
    monkeypatch.setattr(cl, "_DRIFT_REFERENCE_MIN_SAMPLES", 100)

    pipe = cl.ContinuousLearningPipeline()
    pipe._data_store = store
    await pipe._initialize_reference_distributions()

    assert pipe._drift_detector._reference_distributions == {}
    health = pipe.health()
    assert health["drift_reference_ready"] is False
    assert health["drift_reference_feature_count"] == 0
