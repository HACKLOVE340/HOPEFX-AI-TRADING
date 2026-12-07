# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Inference optimisation with measured effect (3.11.11).

* ``measure_batching`` -- per-row vs batched calls of the same model; outputs
  must be identical (checked), timings are measured, not asserted.
* ``CachedPredictor`` -- LRU cache keyed by the input bytes, with hit/miss
  counts. Returns the cached object for identical inputs only.
* ``early_exit`` -- a cheap model answers when its confidence clears a
  threshold, otherwise the expensive one does; reports exit rate and
  agreement with the expensive model so the accuracy cost is visible.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

Model = Callable[[np.ndarray], np.ndarray]
_HALF = 0.5


@dataclass(frozen=True)
class BatchingReport:
    rows: int
    per_row_s: float
    batched_s: float
    speedup: float
    outputs_identical: bool


def measure_batching(model: Model, X: np.ndarray) -> BatchingReport:
    t0 = time.perf_counter()
    single = np.concatenate([np.atleast_1d(model(X[i : i + 1])) for i in range(len(X))])
    t1 = time.perf_counter()
    batched = np.atleast_1d(model(X))
    t2 = time.perf_counter()
    same = bool(np.allclose(single, batched, rtol=1e-9, atol=1e-12))
    return BatchingReport(len(X), t1 - t0, t2 - t1, (t1 - t0) / max(t2 - t1, 1e-12), same)


class CachedPredictor:
    def __init__(self, model: Model, maxsize: int = 1024) -> None:
        if maxsize < 1:
            raise ValueError("maxsize must be >= 1")
        self._model = model
        self._max = maxsize
        self._cache: OrderedDict[bytes, np.ndarray] = OrderedDict()
        self.hits = 0
        self.misses = 0

    def __call__(self, x: np.ndarray) -> np.ndarray:
        a = np.ascontiguousarray(x)
        key = str(a.dtype).encode() + str(a.shape).encode() + a.tobytes()
        if key in self._cache:
            self.hits += 1
            self._cache.move_to_end(key)
            return self._cache[key]
        self.misses += 1
        out = self._model(a)
        self._cache[key] = out
        if len(self._cache) > self._max:
            self._cache.popitem(last=False)
        return out

    @property
    def hit_rate(self) -> float:
        n = self.hits + self.misses
        return self.hits / n if n else 0.0


@dataclass(frozen=True)
class EarlyExitReport:
    predictions: np.ndarray
    exit_rate: float  # fraction answered by the cheap model
    agreement_with_expensive: float
    cheap_s: float
    cascade_s: float
    expensive_s: float


def early_exit(cheap: Model, expensive: Model, X: np.ndarray, *, threshold: float = 0.9) -> EarlyExitReport:
    """Both models return P(class=1). Confidence = max(p, 1-p)."""
    if not _HALF <= threshold <= 1.0:
        raise ValueError("threshold must be in [0.5, 1]")
    t0 = time.perf_counter()
    pc = cheap(X)
    t1 = time.perf_counter()
    conf = np.maximum(pc, 1 - pc)
    exit_mask = conf >= threshold
    out = pc.copy()
    if (~exit_mask).any():
        out[~exit_mask] = expensive(X[~exit_mask])
    t2 = time.perf_counter()
    pe = expensive(X)
    t3 = time.perf_counter()
    agree = float(np.mean((out > _HALF) == (pe > _HALF)))
    return EarlyExitReport(out, float(exit_mask.mean()), agree, t1 - t0, t2 - t0, t3 - t2)
