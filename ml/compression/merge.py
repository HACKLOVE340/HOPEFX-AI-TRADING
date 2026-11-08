# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Model merging by weighted parameter averaging (crosswalk 3.7.19).

Only models with identical parameter names and shapes can be merged; anything
else is refused, never broadcast. Averaging is meaningful only for models that
share an initialisation (e.g. fine-tunes of one base); the merged model must
be evaluated on held-out data before it is trusted.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def merge_weights(
    models: Sequence[dict[str, np.ndarray]], coefficients: Sequence[float] | None = None
) -> dict[str, np.ndarray]:
    if len(models) < 2:
        raise ValueError("merging needs at least two models")
    keys = set(models[0])
    for i, m in enumerate(models[1:], 1):
        if set(m) != keys:
            raise ValueError(f"model {i} has different parameter names")
        for k in keys:
            if np.shape(m[k]) != np.shape(models[0][k]):
                raise ValueError(f"model {i} parameter {k!r} shape {np.shape(m[k])} != {np.shape(models[0][k])}")
    c = np.full(len(models), 1.0 / len(models)) if coefficients is None else np.asarray(coefficients, dtype=float)
    if len(c) != len(models) or (c < 0).any() or not np.isclose(c.sum(), 1.0):
        raise ValueError("coefficients must be non-negative, one per model, and sum to 1")
    return {k: sum(ci * np.asarray(m[k], dtype=float) for ci, m in zip(c, models, strict=True)) for k in sorted(keys)}
