# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Bias evaluation across groups (crosswalk 3.9.11).

For a binary decision (e.g. "assistant recommended a risk reduction",
"support ticket escalated") and a caller-supplied group attribute (region,
plan tier, language), report per-group selection rate, true-positive rate and
false-positive rate, and the gaps between the best- and worst-treated group:
demographic parity difference, disparate-impact ratio, equal-opportunity
difference and equalised-odds difference.

A group smaller than ``min_group_size`` is reported as ``insufficient`` and
excluded from gap figures rather than producing a noisy number. No sensitive
attribute is inferred: groups are what the caller passes.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class GroupStats:
    n: int
    selection_rate: float
    tpr: float | None
    fpr: float | None


@dataclass(frozen=True)
class BiasReport:
    groups: dict[str, GroupStats]
    insufficient: tuple[str, ...]
    demographic_parity_difference: float | None
    disparate_impact_ratio: float | None
    equal_opportunity_difference: float | None
    equalized_odds_difference: float | None


def _gap(values: list[float]) -> float | None:
    return float(max(values) - min(values)) if len(values) >= 2 else None  # noqa: PLR2004


def bias_report(
    y_pred: Sequence[int], groups: Sequence[str], y_true: Sequence[int] | None = None, *, min_group_size: int = 30
) -> BiasReport:
    yp = np.asarray(y_pred, dtype=int)
    g = np.asarray(groups, dtype=object)
    if len(yp) != len(g) or len(yp) == 0:
        raise ValueError("y_pred and groups must be equal-length and non-empty")
    if not set(np.unique(yp)) <= {0, 1}:
        raise ValueError("y_pred must be binary 0/1")
    yt = None if y_true is None else np.asarray(y_true, dtype=int)
    if yt is not None and len(yt) != len(yp):
        raise ValueError("y_true length mismatch")
    stats: dict[str, GroupStats] = {}
    small: list[str] = []
    for name in sorted({str(x) for x in g}):
        m = g.astype(str) == name
        if m.sum() < min_group_size:
            small.append(name)
            continue
        tpr = fpr = None
        if yt is not None:
            pos, neg = m & (yt == 1), m & (yt == 0)
            # guarded by pos.any()
            tpr = float(yp[pos].mean()) if pos.any() else None  # healer: ignore
            # guarded by neg.any()
            fpr = float(yp[neg].mean()) if neg.any() else None  # healer: ignore
        # group is non-empty (name comes from g)
        stats[name] = GroupStats(int(m.sum()), float(yp[m].mean()), tpr, fpr)  # healer: ignore
    sel = [s.selection_rate for s in stats.values()]
    tprs = [s.tpr for s in stats.values() if s.tpr is not None]
    fprs = [s.fpr for s in stats.values() if s.fpr is not None]
    di = (min(sel) / max(sel)) if len(sel) >= 2 and max(sel) > 0 else None  # noqa: PLR2004
    eo_t, eo_f = _gap(tprs), _gap(fprs)
    eodds = max(eo_t, eo_f) if eo_t is not None and eo_f is not None else None
    return BiasReport(stats, tuple(small), _gap(sel), di, eo_t, eodds)
