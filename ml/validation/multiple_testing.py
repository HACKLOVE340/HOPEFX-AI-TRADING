"""Family-wise error control for a declared family of trials.

Holm (1979), "A Simple Sequentially Rejective Multiple Test Procedure", Scand.
J. Statist. 6(2). Re-implemented; stdlib only.

A family is the set of trials declared BEFORE any is scored. The caller passes
every p-value in it, including the ones that failed: dropping a failed trial
shrinks the family and inflates what survives, which is the selection bias this
exists to remove. ``None`` (a trial that could not be measured) counts as p = 1.
"""

from __future__ import annotations

import math
from collections.abc import Sequence


def holm_adjust(pvalues: Sequence[float | None]) -> list[float]:
    """Holm step-down adjusted p-values, in the input order, each in [0, 1]."""
    ps: list[float] = []
    for raw in pvalues:
        if raw is None:
            ps.append(1.0)
            continue
        p = float(raw)
        if math.isnan(p) or p < 0 or p > 1:
            raise ValueError(f"p-value {raw!r} is not in [0, 1]")
        ps.append(p)
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    adjusted = [1.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * ps[i]))
        adjusted[i] = running
    return adjusted


__all__ = ["holm_adjust"]
