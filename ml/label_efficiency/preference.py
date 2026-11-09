# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Bradley-Terry reward model from pairwise preferences (crosswalk 3.2.06).

RLHF has two halves: learn a reward from human comparisons, then optimise a
policy against it. This is the FIRST half only. Each comparison says the
response with features ``x_win`` was preferred to ``x_lose``; the model learns
``w`` such that P(win) = sigmoid(w . (x_win - x_lose)) by L2-regularised
gradient descent. The fitted reward is an ESTIMATE of rater preference, not of
correctness or profitability. No policy is optimised here.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class RewardModel:
    weights: np.ndarray
    train_accuracy: float
    n_comparisons: int
    kind: str = "estimate"

    def reward(self, x: np.ndarray) -> np.ndarray:
        return np.asarray(x, dtype=float) @ self.weights

    def prob_preferred(self, x_a: np.ndarray, x_b: np.ndarray) -> np.ndarray:
        # clipped, exp cannot overflow
        return 1.0 / (1.0 + np.exp(-np.clip(self.reward(x_a) - self.reward(x_b), -30.0, 30.0)))  # healer: ignore


def fit_reward_model(
    x_win: np.ndarray, x_lose: np.ndarray, *, l2: float = 1e-3, lr: float = 0.5, epochs: int = 500
) -> RewardModel:
    W, L = np.asarray(x_win, dtype=float), np.asarray(x_lose, dtype=float)
    if W.shape != L.shape or W.ndim != 2 or len(W) == 0:
        raise ValueError("x_win and x_lose must be equal-shape (n, d) arrays with n >= 1")
    D = W - L
    w = np.zeros(D.shape[1])
    for _ in range(epochs):
        # clipped, exp cannot overflow
        p = 1.0 / (1.0 + np.exp(-np.clip(D @ w, -30.0, 30.0)))  # healer: ignore
        grad = -(D.T @ (1.0 - p)) / len(D) + l2 * w
        w -= lr * grad
    acc = float(np.mean(D @ w > 0))
    return RewardModel(weights=w, train_accuracy=acc, n_comparisons=len(D))
