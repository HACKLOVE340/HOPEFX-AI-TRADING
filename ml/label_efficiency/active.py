# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Active-learning query selection (crosswalk 3.2.12).

Given class probabilities for an unlabelled pool, pick the ``k`` rows a human
should label next. Ties break by index so the choice is reproducible.
"""

from __future__ import annotations

import numpy as np

STRATEGIES = ("least_confidence", "margin", "entropy")


def uncertainty(proba: np.ndarray, strategy: str = "entropy") -> np.ndarray:
    p = np.asarray(proba, dtype=float)
    if p.ndim != 2 or p.shape[1] < 2:
        raise ValueError("proba must be (n_samples, n_classes>=2)")
    if not np.all(np.isfinite(p)) or (p < 0).any() or not np.allclose(p.sum(axis=1), 1.0, atol=1e-6):
        raise ValueError("each row of proba must be a finite probability distribution")
    if strategy == "least_confidence":
        return 1.0 - p.max(axis=1)
    if strategy == "margin":
        s = np.sort(p, axis=1)
        return 1.0 - (s[:, -1] - s[:, -2])
    if strategy == "entropy":
        with np.errstate(divide="ignore", invalid="ignore"):
            # p == 0 terms are masked by where and nansum
            return -np.nansum(np.where(p > 0, p * np.log(p), 0.0), axis=1)  # healer: ignore
    raise ValueError(f"unknown strategy {strategy!r}; choose one of {STRATEGIES}")


def select_queries(
    proba: np.ndarray, k: int, *, strategy: str = "entropy", exclude: set[int] | None = None
) -> list[int]:
    """Indices of the ``k`` most uncertain pool rows, most uncertain first."""
    if k < 1:
        raise ValueError("k must be >= 1")
    u = uncertainty(proba, strategy)
    order = sorted(range(len(u)), key=lambda i: (-u[i], i))
    skip = exclude or set()
    return [i for i in order if i not in skip][:k]
