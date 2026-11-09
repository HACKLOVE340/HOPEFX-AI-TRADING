# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Transfer learning (3.2.09) for a numpy logistic model.

Pretrain on a data-rich source task, then fine-tune on a small target set
with an L2 pull toward the source weights. ``fit_logistic`` with
``prior=None`` is the from-scratch baseline it is compared against.
"""

from __future__ import annotations

import numpy as np


def _sig(z: np.ndarray) -> np.ndarray:
    # clipped to [-30, 30]
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))  # healer: ignore


def fit_logistic(
    X: np.ndarray,
    y: np.ndarray,
    *,
    prior: np.ndarray | None = None,
    pull: float = 0.0,
    l2: float = 1e-3,
    lr: float = 0.5,
    epochs: int = 500,
) -> np.ndarray:
    """Weights include a trailing bias. With ``prior``, starts from it and penalises distance to it."""
    Xa = np.hstack([X, np.ones((len(X), 1))])
    w = np.zeros(Xa.shape[1]) if prior is None else np.asarray(prior, float).copy()
    anchor = np.zeros_like(w) if prior is None else np.asarray(prior, float)
    for _ in range(epochs):
        g = Xa.T @ (_sig(Xa @ w) - y) / len(y) + l2 * w + pull * (w - anchor)
        w -= lr * g
    return w


def accuracy(w: np.ndarray, X: np.ndarray, y: np.ndarray) -> float:
    Xa = np.hstack([X, np.ones((len(X), 1))])
    return float(np.mean((_sig(Xa @ w) > 0.5) == y))


def transfer(source: tuple[np.ndarray, np.ndarray], target: tuple[np.ndarray, np.ndarray], *, pull: float = 0.05):
    w_src = fit_logistic(*source)
    return fit_logistic(*target, prior=w_src, pull=pull, epochs=100)
