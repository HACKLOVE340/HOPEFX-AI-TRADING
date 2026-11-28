# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Paired statistics for comparing two runs on the same items.

* `mcnemar_exact`: exact two-sided binomial test on the discordant pairs.
* `paired_bootstrap`: the existing seeded `bootstrap_ci` over per-item
  differences (treatment minus baseline, each 0 or 1).
* `holm`: Holm-Bonferroni step-down adjustment across a pre-registered family.
* `min_items_for_effect`: how many items a paired test needs to see an effect,
  so a report can say what its sample size can and cannot detect.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from ai.evals.rag_agent import bootstrap_ci


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value. `b`, `c` are the discordant counts."""
    if b < 0 or c < 0:
        raise ValueError("discordant counts must be non-negative")
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2.0 * tail)


def paired_bootstrap(
    baseline: Sequence[bool], treatment: Sequence[bool], *, n_resamples: int = 2000, seed: int = 0
) -> tuple[float, float, float]:
    """(mean difference, low, high) of treatment minus baseline, 95% CI."""
    if len(baseline) != len(treatment):
        raise ValueError("paired samples must have the same length")
    diffs = [float(t) - float(b) for b, t in zip(baseline, treatment, strict=True)]
    return bootstrap_ci(diffs, n_resamples=n_resamples, seed=seed)


def holm(p_values: dict[str, float]) -> dict[str, float]:
    """Holm-Bonferroni adjusted p-values, monotone, capped at 1."""
    ordered = sorted(p_values.items(), key=lambda kv: (kv[1], kv[0]))
    m = len(ordered)
    adjusted: dict[str, float] = {}
    running = 0.0
    for rank, (name, p) in enumerate(ordered):
        running = max(running, min(1.0, (m - rank) * p))
        adjusted[name] = running
    return adjusted


def min_items_for_effect(effect: float, discordant: float, *, alpha: float = 0.05, power: float = 0.8) -> int:
    """Approximate paired items needed for McNemar to detect `effect`.

    `effect` is the accuracy gain (e.g. 0.10) and `discordant` the expected
    fraction of items where the two runs disagree. Normal approximation
    (Connor 1987), two-sided.
    """
    if not 0 < effect <= discordant <= 1:
        raise ValueError("need 0 < effect <= discordant <= 1")
    z_a = _z(1 - alpha / 2)
    z_b = _z(power)
    n = (z_a * math.sqrt(discordant) + z_b * math.sqrt(discordant - effect**2)) ** 2 / effect**2
    return math.ceil(n)


def _z(p: float) -> float:
    """Inverse standard normal CDF by bisection (stdlib only)."""
    lo, hi = -10.0, 10.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if 0.5 * math.erfc(-mid / math.sqrt(2)) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


__all__ = ["holm", "mcnemar_exact", "min_items_for_effect", "paired_bootstrap"]
