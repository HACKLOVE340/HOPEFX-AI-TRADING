# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Semi-supervised self-training (crosswalk 3.2.03).

Fit on labelled rows, pseudo-label only unlabelled rows predicted above
``threshold``, refit, repeat. Pseudo labels are returned separately with the
round they were added in, so they are never mistaken for ground truth; an
evaluation must use held-out TRUE labels only.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class SelfTrainingResult:
    model: Any
    pseudo_index: np.ndarray
    pseudo_label: np.ndarray
    pseudo_round: np.ndarray
    rounds: int


def self_train(
    make_model: Callable[[], Any],
    X_labelled: np.ndarray,
    y_labelled: np.ndarray,
    X_unlabelled: np.ndarray,
    *,
    threshold: float = 0.9,
    max_rounds: int = 5,
) -> SelfTrainingResult:
    """``make_model()`` returns an unfitted estimator with fit / predict_proba / classes_."""
    if not 0.5 <= threshold < 1.0:
        raise ValueError("threshold must be in [0.5, 1)")
    if len(X_labelled) == 0:
        raise ValueError("self-training needs at least some true labels")
    Xl, yl = np.asarray(X_labelled), np.asarray(y_labelled)
    Xu = np.asarray(X_unlabelled)
    remaining = np.arange(len(Xu))
    idx: list[int] = []
    lab: list[Any] = []
    rnd: list[int] = []
    model = make_model().fit(Xl, yl)
    rounds = 0
    for r in range(1, max_rounds + 1):
        if remaining.size == 0:
            break
        proba = model.predict_proba(Xu[remaining])
        conf = proba.max(axis=1)
        take = conf >= threshold
        if not take.any():
            break
        chosen = remaining[take]
        labels = np.asarray(model.classes_)[proba[take].argmax(axis=1)]
        idx.extend(chosen.tolist())
        lab.extend(labels.tolist())
        rnd.extend([r] * len(chosen))
        remaining = remaining[~take]
        X_all = np.concatenate([Xl, Xu[np.asarray(idx)]])
        y_all = np.concatenate([yl, np.asarray(lab)])
        model = make_model().fit(X_all, y_all)
        rounds = r
    return SelfTrainingResult(model, np.asarray(idx, dtype=int), np.asarray(lab), np.asarray(rnd, dtype=int), rounds)
