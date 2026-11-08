# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""World model (3.1.11): learn a toy environment's dynamics, then plan inside the model.

``PointMassEnv`` is a synthetic 2-D point mass with unknown linear dynamics.
``fit_world_model`` learns (s, a) -> s' by least squares from random rollouts;
``plan_random_shooting`` does model-predictive control using ONLY the learned
model. Imagined rollouts are predictions, never observations.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ml.research import SYNTHETIC


@dataclass
class PointMassEnv:
    """s = (position, velocity); a in [-1, 1]. Dynamics hidden from the learner."""

    dt: float = 0.1
    damping: float = 0.9
    noise: float = 0.0
    seed: int = 0

    def __post_init__(self) -> None:
        self._rng = np.random.default_rng(self.seed)
        self.state = np.zeros(2)

    def reset(self, state: np.ndarray | None = None) -> np.ndarray:
        self.state = np.zeros(2) if state is None else np.asarray(state, float).copy()
        return self.state.copy()

    def step(self, action: float) -> np.ndarray:
        a = float(np.clip(action, -1, 1))
        p, v = self.state
        v = self.damping * v + self.dt * a
        p = p + self.dt * v
        self.state = np.array([p, v]) + self.noise * self._rng.normal(size=2)
        return self.state.copy()


@dataclass
class LinearWorldModel:
    W: np.ndarray  # (3+1, 2): [s, a, 1] -> s'
    data: str = SYNTHETIC

    def predict(self, s: np.ndarray, a: float) -> np.ndarray:
        return np.concatenate([np.asarray(s, float), [a, 1.0]]) @ self.W

    def imagine(self, s: np.ndarray, actions: np.ndarray) -> np.ndarray:
        out = []
        for a in actions:
            s = self.predict(s, float(a))
            out.append(s)
        return np.asarray(out)


def collect(env: PointMassEnv, n: int, *, seed: int = 0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    S, A, S2 = [], [], []
    s = env.reset(rng.normal(size=2))
    for i in range(n):
        if i % 20 == 0:
            s = env.reset(rng.normal(size=2))
        a = rng.uniform(-1, 1)
        s2 = env.step(a)
        S.append(s)
        A.append(a)
        S2.append(s2)
        s = s2
    return np.asarray(S), np.asarray(A), np.asarray(S2)


def fit_world_model(S: np.ndarray, A: np.ndarray, S2: np.ndarray) -> LinearWorldModel:
    X = np.hstack([S, np.asarray(A).reshape(-1, 1), np.ones((len(S), 1))])
    W, *_ = np.linalg.lstsq(X, S2, rcond=None)
    return LinearWorldModel(W)


def plan_random_shooting(
    model: LinearWorldModel,
    s: np.ndarray,
    goal: float,
    *,
    horizon: int = 15,
    candidates: int = 200,
    rng: np.random.Generator,
) -> float:
    """First action of the candidate sequence whose imagined trajectory ends nearest ``goal``."""
    seqs = rng.uniform(-1, 1, size=(candidates, horizon))
    costs = [float(np.sum((model.imagine(s, seq)[:, 0] - goal) ** 2)) for seq in seqs]
    return float(seqs[int(np.argmin(costs)), 0])


def run_episode(env: PointMassEnv, policy, goal: float, steps: int = 60) -> float:
    """Final distance to goal."""
    s = env.reset()
    for _ in range(steps):
        s = env.step(policy(s))
    return abs(float(s[0]) - goal)
