"""Regression tests for RL model training and integrity-manifest lifecycle."""

from __future__ import annotations

import hashlib
import json
import sys
from types import SimpleNamespace

import pytest


def test_train_records_checksum_for_new_model(monkeypatch, tmp_path):
    """A freshly trained PPO artifact is immediately covered by its manifest."""
    from ml import rl_agent

    model_bytes = b"deterministic-ppo-model"

    class FakePPO:
        def __init__(self, **kwargs):
            pass

        def learn(self, total_timesteps):
            pass

        def save(self, path):
            path.write_bytes(model_bytes)

    monkeypatch.setattr(rl_agent, "_MODEL_DIR", str(tmp_path))
    monkeypatch.setitem(sys.modules, "stable_baselines3", SimpleNamespace(PPO=FakePPO))

    agent = rl_agent.RLAgent(model_name="unit", artifact_dir=tmp_path, candidate_only=True)
    oof_env = SimpleNamespace(_learning_enabled=True, _signal_role="oof")
    agent.train(env=oof_env, timesteps=1, verbose=0)

    manifest = json.loads((tmp_path / "model_checksums.json").read_text())
    assert manifest["unit.zip"] == hashlib.sha256(model_bytes).hexdigest()


def test_train_fails_closed_when_checksum_manifest_is_not_written(monkeypatch, tmp_path):
    """A swallowed filesystem error must not make training report success."""
    import ml
    from ml import rl_agent

    class FakePPO:
        def __init__(self, **kwargs):
            pass

        def learn(self, total_timesteps):
            pass

        def save(self, path):
            path.write_bytes(b"unverified-ppo-model")

    monkeypatch.setattr(rl_agent, "_MODEL_DIR", str(tmp_path))
    monkeypatch.setattr(ml, "_record_checksums", lambda _directory: None)
    monkeypatch.setitem(sys.modules, "stable_baselines3", SimpleNamespace(PPO=FakePPO))

    agent = rl_agent.RLAgent(model_name="unit", artifact_dir=tmp_path, candidate_only=True)
    oof_env = SimpleNamespace(_learning_enabled=True, _signal_role="oof")
    with pytest.raises(RuntimeError, match="integrity"):
        agent.train(env=oof_env, timesteps=1, verbose=0)


def test_normal_rlagent_cannot_train_into_the_serving_artifact_directory(tmp_path):
    from ml.rl_agent import RLAgent

    agent = RLAgent(model_name="unit", artifact_dir=tmp_path)
    with pytest.raises(RuntimeError, match="shared OOF candidate lifecycle"):
        agent.train(env=object(), timesteps=1, verbose=0)
    assert list(tmp_path.iterdir()) == []
