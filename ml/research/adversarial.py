# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""FGSM adversarial training (3.7.14) of numpy logistic regression.

``fgsm`` perturbs each input by eps * sign(dLoss/dx). ``fit_adversarial``
trains on a mix of clean and FGSM examples regenerated each epoch against
the current weights. ``robust_accuracy`` measures accuracy under that attack.
"""

from __future__ import annotations

import numpy as np


def _sig(z: np.ndarray) -> np.ndarray:
    # clipped to [-30, 30]
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))  # healer: ignore


def predict(w: np.ndarray, b: float, X: np.ndarray) -> np.ndarray:
    return (_sig(X @ w + b) > 0.5).astype(int)


def fgsm(w: np.ndarray, b: float, X: np.ndarray, y: np.ndarray, eps: float) -> np.ndarray:
    if eps < 0:
        raise ValueError("eps must be >= 0")
    grad_x = (_sig(X @ w + b) - y)[:, None] * w[None, :]
    return X + eps * np.sign(grad_x)


def fit_adversarial(
    X: np.ndarray,
    y: np.ndarray,
    *,
    eps: float = 0.0,
    adv_fraction: float = 0.5,
    lr: float = 0.5,
    epochs: int = 400,
    l2: float = 1e-3,
) -> tuple[np.ndarray, float]:
    """eps=0 is plain training (the baseline)."""
    w = np.zeros(X.shape[1])
    b = 0.0
    for _ in range(epochs):
        if eps > 0:
            Xb = np.vstack([X, fgsm(w, b, X, y, eps)])
            yb = np.concatenate([y, y])
            weights = np.concatenate([np.full(len(y), 1 - adv_fraction), np.full(len(y), adv_fraction)])
        else:
            Xb, yb, weights = X, y, np.ones(len(y))
        r = (_sig(Xb @ w + b) - yb) * weights / weights.sum()
        w -= lr * (Xb.T @ r + l2 * w)
        b -= lr * r.sum()
    return w, b


def robust_accuracy(w: np.ndarray, b: float, X: np.ndarray, y: np.ndarray, eps: float) -> float:
    return float(np.mean(predict(w, b, fgsm(w, b, X, y, eps)) == y))
