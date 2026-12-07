# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Contrastive self-supervised learning (3.2.04): a linear encoder trained with InfoNCE.

Two augmented views of each unlabelled sample are pulled together and pushed
away from the other samples in the batch. Labels are never seen during
pretraining; ``linear_probe_accuracy`` measures the learned features afterwards.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from ml.research import SYNTHETIC

Augment = Callable[[np.ndarray, np.random.Generator], np.ndarray]


@dataclass
class LinearEncoder:
    W: np.ndarray  # (k, d)
    data: str = SYNTHETIC

    def encode(self, X: np.ndarray) -> np.ndarray:
        return np.asarray(X, float) @ self.W.T


def _softmax_rows(S: np.ndarray) -> np.ndarray:
    S = S - S.max(axis=1, keepdims=True)
    # max-subtracted, S <= 0
    E = np.exp(S)  # healer: ignore
    return E / E.sum(axis=1, keepdims=True)


def info_nce(Za: np.ndarray, Zb: np.ndarray, tau: float) -> float:
    if not np.isfinite(tau) or tau <= 0:
        raise ValueError("tau must be finite and > 0")
    P = _softmax_rows(Za @ Zb.T / tau)
    # probabilities >= 0, offset 1e-12
    return float(-np.mean(np.log(np.diag(P) + 1e-12)))  # healer: ignore


def fit_contrastive(
    X: np.ndarray,
    augment: Augment,
    *,
    dim: int = 2,
    tau: float = 5.0,
    lr: float = 0.05,
    epochs: int = 300,
    batch: int = 64,
    seed: int = 0,
) -> tuple[LinearEncoder, list[float]]:
    rng = np.random.default_rng(seed)
    X = np.asarray(X, float)
    n, d = X.shape
    W = rng.normal(scale=0.1, size=(dim, d))
    losses: list[float] = []
    for _ in range(epochs):
        idx = rng.choice(n, size=min(batch, n), replace=False)
        Xa, Xb = augment(X[idx], rng), augment(X[idx], rng)
        Za, Zb = Xa @ W.T, Xb @ W.T
        P = _softmax_rows(Za @ Zb.T / tau)
        m = len(idx)
        dS = (P - np.eye(m)) / (m * tau)
        dZa, dZb = dS @ Zb, dS.T @ Za
        W -= lr * (dZa.T @ Xa + dZb.T @ Xb)
        # Keep each row unit-norm: InfoNCE on unnormalised features can grow without bound.
        W /= np.linalg.norm(W, axis=1, keepdims=True) + 1e-12
        losses.append(info_nce(Za, Zb, tau))
    return LinearEncoder(W), losses


def linear_probe_accuracy(Z_train, y_train, Z_test, y_test) -> float:
    """Nearest-class-centroid probe on standardised features."""
    mu, sd = Z_train.mean(0), Z_train.std(0) + 1e-9
    zt, zs = (Z_train - mu) / sd, (Z_test - mu) / sd
    classes = np.unique(y_train)
    C = np.stack([zt[y_train == c].mean(0) for c in classes])
    pred = classes[np.argmin(((zs[:, None, :] - C[None]) ** 2).sum(-1), axis=1)]
    return float(np.mean(pred == y_test))
