# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Reptile meta-learning (3.2.14) over a family of synthetic linear-regression tasks.

Learns an initialisation from which a few gradient steps fit a NEW task
from the same family well. Compared in tests against a zero initialisation.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

Task = tuple[np.ndarray, np.ndarray]
TaskSampler = Callable[[np.random.Generator], Task]


def _aug(X: np.ndarray) -> np.ndarray:
    return np.hstack([X, np.ones((len(X), 1))])


def adapt(w: np.ndarray, task: Task, *, steps: int = 3, lr: float = 0.1) -> np.ndarray:
    X, y = task
    Xa = _aug(X)
    w = w.copy()
    for _ in range(steps):
        w -= lr * Xa.T @ (Xa @ w - y) / len(y)
    return w


def task_loss(w: np.ndarray, task: Task) -> float:
    X, y = task
    return float(np.mean((_aug(X) @ w - y) ** 2))


def reptile(
    sampler: TaskSampler,
    dim: int,
    *,
    meta_iters: int = 500,
    inner_steps: int = 5,
    inner_lr: float = 0.1,
    meta_lr: float = 0.1,
    seed: int = 0,
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    w = np.zeros(dim + 1)
    for _ in range(meta_iters):
        w_task = adapt(w, sampler(rng), steps=inner_steps, lr=inner_lr)
        w += meta_lr * (w_task - w)
    return w
