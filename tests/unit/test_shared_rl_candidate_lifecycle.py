from __future__ import annotations

import importlib
import math
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


class _Box:
    __slots__ = ("low", "high", "shape", "dtype")

    def __init__(self, low, high, shape, dtype):
        self.low = low
        self.high = high
        self.shape = shape
        self.dtype = dtype


class _Discrete:
    __slots__ = ("n",)

    def __init__(self, count):
        self.n = count


class ConstantProbabilityClassifier:
    __slots__ = ("classes_",)

    def fit(self, X, y):
        self.classes_ = np.array([0, 1])
        return self

    def predict_proba(self, X):
        return np.tile([0.4, 0.6], (len(X), 1))


def _candles(rows: int = 300):
    result = []
    previous = 2000.0
    for index in range(rows):
        close = 2000 + 0.08 * index + 18 * math.sin(index / 4.0) + 7 * math.sin(index / 1.7)
        opened = previous
        result.append(
            {
                "timestamp": (pd.Timestamp("2024-01-01", tz="UTC") + pd.Timedelta(hours=index)).isoformat(),
                "open": opened,
                "high": max(opened, close) + 2.5,
                "low": min(opened, close) - 2.5,
                "close": close,
                "volume": 100 + index,
            }
        )
        previous = close
    return result


def _environment(monkeypatch):
    gym = ModuleType("gymnasium")
    gym.Env = object
    gym.spaces = SimpleNamespace(Box=_Box, Discrete=_Discrete)
    monkeypatch.setitem(sys.modules, "gymnasium", gym)
    rl = importlib.import_module("ml.rl_agent")
    vector_store = importlib.import_module("research.vector_store")
    monkeypatch.setattr(vector_store, "_WINDOW", 50)
    monkeypatch.setattr(vector_store, "_compute_features", lambda window: np.arange(32, dtype=np.float32))
    return rl


