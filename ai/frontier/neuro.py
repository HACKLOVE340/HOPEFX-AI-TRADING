# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# ruff: noqa: PLR2004  (array-rank checks)
"""Neuroscience-inspired learners: Oja's Hebbian rule and a linear predictive-coding network.

Research models on synthetic data. They are textbook computational-neuroscience
rules, not claims about the brain and not used by any trading component.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

# A label that states these models run on synthetic data (so nothing mistakes them for market models), not a use of it.
LABEL = "research: neuroscience-inspired learning rules on synthetic data"  # healer: ignore


def oja_component(data: np.ndarray, *, lr: float = 0.01, epochs: int = 20, seed: int = 0) -> np.ndarray:
    """Learn the first principal direction with Oja's Hebbian rule: dw = lr * y * (x - y * w).

    ``data`` is (n_samples, n_features) and is centred here. Returns a unit vector.
    """
    x = np.asarray(data, dtype=float)
    if x.ndim != 2 or x.shape[0] < 2 or not np.all(np.isfinite(x)):
        raise ValueError("data must be a finite 2-D array with at least two rows")
    x = x - x.mean(axis=0)
    rng = np.random.default_rng(seed)
    w = rng.normal(size=x.shape[1])
    w /= np.linalg.norm(w)
    for _ in range(epochs):
        for i in rng.permutation(x.shape[0]):
            y = float(w @ x[i])
            w += lr * y * (x[i] - y * w)
    return w / np.linalg.norm(w)


@dataclass
class PredictiveCoder:
    """Linear generative model ``x ~ W r``. Inference relaxes ``r`` to reduce the
    prediction error ``e = x - W r`` (with an L2 prior); learning is the local
    Hebbian-like update ``dW = lr * e r^T``."""

    n_obs: int
    n_latent: int
    seed: int = 0
    infer_steps: int = 50
    infer_rate: float = 0.1
    prior: float = 0.1
    weights: np.ndarray = field(init=False)

    def __post_init__(self) -> None:
        rng = np.random.default_rng(self.seed)
        self.weights = rng.normal(scale=0.1, size=(self.n_obs, self.n_latent))

    def infer(self, x: np.ndarray) -> np.ndarray:
        r = np.zeros(self.n_latent)
        # step bounded by the curvature so relaxation cannot diverge as W grows
        curv = float(np.linalg.norm(self.weights, 2) ** 2) + self.prior
        rate = min(self.infer_rate, 1.0 / curv)
        for _ in range(self.infer_steps):
            e = x - self.weights @ r
            r += rate * (self.weights.T @ e - self.prior * r)
        return r

    def prediction_error(self, data: np.ndarray) -> float:
        errs = [float(np.mean((x - self.weights @ self.infer(x)) ** 2)) for x in np.asarray(data, dtype=float)]
        return float(np.mean(errs))

    def fit(self, data: np.ndarray, *, epochs: int = 30, lr: float = 0.05) -> list[float]:
        """Train; returns the mean squared prediction error after each epoch."""
        x = np.asarray(data, dtype=float)
        if x.ndim != 2 or x.shape[1] != self.n_obs or not np.all(np.isfinite(x)):
            raise ValueError("data must be finite with n_obs columns")
        rng = np.random.default_rng(self.seed)
        history: list[float] = []
        for _ in range(epochs):
            for i in rng.permutation(x.shape[0]):
                r = self.infer(x[i])
                e = x[i] - self.weights @ r
                self.weights += lr * np.outer(e, r)
            history.append(self.prediction_error(x))
        return history
