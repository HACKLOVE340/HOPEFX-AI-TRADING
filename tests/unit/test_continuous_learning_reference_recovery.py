"""PSI baselines require measured historical inputs and retry unavailable history."""

from unittest.mock import AsyncMock

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_reference_excludes_unavailable_macro_and_live_features(monkeypatch):
    import ml.continuous_learning as cl
    import ml.features_extended as features_module

    idx = pd.date_range("2025-01-01", periods=300, freq="1D", tz="UTC")
    frame = pd.DataFrame(
        {"open": 2000.0, "high": 2001.0, "low": 1999.0, "close": 2000.5, "volume": 100.0},
        index=idx,
    )
    external = [
        "im_gold_dxy_div",
        "im_gold_strong_demand",
        "cot_large_spec_proxy",
        "cot_cb_buying_proxy",
        "cot_cb_buying_freq20",
        "cot_geopolitical",
        "cot_geo_score20",
        "macro_dxy_ret",
        "dl_spread",
    ]

    def build(_frame, **kwargs):
        assert kwargs["macro_df"] is None
        features = pd.DataFrame({"mom": np.linspace(0.0, 1.0, len(idx))}, index=idx)
        for name in external:
            features[name] = 0.0
        return features, pd.Series(dtype=float)

    monkeypatch.setattr(features_module, "build_extended_features", build)
    pipe = cl.ContinuousLearningPipeline()
    pipe._data_store = type("Store", (), {"to_ohlcv_df": AsyncMock(return_value=frame)})()
    await pipe._initialize_reference_distributions()
    assert set(pipe._drift_detector._reference_distributions) == {"mom"}
    for name in external:
        pipe.add_feature_observation(name, 0.5)
    coverage = pipe.health()["feature_drift_coverage"]
    assert set(coverage["unreferenced_observed_features"]) == set(external)


@pytest.mark.asyncio
async def test_monitor_retries_reference_when_startup_history_was_missing(monkeypatch):
    import ml.continuous_learning as cl

    pipe = cl.ContinuousLearningPipeline()
    pipe._running = True
    pipe._initialize_reference_distributions = AsyncMock()
    pipe._resolve_pending_outcomes = AsyncMock()
    pipe._check_promotions = AsyncMock()

    async def end_cycle(_seconds):
        pipe._running = False

    monkeypatch.setattr(cl.asyncio, "sleep", end_cycle)
    await pipe._monitoring_loop()
    pipe._initialize_reference_distributions.assert_awaited_once()
    assert pipe.health()["drift_reference_ready"] is False
