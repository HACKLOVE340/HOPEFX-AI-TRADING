# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Compression measurement (crosswalk 3.7.15): size and weight-space error.

Composes ``prune`` then ``quantize`` and reports MEASURED bytes and
reconstruction error. Whether task accuracy survives is a separate,
held-out evaluation this module does not perform.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ml.compression.prune import magnitude_prune, sparsity_of
from ml.compression.quantize import dequantize_weights, quantize_weights


@dataclass(frozen=True)
class CompressionReport:
    original_bytes: int
    compressed_bytes: int
    ratio: float
    sparsity: float
    max_abs_error: float
    rel_l2_error: float


def compress(weights: dict[str, np.ndarray], *, sparsity: float = 0.0, per_channel: bool = True):
    pruned, _ = (
        magnitude_prune(weights, sparsity)
        if sparsity > 0
        else ({k: np.asarray(v, float) for k, v in weights.items()}, None)
    )
    q = quantize_weights(pruned, per_channel=per_channel)
    restored = dequantize_weights(q)
    orig = {k: np.asarray(v, dtype=np.float32) for k, v in weights.items()}
    original_bytes = sum(v.nbytes for v in orig.values())
    # Dense int8 storage; sparsity is reported but not exploited (no sparse format).
    compressed_bytes = sum(t.nbytes for t in q.values())
    diff = np.concatenate([(restored[k] - orig[k]).ravel() for k in orig])
    base = np.concatenate([orig[k].ravel() for k in orig])
    rel = float(np.linalg.norm(diff) / np.linalg.norm(base)) if np.linalg.norm(base) else 0.0
    rep = CompressionReport(
        original_bytes,
        compressed_bytes,
        original_bytes / compressed_bytes if compressed_bytes else float("inf"),
        sparsity_of(pruned),
        float(np.abs(diff).max()) if diff.size else 0.0,
        rel,
    )
    return q, rep
