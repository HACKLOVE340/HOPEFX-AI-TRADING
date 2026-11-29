from __future__ import annotations

import asyncio
from datetime import UTC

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


class _OutcomeStore:
    def __init__(self):
        self.index = pd.date_range("2026-01-01", periods=8, freq="1D", tz=UTC)

    async def to_ohlcv_df(self, symbol: str, timeframe_s: int, limit: int):
        assert symbol == "XAU_USD"
        assert timeframe_s == 86400
        close = pd.Series(np.arange(100.0, 108.0), index=self.index)
        return pd.DataFrame(
            {
                "open": close - 0.1,
                "high": close + 0.2,
                "low": close - 0.2,
                "close": close,
                "volume": 100.0,
            },
            index=self.index,
        )


def _event(store: _OutcomeStore, i: int) -> dict:
    return {
        "type": "prediction",
        "scored": True,
        "decision_id": f"d{i}",
        "symbol": "XAU_USD",
        "timeframe_s": 86400,
        "bar_timestamp": store.index[i].isoformat(),
        "bar_close": float(100 + i),
        "features": {"vol": 2.0, "mom": 1.0, "extra": 9.0},
        "probability": 0.3,
        "model_version": "champion",
    }


@pytest.mark.asyncio
async def test_prediction_stream_scores_named_features_but_waits_for_real_outcome():
    from ml.continuous_learning import ContinuousLearningPipeline

    bus = _Bus()
    store = _OutcomeStore()
    pipe = ContinuousLearningPipeline()
    pipe._shadow.deploy_shadow(
        "candidate",
        _NamedModel(),
        symbol="XAU_USD",
        timeframe_s=86400,
    )
    await pipe.start(event_bus=bus, data_store=store)
    await asyncio.wait_for(bus.started.wait(), timeout=1)

    await bus.handler(_event(store, 0))
    result = pipe._shadow.get_shadow_results()["candidate"]
    assert result.predictions == 0
    assert pipe.health()["pending_shadow_outcomes"] == 1

    await pipe._resolve_pending_outcomes()
    result = pipe._shadow.get_shadow_results()["candidate"]
    assert result.predictions == 1
    assert result.correct_predictions == 1
    assert result.champion_correct_predictions == 0
    assert result.challenger_only_wins == 1
    assert pipe.health()["pending_shadow_outcomes"] == 0

    await pipe.stop()


@pytest.mark.asyncio
async def test_duplicate_decision_id_cannot_be_counted_twice():
    from ml.continuous_learning import ContinuousLearningPipeline

    store = _OutcomeStore()
    pipe = ContinuousLearningPipeline()
    pipe._data_store = store
    pipe._shadow.deploy_shadow(
        "candidate",
        _NamedModel(),
        symbol="XAU_USD",
        timeframe_s=86400,
    )

    event = _event(store, 0)
    await pipe._on_prediction(event)
    await pipe._resolve_pending_outcomes()
    assert pipe._shadow.get_shadow_results()["candidate"].predictions == 1

    await pipe._on_prediction(event)
    await pipe._resolve_pending_outcomes()
    assert pipe._shadow.get_shadow_results()["candidate"].predictions == 1


@pytest.mark.asyncio
async def test_fallback_or_unscored_event_never_becomes_shadow_evidence():
    from ml.continuous_learning import ContinuousLearningPipeline

    store = _OutcomeStore()
    pipe = ContinuousLearningPipeline()
    pipe._data_store = store
    pipe._shadow.deploy_shadow(
        "candidate",
        _NamedModel(),
        symbol="XAU_USD",
        timeframe_s=86400,
    )

    event = _event(store, 0)
    event["scored"] = False
    event["model_version"] = "fallback"
    await pipe._on_prediction(event)

    assert pipe._shadow.get_shadow_results()["candidate"].predictions == 0
    assert pipe.health()["pending_shadow_outcomes"] == 0


