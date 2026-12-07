# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Pairwise logistic learning-to-rank over a few features, trained offline."""

from __future__ import annotations

import numpy as np

_MATRIX_NDIM = 2
FEATURES = ("cooccurrence", "popularity", "group_affinity", "latest_seed")


class PairwiseRanker:
    """score(x) = w . x, trained so that score(positive) > score(negative).

    Loss is logistic on the score difference with L2 regularisation, fitted by
    full-batch gradient descent. ``fit`` is deterministic; pair sampling is done
    by the caller with a seeded generator.
    """

    def __init__(self, n_features: int = len(FEATURES)) -> None:
        self.w = np.ones(n_features, dtype=float)  # untrained: equal-weight blend
        self.trained = False

    def fit(
        self,
        pos: np.ndarray,
        neg: np.ndarray,
        *,
        lr: float = 0.5,
        epochs: int = 300,
        l2: float = 1e-3,
    ) -> PairwiseRanker:
        pos = np.asarray(pos, dtype=float)
        neg = np.asarray(neg, dtype=float)
        if pos.shape != neg.shape or pos.ndim != _MATRIX_NDIM or len(pos) == 0:
            raise ValueError("pos and neg must be equal-shape non-empty 2-D arrays")
        diff = pos - neg
        w = np.zeros(diff.shape[1])
        for _ in range(epochs):
            z = np.clip(diff @ w, -30, 30)
            # z clipped to [-30, 30]; diff non-empty (checked above)
            g = -(diff * (1.0 / (1.0 + np.exp(z)))[:, None]).mean(axis=0) + l2 * w  # healer: ignore
            w -= lr * g
        self.w = w
        self.trained = True
        return self

    def score(self, x: np.ndarray) -> np.ndarray:
        return np.asarray(x, dtype=float) @ self.w

    def pairwise_accuracy(self, pos: np.ndarray, neg: np.ndarray) -> float:
        return float(np.mean(self.score(pos) > self.score(neg)))