def _bundle_and_store(tmp_path: Path, candles):
    models = importlib.import_module("database.models")
    engine = create_engine("sqlite:///:memory:")
    models.TrainingDatasetManifest.__table__.create(engine)
    models.LearningExperienceEvent.__table__.create(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    store_module = importlib.import_module("ai.learning.experience_store")
    store = store_module.DurableExperienceStore(factory, tenant_id="tenant-alpha")
    pipeline = importlib.import_module("ml.shared_learning")
    bundle = pipeline.build_shared_learning_bundle_from_candles(
        candles,
        tenant_id="tenant-alpha",
        symbol="XAU_USD",
        timeframe="H1",
        code_revision="a" * 40,
        artifact_dir=tmp_path / "ml-artifacts",
        horizon_bars=1,
        estimator_factory=ConstantProbabilityClassifier,
    )
    store.persist_bundle(bundle)
    return engine, store, bundle


def _fake_training(monkeypatch, rl, calls):
    def fake_train(self, env, timesteps=100_000, n_envs=1, verbose=1, seed=None):
        assert env._signal_role == "oof"
        assert env.observation_space.shape == (38,)
        calls["fit_role"] = env._signal_role
        calls["fit_timesteps"] = timesteps
        observation, _ = env.reset()
        done = False
        while not done:
            observation, _, done, _, _ = env.step(0)
        self.model_path.write_bytes(b"deterministic-test-candidate-artifact")

    def fake_evaluate(self, env):
        assert env._signal_role == "final_oos"
        assert env.observation_space.shape == (38,)
        calls["evaluation_role"] = env._signal_role
        return {"sharpe": 0.1, "total_return": 0.02, "max_drawdown": -0.03, "win_rate": 0.55, "trades": 10.0}

    monkeypatch.setattr(rl.RLAgent, "train", fake_train)
    monkeypatch.setattr(rl.RLAgent, "evaluate", fake_evaluate)


def test_candidate_trains_from_durable_oof_and_evaluates_final_oos_once(monkeypatch, tmp_path: Path):
    rl = _environment(monkeypatch)
    candles = _candles()
    engine, store, bundle = _bundle_and_store(tmp_path, candles)
    calls: dict[str, Any] = {}
    _fake_training(monkeypatch, rl, calls)
    try:
        trainer = rl.RLAgentTrainer()
        result = trainer.train_shared_candidate(
            candles=candles,
            bundle=bundle,
            experience_store=store,
            timesteps=25,
            candidate_root=tmp_path / "candidates",
        )

        assert calls == {"fit_role": "oof", "fit_timesteps": 25, "evaluation_role": "final_oos"}
        assert result.promotion_state == "candidate_requires_review"
        assert result.oof_signal_count > 10
        assert result.oos_signal_count > 10
        assert result.training_transitions_persisted > 0
        assert Path(result.artifact_path).is_relative_to(tmp_path / "candidates")
        assert Path(result.artifact_path).is_file()
        assert Path(result.artifact_path).parent.joinpath("candidate_manifest.json").is_file()
        normal_agent = rl.RLAgent(
            model_name=Path(result.artifact_path).stem,
            artifact_dir=Path(result.artifact_path).parent,
        )
        assert normal_agent.load() is False

        candidate_record = store.get_manifest(result.candidate_manifest_id)
        assert candidate_record["manifest_type"] == "shared_rl_candidate"
        assert candidate_record["source_manifest_id"] == bundle.manifest_id
        assert candidate_record["manifest"]["promotion_state"] == "candidate_requires_review"
        assert candidate_record["manifest"]["serving_state"] == "not_serving"
        assert candidate_record["manifest"]["symbol"] == bundle.symbol
        assert candidate_record["manifest"]["timeframe"] == bundle.timeframe
        assert candidate_record["manifest"]["training"]["timesteps"] == 25
        assert candidate_record["manifest"]["evaluation"]["evaluation_passes"] == 1

        transitions = store.list_events(dataset_id=bundle.manifest_id, event_type="rl_transition")
        assert len(transitions) == result.training_transitions_persisted
        assert all(item.parent_event_id for item in transitions)
        assert all(item.sample_id and item.model_sha256 for item in transitions)
        assert all(item.symbol == "XAU_USD" and item.timeframe == "H1" for item in transitions)
        assert all(
            pd.Timestamp(item.available_at).tz_localize("UTC") < bundle.plan.final_oos_start
            if pd.Timestamp(item.available_at).tzinfo is None
            else pd.Timestamp(item.available_at).tz_convert("UTC") < bundle.plan.final_oos_start
            for item in transitions
        )
        assert all(item.payload["role"] == "oof" for item in transitions)
        assert all(item.payload["state"][-1] == 1.0 for item in transitions)
    finally:
        engine.dispose()


def test_candidate_refuses_changed_candles_even_when_timestamps_match(monkeypatch, tmp_path: Path):
    rl = _environment(monkeypatch)
    candles = _candles()
    engine, store, bundle = _bundle_and_store(tmp_path, candles)
    calls: dict[str, Any] = {}
    _fake_training(monkeypatch, rl, calls)
    altered = [dict(row) for row in candles]
    altered[100]["close"] += 0.01
    try:
        trainer = rl.RLAgentTrainer()
        with pytest.raises(ValueError, match="source OHLCV snapshot"):
            trainer.train_shared_candidate(
                candles=altered,
                bundle=bundle,
                experience_store=store,
                candidate_root=tmp_path / "candidates",
            )
        assert calls == {}
    finally:
        engine.dispose()


def test_shared_rlagent_cannot_fit_on_final_oos_role(monkeypatch):
    rl = _environment(monkeypatch)
    agent = rl.RLAgent(artifact_dir="/tmp/hopefx-candidate-test", candidate_only=True)
    final_oos_env = SimpleNamespace(_learning_enabled=True, _signal_role="final_oos")
    with pytest.raises(ValueError, match="OOF environment role"):
        agent.train(final_oos_env, timesteps=1)


def test_candidate_only_policy_cannot_use_production_predict_interface(monkeypatch):
    rl = _environment(monkeypatch)
    agent = rl.RLAgent(artifact_dir="/tmp/hopefx-candidate-predict-test", candidate_only=True)
    agent._model = object()
    with pytest.raises(RuntimeError, match="candidate-only"):
        agent.predict([])
