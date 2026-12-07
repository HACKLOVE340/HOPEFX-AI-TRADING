# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Temperature-scaled KL distillation loss plus a hard-label term (numpy).

``L = alpha * T^2 * KL(softmax(z_t/T) || softmax(z_s/T)) + (1-alpha) * CE(z_s, y)``
averaged over rows (Hinton et al. 2015). The T^2 factor keeps the soft term's
gradient magnitude comparable across temperatures. `distillation_grad` is the
analytic gradient w.r.t. the STUDENT logits, checked against finite differences.
"""

from __future__ import annotations

import math

import numpy as np


def _logits(name: str, z: np.ndarray) -> np.ndarray:
    a = np.asarray(z, dtype=float)
    if a.ndim != 2 or a.shape[0] == 0 or not np.isfinite(a).all():
        raise ValueError(f"{name} must be a finite (n, k) array")
    return a


def _check_t(t: float) -> float:
    if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t) or t <= 0:
        raise ValueError("temperature must be finite and > 0")
    return float(t)


def softmax(z: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    z = np.asarray(z, dtype=float) / _check_t(temperature)
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)  # healer: ignore: max-subtracted logits, z <= 0, so exp(z) is in (0, 1]
    return e / e.sum(axis=1, keepdims=True)


def log_softmax(z: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    z = np.asarray(z, dtype=float) / _check_t(temperature)
    z = z - z.max(axis=1, keepdims=True)
    # z <= 0 after max-subtraction and each row has a 0, so the sum is >= 1
    return z - np.log(np.exp(z).sum(axis=1, keepdims=True))  # healer: ignore


def _pair(student: np.ndarray, teacher: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    s, t = _logits("student_logits", student), _logits("teacher_logits", teacher)
    if s.shape != t.shape:
        raise ValueError(f"shape mismatch: student {s.shape} vs teacher {t.shape}")
    return s, t


def _labels(y: np.ndarray | None, n: int, k: int) -> np.ndarray:
    if y is None:
        raise ValueError("labels are required when alpha < 1 (hard-label term)")
    arr = np.asarray(y)
    if arr.shape != (n,) or not np.issubdtype(arr.dtype, np.integer) or arr.min() < 0 or arr.max() >= k:
        raise ValueError(f"labels must be {n} ints in [0, {k})")
    return arr


def _alpha(alpha: float) -> float:
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)) or not 0.0 <= alpha <= 1.0:
        raise ValueError("alpha must be in [0, 1]")
    return float(alpha)


def kl_distillation_loss(student_logits: np.ndarray, teacher_logits: np.ndarray, temperature: float) -> float:
    """T^2 * mean_rows KL(teacher_T || student_T)."""
    s, t = _pair(student_logits, teacher_logits)
    p = softmax(t, temperature)
    kl = np.sum(p * (log_softmax(t, temperature) - log_softmax(s, temperature)), axis=1)
    return float(temperature**2 * np.mean(kl))


def hard_label_loss(student_logits: np.ndarray, labels: np.ndarray) -> float:
    s = _logits("student_logits", student_logits)
    y = _labels(labels, s.shape[0], s.shape[1])
    return float(-np.mean(log_softmax(s)[np.arange(len(y)), y]))


def distillation_loss(
    student_logits: np.ndarray,
    teacher_logits: np.ndarray,
    labels: np.ndarray | None,
    *,
    temperature: float,
    alpha: float,
) -> float:
    a = _alpha(alpha)
    s, t = _pair(student_logits, teacher_logits)
    total = a * kl_distillation_loss(s, t, temperature) if a > 0 else 0.0
    if a < 1.0:
        total += (1.0 - a) * hard_label_loss(s, _labels(labels, *s.shape))
    return float(total)


def distillation_grad(
    student_logits: np.ndarray,
    teacher_logits: np.ndarray,
    labels: np.ndarray | None,
    *,
    temperature: float,
    alpha: float,
) -> np.ndarray:
    """d loss / d student_logits: alpha*T*(q_T - p_T)/n + (1-alpha)*(q - onehot)/n."""
    a = _alpha(alpha)
    s, t = _pair(student_logits, teacher_logits)
    n, k = s.shape
    grad = np.zeros_like(s)
    if a > 0:
        grad += a * temperature * (softmax(s, temperature) - softmax(t, temperature)) / n
    if a < 1.0:
        y = _labels(labels, n, k)
        grad += (1.0 - a) * (softmax(s) - np.eye(k)[y]) / n
    return grad
