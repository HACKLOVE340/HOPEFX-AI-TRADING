from __future__ import annotations

import asyncio

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit


class _Bus:
    def __init__(self):
        self.started = asyncio.Event()
        self.handler = None

    async def run_subscriber(self, channel, handler):
        assert channel == "ml:prediction"
        self.handler = handler
        self.started.set()
        await asyncio.Event().wait()


class _NamedModel:
    feature_names_in_ = np.array(["mom", "vol"])

    def predict_proba(self, frame):
        assert isinstance(frame, pd.DataFrame)
        assert list(frame.columns) == ["mom", "vol"]
        return np.array([[0.2, 0.8]])


@pytest.mark.asyncio
async def test_prediction_stream_uses_redis_aware_subscriber_and_scores_named_features():
    from ml.continuous_learning import ContinuousLearningPipeline

    bus = _Bus()
    pipe = ContinuousLearningPipeline()
    pipe._shadow.deploy_shadow("candidate", _NamedModel())
    await pipe.start(event_bus=bus)
    await asyncio.wait_for(bus.started.wait(), timeout=1)

    await bus.handler({"features": {"vol": 2.0, "mom": 1.0, "extra": 9.0}, "probability": 0.7})
    result = pipe._shadow.get_shadow_results()["candidate"]
    assert result.predictions == 1

    await pipe.stop()


@pytest.mark.asyncio
async def test_trade_outcome_is_recorded_without_crediting_shadow_pnl():
    from ml.continuous_learning import ContinuousLearningPipeline

    pipe = ContinuousLearningPipeline()
    await pipe.record_trade_outcome({"type": "closed", "pnl": 25.0})
    assert pipe.health()["trade_outcome_count"] == 1
    assert pipe._shadow.get_shadow_results() == {}


@pytest.mark.asyncio
async def test_start_is_idempotent_for_monitor_and_prediction_tasks():
    from ml.continuous_learning import ContinuousLearningPipeline

    bus = _Bus()
    pipe = ContinuousLearningPipeline()
    await pipe.start(event_bus=bus)
    first_monitor = pipe._monitor_task
    first_prediction = pipe._prediction_task
    await pipe.start(event_bus=bus)
    assert pipe._monitor_task is first_monitor
    assert pipe._prediction_task is first_prediction
    await pipe.stop()