@pytest.mark.asyncio
async def test_real_score_to_outcome_reaches_registry_gate_but_cannot_bypass_it(monkeypatch):
    import ml.continuous_learning as cl

    class _Registry:
        def __init__(self):
            self.calls = []

        def promote(self, version_id):
            self.calls.append(version_id)
            raise RuntimeError("artifact-bound trade evidence missing")

    monkeypatch.setattr(cl, "_SHADOW_MIN_PREDICTIONS", 5)
    monkeypatch.setattr(cl, "_CHAMPION_MIN_IMPROVEMENT", 0.02)

    store = _OutcomeStore()
    pipe = cl.ContinuousLearningPipeline()
    pipe._data_store = store
    pipe._shadow.deploy_shadow(
        "candidate",
        _NamedModel(),
        symbol="XAU_USD",
        timeframe_s=86400,
    )

    for i in range(6):
        await pipe._on_prediction(_event(store, i))
    await pipe._resolve_pending_outcomes()

    result = pipe._shadow.get_shadow_results()["candidate"]
    assert result.predictions == 6
    assert result.accuracy == 1.0
    assert result.champion_accuracy == 0.0
    assert result.pnl_improvement > 0.02

    registry = _Registry()
    gate = cl.ChampionChallenger(registry)
    from types import SimpleNamespace

    approved = SimpleNamespace(
        finished_at="x", hyperparameters={"version_id": "candidate"}, author="alice", approvals=("bob",)
    )
    assert await gate.promote_if_ready(pipe._shadow, "candidate", approved_run=approved) is False
    assert registry.calls == ["candidate"]
    assert pipe._shadow.get_shadow_results()["candidate"].state is cl.ShadowState.RUNNING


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


@pytest.mark.asyncio
async def test_shadow_deployment_refuses_missing_serving_provenance():
    from ml.continuous_learning import ContinuousLearningPipeline

    class _Registry:
        def get_version(self, version_id):
            return {"name": version_id, "state": "staging", "symbol": "XAU_USD"}

        def load_model(self, version_id):
            raise AssertionError("unproven candidate must not be deserialized")

    pipe = ContinuousLearningPipeline()
    pipe._model_registry = _Registry()
    await pipe._deploy_shadow("candidate")

    assert pipe._shadow.get_shadow_results() == {}


@pytest.mark.asyncio
async def test_shadow_deployment_loads_verified_staging_candidate_with_provenance():
    from ml.continuous_learning import ContinuousLearningPipeline

    model = _NamedModel()

    class _Registry:
        def get_version(self, version_id):
            return {
                "name": version_id,
                "state": "staging",
                "symbol": "XAU_USD",
                "timeframe_s": 86400,
                "target_horizon_bars": 1,
            }

        def load_model(self, version_id):
            return model

    pipe = ContinuousLearningPipeline()
    pipe._model_registry = _Registry()
    await pipe._deploy_shadow("candidate")

    assert "candidate" in pipe._shadow.get_shadow_results()
    assert pipe._shadow._shadow_models["candidate"] is model


@pytest.mark.asyncio
async def test_repeated_scores_on_one_market_bar_create_only_one_shadow_sample():
    from ml.continuous_learning import ContinuousLearningPipeline

    store = _OutcomeStore()
    pipe = ContinuousLearningPipeline()
    pipe._data_store = store
    pipe._shadow.deploy_shadow(
        "candidate",
        _NamedModel(),
        symbol="XAU_USD",
        timeframe_s=86400,
    )

    first = _event(store, 0)
    second = dict(first)
    second["decision_id"] = "same-bar-new-decision"
    second["probability"] = 0.4

    await pipe._on_prediction(first)
    await pipe._on_prediction(second)
    await pipe._resolve_pending_outcomes()

    result = pipe._shadow.get_shadow_results()["candidate"]
    assert result.predictions == 1
    assert pipe.health()["pending_shadow_outcomes"] == 0

    # A delayed third call for the already-resolved bar also cannot reopen it.
    third = dict(first)
    third["decision_id"] = "same-bar-after-resolution"
    await pipe._on_prediction(third)
    await pipe._resolve_pending_outcomes()

    assert pipe._shadow.get_shadow_results()["candidate"].predictions == 1


@pytest.mark.asyncio
async def test_shadow_deployment_refuses_feature_set_incompatible_candidate():
    from ml.continuous_learning import ContinuousLearningPipeline
    from ml.feature_set import MODEL_ATTR

    class _OldModel:
        feature_names_in_ = np.array(["ri_regime_mom"])

        def predict_proba(self, frame):
            return np.array([[0.2, 0.8]])

    model = _OldModel()
    setattr(model, MODEL_ATTR, 1)

    class _Registry:
        def get_version(self, version_id):
            return {
                "name": version_id,
                "state": "staging",
                "symbol": "XAU_USD",
                "timeframe_s": 86400,
                "target_horizon_bars": 1,
            }

        def load_model(self, version_id):
            return model

    pipe = ContinuousLearningPipeline()
    pipe._model_registry = _Registry()
    await pipe._deploy_shadow("candidate")

    assert pipe._shadow.get_shadow_results() == {}
