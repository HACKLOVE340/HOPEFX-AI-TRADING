# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Magnitude pruning (crosswalk 3.7.09)."""

from __future__ import annotations

import numpy as np


def magnitude_prune(
    weights: dict[str, np.ndarray], sparsity: float, *, scope: str = "global"
) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    """Zero the smallest-|w| fraction ``sparsity``. Returns (pruned, masks)."""
    if not 0.0 <= sparsity < 1.0:
        raise ValueError("sparsity must be in [0, 1)")
    if scope not in ("global", "per_tensor"):
        raise ValueError("scope must be 'global' or 'per_tensor'")
    arrays = {k: np.asarray(v, dtype=float) for k, v in weights.items()}

    masks: dict[str, np.ndarray] = {}
    if scope == "global":
        flat = np.concatenate([np.abs(a).ravel() for a in arrays.values()]) if arrays else np.array([])
        n_prune = int(np.floor(sparsity * flat.size))
        if n_prune == 0:
            masks = {k: np.ones_like(a, dtype=bool) for k, a in arrays.items()}
        else:
            order = np.argsort(flat, kind="stable")
            keep = np.ones(flat.size, dtype=bool)
            keep[order[:n_prune]] = False
            pos = 0
            for k, a in arrays.items():
                masks[k] = keep[pos : pos + a.size].reshape(a.shape)
                pos += a.size
    else:
        for k, a in arrays.items():
            n_prune = int(np.floor(sparsity * a.size))
            keep = np.ones(a.size, dtype=bool)
            keep[np.argsort(np.abs(a).ravel(), kind="stable")[:n_prune]] = False
            masks[k] = keep.reshape(a.shape)
    return {k: a * masks[k] for k, a in arrays.items()}, masks


def sparsity_of(weights: dict[str, np.ndarray]) -> float:
    total = sum(np.asarray(v).size for v in weights.values())
    # boolean count
    zeros = sum(int((np.asarray(v) == 0).sum()) for v in weights.values())  # healer: ignore
    return zeros / total if total else 0.0
