from __future__ import annotations

import asyncio
from datetime import UTC

import pandas as pd
import pytest

pytestmark = pytest.mark.unit


def _event(decision_id: str) -> dict:
    return {
        "type": "prediction",
        "scored": True,
        "decision_id": decision_id,
        "symbol": "XAU_USD",
        "timeframe_s": 86400,
        "bar_timestamp": "2026-10-01T00:00:00+00:00",
        "bar_close": 100.0,
        "features": {"mom": 1.5, "vol": 0.3},
        "probability": 0.62,
        "model_version": "champion",
    }


@pytest.mark.asyncio
async def test_repeated_scores_on_same_bar_do_not_inflate_drift_window():
    from ml.continuous_learning import ContinuousLearningPipeline

    pipe = ContinuousLearningPipeline()

    await pipe._on_prediction(_event("d1"))
    await pipe._on_prediction(_event("d2"))

    assert pipe._drift_detector._current_window["mom"] == [1.5]
    assert pipe._drift_detector._current_window["vol"] == [0.3]
    assert pipe.health()["drift_observed_market_bars"] == 1


class _SlowOutcomeStore:
    async def to_ohlcv_df(self, symbol: str, timeframe_s: int, limit: int):
        assert symbol == "XAU_USD"
        assert timeframe_s == 86400
        await asyncio.sleep(0)
        idx = pd.date_range("2026-10-01", periods=2, freq="1D", tz=UTC)
        return pd.DataFrame(
            {
                "open": [100.0, 101.0],
                "high": [101.0, 103.0],
                "low": [99.0, 100.0],
                "close": [100.0, 102.0],
                "volume": [100.0, 100.0],
            },
            index=idx,
        )


@pytest.mark.asyncio
async def test_concurrent_outcome_resolution_credits_one_market_bar_once():
    from ml.continuous_learning import (
        ContinuousLearningPipeline,
        PendingShadowObservation,
    )

    pipe = ContinuousLearningPipeline()
    pipe._data_store = _SlowOutcomeStore()
    pipe._shadow.deploy_shadow(
        "candidate",
        object(),
        symbol="XAU_USD",
        timeframe_s=86400,
    )

    anchor = pd.Timestamp("2026-10-01T00:00:00+00:00").to_pydatetime()
    pending = PendingShadowObservation(
        decision_id="d1",
        symbol="XAU_USD",
        timeframe_s=86400,
        bar_timestamp=anchor,
        anchor_close=100.0,
        champion_prediction=0.40,
        shadow_predictions={"candidate": 0.80},
    )
    pipe._pending_predictions[pending.decision_id] = pending
    pipe._pending_bar_keys[(pending.symbol, pending.timeframe_s, pending.bar_timestamp)] = pending.decision_id

    await asyncio.gather(
        pipe._resolve_pending_outcomes(),
        pipe._resolve_pending_outcomes(),
    )

    result = pipe._shadow.get_shadow_results()["candidate"]
    assert result.predictions == 1
    assert result.correct_predictions == 1
    assert result.champion_correct_predictions == 0
    assert pipe.health()["pending_shadow_outcomes"] == 0
    assert pipe.health()["resolved_shadow_outcomes"] == 1
