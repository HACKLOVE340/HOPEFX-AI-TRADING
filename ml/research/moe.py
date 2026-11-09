# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Mixture of Experts (3.1.10): softmax gate over linear experts, trained by gradient descent.

Dense training (all experts weighted by the gate); inference may route top-k.
``expert_load`` reports how traffic is spread so a collapsed router is visible.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ml.research import SYNTHETIC


def _softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(axis=1, keepdims=True)
    # max-subtracted, z <= 0
    e = np.exp(z)  # healer: ignore
    return e / e.sum(axis=1, keepdims=True)


def _aug(X: np.ndarray) -> np.ndarray:
    return np.hstack([X, np.ones((X.shape[0], 1))])


@dataclass
class MixtureOfExperts:
    gate_w: np.ndarray  # (d+1, E)
    expert_w: np.ndarray  # (E, d+1)
    data: str = SYNTHETIC

    @property
    def n_experts(self) -> int:
        return self.expert_w.shape[0]

    def gate(self, X: np.ndarray) -> np.ndarray:
        return _softmax(_aug(X) @ self.gate_w)

    def predict(self, X: np.ndarray, *, top_k: int | None = None) -> np.ndarray:
        G = self.gate(X)
        if top_k is not None:
            if not 1 <= top_k <= self.n_experts:
                raise ValueError("top_k must be in [1, n_experts]")
            keep = np.argsort(-G, axis=1)[:, :top_k]
            mask = np.zeros_like(G)
            np.put_along_axis(mask, keep, 1.0, axis=1)
            G = G * mask
            G = G / G.sum(axis=1, keepdims=True)
        outs = _aug(X) @ self.expert_w.T  # (n, E)
        return (G * outs).sum(axis=1)

    def expert_load(self, X: np.ndarray) -> np.ndarray:
        """Fraction of samples whose top-1 expert is each expert."""
        top = self.gate(X).argmax(axis=1)
        return np.bincount(top, minlength=self.n_experts) / len(top)


def fit_moe(
    X: np.ndarray,
    y: np.ndarray,
    *,
    n_experts: int = 2,
    lr: float = 0.1,
    epochs: int = 2000,
    seed: int = 0,
) -> MixtureOfExperts:
    if n_experts < 1:
        raise ValueError("n_experts must be >= 1")
    rng = np.random.default_rng(seed)
    Xa = _aug(np.asarray(X, float))
    y = np.asarray(y, float)
    n, d = Xa.shape
    gw = rng.normal(scale=0.5, size=(d, n_experts))
    ew = rng.normal(scale=0.5, size=(n_experts, d))
    for _ in range(epochs):
        G = _softmax(Xa @ gw)
        outs = Xa @ ew.T
        pred = (G * outs).sum(axis=1)
        err = (pred - y) / n  # dL/dpred for 0.5*mean squared error
        d_ew = (G * err[:, None]).T @ Xa
        d_logits = G * (outs - pred[:, None]) * err[:, None]
        d_gw = Xa.T @ d_logits
        ew -= lr * d_ew
        gw -= lr * d_gw
    return MixtureOfExperts(gw, ew)


def mse(pred: np.ndarray, y: np.ndarray) -> float:
    return float(np.mean((np.asarray(pred) - np.asarray(y)) ** 2))
