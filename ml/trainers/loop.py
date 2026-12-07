"""Trainers conforming to ``ml.loop.interfaces.Trainer``.

They fit on ``dataset.train`` only (never ``holdout``), write one artifact under
``workdir`` with a sha256 sidecar, and return a ``Candidate``. Nothing is
registered, promoted or activated here.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from ml.trainers.hardware import detect


def _matrix(rows: Sequence[Any], names: Sequence[str]) -> np.ndarray:
    return np.array([[float(r.features.get(n, 0.0)) for n in names] for r in rows], dtype=float)


def _feature_set_id(names: Sequence[str]) -> str:
    return hashlib.sha256(json.dumps(list(names)).encode()).hexdigest()[:16]


def _write(workdir: Path, name: str, obj: Any, meta: Mapping[str, Any]) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    path = workdir / f"{name}.joblib"
    joblib.dump(obj, path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (workdir / f"{name}.manifest.json").write_text(json.dumps({**meta, "sha256": digest}, indent=2, sort_keys=True))
    return path


class SklearnDirectionTrainer:
    """``ml_direction``: gradient boosting (or logistic) P(up) over the row features."""

    consumer = "ml_direction"

    def __init__(self, kind: str = "hgb"):
        self.kind = kind
        self.name = f"cpu_direction_{kind}"

    def fit(self, dataset: Any, *, workdir: Path, seed: int):
        from ml.loop.interfaces import Candidate
        from ml.trainers.direction import _make_model

        names = tuple(dataset.feature_names)
        X = _matrix(dataset.train, names)
        y = np.array([1 if r.target >= 0.5 else 0 for r in dataset.train])
        if len(set(y.tolist())) < 2:
            raise ValueError("training rows hold one class only; nothing to learn")
        model = _make_model(self.kind, seed).fit(X, y)
        meta = {"trainer": self.name, "dataset_id": dataset.dataset_id, "seed": seed, "hardware": detect().as_dict()}
        path = _write(Path(workdir), self.name, model, meta)

        def predict(rows: Sequence[Mapping[str, float]]) -> list[float]:
            M = np.array([[float(r.get(n, 0.0)) for n in names] for r in rows], dtype=float)
            return model.predict_proba(M)[:, 1].tolist()

        return Candidate(self.name, self.consumer, path, predict, _feature_set_id(names), {"kind": self.kind}, seed)


class NumpyRewardCriticTrainer:
    """``rl_policy``: the actor-critic's critic — ridge regression of verified reward.

    The loop's RL rows carry the realised reward of the action taken, so the
    trainable quantity is the expected reward per row (the Predictor contract for
    ``rl_policy``). The full PPO actor over the market env is ``rl_policy.PPOTrainer``.
    """

    consumer = "rl_policy"
    name = "cpu_rl_reward_critic"

    def __init__(self, ridge: float = 1.0):
        self.ridge = ridge

    def fit(self, dataset: Any, *, workdir: Path, seed: int):
        from ml.loop.interfaces import Candidate

        names = tuple(dataset.feature_names)
        X = _matrix(dataset.train, names)
        y = np.array([float(r.target) for r in dataset.train])
        mu, sd = X.mean(axis=0), X.std(axis=0) + 1e-8
        Z = np.hstack([(X - mu) / sd, np.ones((len(X), 1))])
        w = np.linalg.solve(Z.T @ Z + self.ridge * np.eye(Z.shape[1]), Z.T @ y)
        params = {"w": w, "mu": mu, "sd": sd, "names": names}
        meta = {"trainer": self.name, "dataset_id": dataset.dataset_id, "seed": seed, "hardware": detect().as_dict()}
        path = _write(Path(workdir), self.name, params, meta)

        def predict(rows: Sequence[Mapping[str, float]]) -> list[float]:
            M = np.array([[float(r.get(n, 0.0)) for n in names] for r in rows], dtype=float)
            return (np.hstack([(M - mu) / sd, np.ones((len(M), 1))]) @ w).tolist()

        return Candidate(self.name, self.consumer, path, predict, _feature_set_id(names), {"ridge": self.ridge}, seed)
