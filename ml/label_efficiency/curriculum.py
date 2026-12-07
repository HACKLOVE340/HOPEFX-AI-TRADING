# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Curriculum ordering (crosswalk 3.7.13).

``difficulty`` is any per-sample score the caller defines (e.g. a teacher
model's loss, or realised volatility of the bar window). ``stages`` returns
cumulative index sets -- easiest fraction first, then more -- for a training
loop to consume. It does not train anything and makes no claim that a
curriculum helps; compare against a shuffled baseline on held-out data.
"""

from __future__ import annotations

import numpy as np


def curriculum_order(difficulty: np.ndarray) -> np.ndarray:
    d = np.asarray(difficulty, dtype=float)
    if not np.all(np.isfinite(d)):
        raise ValueError("difficulty must be finite")
    return np.lexsort((np.arange(len(d)), d))


def stages(difficulty: np.ndarray, n_stages: int = 3) -> list[np.ndarray]:
    if n_stages < 1:
        raise ValueError("n_stages must be >= 1")
    order = curriculum_order(difficulty)
    n = len(order)
    return [order[: max(1, int(round(n * (s + 1) / n_stages)))] for s in range(n_stages)]
