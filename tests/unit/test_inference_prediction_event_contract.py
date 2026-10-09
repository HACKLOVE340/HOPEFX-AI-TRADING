from __future__ import annotations

import asyncio

import pandas as pd
import pytest

pytestmark = pytest.mark.unit


class _Predictor:
    def __init__(self):
        self.last_scored_features = pd.DataFrame({"real_feature": [7.0], "other": [2.0]})


@pytest.mark.asyncio
async def test_prediction_observation_uses_exact_scored_features_and_bar_provenance(monkeypatch):
    from core.event_bus import bus
    from ml.inference_engine import InferenceEngine

    published = []

    async def _publish(channel, message):
        published.append((channel, message))

    monkeypatch.setattr(bus, "publish", _publish)
    index = pd.date_range("2026-01-01", periods=3, freq="1D", tz="UTC")
    ohlcv = pd.DataFrame(
        {"open": [1, 2, 3], "high": [2, 3, 4], "low": [0, 1, 2], "close": [1.5, 2.5, 3.5]},
        index=index,
    )
    engine = InferenceEngine()

    emitted = engine._publish_prediction_observation(
        predictor=_Predictor(),
        ohlcv=ohlcv,
        symbol="XAU_USD",
        probability=0.71,
        direction="long",
        model_version="v1",
        decision_id="d1",
    )
    await asyncio.sleep(0)

    assert emitted is True
    assert len(published) == 1
    channel, message = published[0]
    assert channel == "ml:prediction"
    assert message["scored"] is True
    assert message["features"] == {"real_feature": 7.0, "other": 2.0}
    assert message["timeframe_s"] == 86400
    assert message["bar_timestamp"] == index[-1].isoformat()
    assert message["bar_close"] == 3.5


@pytest.mark.asyncio
async def test_fallback_or_missing_scored_vector_emits_no_learning_event(monkeypatch):
    from core.event_bus import bus
    from ml.inference_engine import InferenceEngine

    published = []

    async def _publish(channel, message):
        published.append((channel, message))

    monkeypatch.setattr(bus, "publish", _publish)
    index = pd.date_range("2026-01-01", periods=2, freq="1D", tz="UTC")
    ohlcv = pd.DataFrame({"close": [1.0, 2.0]}, index=index)
    engine = InferenceEngine()
    predictor = _Predictor()

    assert (
        engine._publish_prediction_observation(
            predictor=predictor,
            ohlcv=ohlcv,
            symbol="XAU_USD",
            probability=0.5,
            direction="neutral",
            model_version="fallback",
            decision_id="d2",
        )
        is False
    )
    predictor.last_scored_features = None
    assert (
        engine._publish_prediction_observation(
            predictor=predictor,
            ohlcv=ohlcv,
            symbol="XAU_USD",
            probability=0.6,
            direction="long",
            model_version="v1",
            decision_id="d3",
        )
        is False
    )
    await asyncio.sleep(0)
    assert published == []
