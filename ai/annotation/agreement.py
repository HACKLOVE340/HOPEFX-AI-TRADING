# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Inter-annotator agreement statistics."""

from __future__ import annotations

from collections import Counter
from collections.abc import Hashable, Sequence


def percent_agreement(a: Sequence[Hashable], b: Sequence[Hashable]) -> float:
    if len(a) != len(b) or not a:
        raise ValueError("need two equal-length, non-empty label sequences")
    return sum(x == y for x, y in zip(a, b, strict=True)) / len(a)


def cohen_kappa(a: Sequence[Hashable], b: Sequence[Hashable]) -> float:
    po = percent_agreement(a, b)
    n = len(a)
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    if pe == 1.0:
        return 1.0 if po == 1.0 else 0.0
    return (po - pe) / (1 - pe)


def fleiss_kappa(ratings: Sequence[Sequence[Hashable]]) -> float:
    """``ratings[i]`` is the list of labels item i received; every item needs the same count >= 2."""
    if not ratings:
        raise ValueError("no items")
    m = len(ratings[0])
    if m < 2 or any(len(r) != m for r in ratings):  # noqa: PLR2004
        raise ValueError("every item needs the same number (>= 2) of ratings")
    cats = sorted({x for r in ratings for x in r}, key=repr)
    n = len(ratings)
    counts = [Counter(r) for r in ratings]
    p_i = [(sum(c[k] ** 2 for k in cats) - m) / (m * (m - 1)) for c in counts]
    p_bar = sum(p_i) / n
    p_j = [sum(c[k] for c in counts) / (n * m) for k in cats]
    pe = sum(p * p for p in p_j)
    if pe == 1.0:
        return 1.0
    return (p_bar - pe) / (1 - pe)
