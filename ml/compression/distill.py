# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Knowledge distillation into a softmax-regression student (crosswalk 3.7.08).

The student minimises cross-entropy to the teacher's probabilities softened by
``temperature`` (Hinton et al. 2015), optionally mixed with hard labels by
``alpha``. ``fidelity`` (student/teacher agreement) is reported on whatever
rows the caller passes -- use held-out rows; agreement on training rows says
little.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def _softmax(z: np.ndarray, t: float = 1.0) -> np.ndarray:
    if not np.isfinite(t) or t <= 0:
        raise ValueError("temperature must be finite and > 0")
    z = z / t
    z = z - z.max(axis=1, keepdims=True)
    # max-subtracted, so z <= 0 and exp cannot overflow
    e = np.exp(z)  # healer: ignore
    return e / e.sum(axis=1, keepdims=True)


@dataclass(frozen=True)
class Student:
    W: np.ndarray
    b: np.ndarray

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        return _softmax(np.asarray(X, dtype=float) @ self.W + self.b)

    def predict(self, X: np.ndarray) -> np.ndarray:
        return self.predict_proba(X).argmax(axis=1)


def soften(teacher_proba: np.ndarray, temperature: float) -> np.ndarray:
    p = np.clip(np.asarray(teacher_proba, dtype=float), 1e-12, 1.0)
    # p clipped to >= 1e-12 above
    return _softmax(np.log(p), temperature)  # healer: ignore


def distill(
    X: np.ndarray,
    teacher_proba: np.ndarray,
    *,
    temperature: float = 2.0,
    y_hard: np.ndarray | None = None,
    alpha: float = 1.0,
    lr: float = 0.5,
    epochs: int = 800,
    l2: float = 1e-4,
) -> Student:
    X = np.asarray(X, dtype=float)
    P = np.asarray(teacher_proba, dtype=float)
    if X.ndim != 2 or P.ndim != 2 or len(X) != len(P):
        raise ValueError("X must be (n, d) and teacher_proba (n, k) with matching n")
    if temperature <= 0 or not 0.0 <= alpha <= 1.0:
        raise ValueError("temperature > 0 and alpha in [0, 1] required")
    k = P.shape[1]
    target = soften(P, temperature)
    if y_hard is not None and alpha < 1.0:
        target = alpha * target + (1 - alpha) * np.eye(k)[np.asarray(y_hard, dtype=int)]
    W = np.zeros((X.shape[1], k))
    b = np.zeros(k)
    for _ in range(epochs):
        q = _softmax(X @ W + b, temperature)
        g = (q - target) / len(X)
        W -= lr * (X.T @ g + l2 * W)
        b -= lr * g.sum(axis=0)
    # Fold temperature into the weights so predict_proba is at T=1.
    return Student(W / temperature, b / temperature)


def fidelity(student: Student, teacher_proba: np.ndarray, X: np.ndarray) -> float:
    return float(np.mean(student.predict(X) == np.asarray(teacher_proba).argmax(axis=1)))
