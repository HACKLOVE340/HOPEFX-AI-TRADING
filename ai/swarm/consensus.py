# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Aggregate several agents' outputs and report how much they disagree.

Every function returns the winner AND the dissent, because a 51/49 split and a
unanimous vote must not look the same to the caller. Not wired to trading.
"""

from __future__ import annotations

from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from ai.swarm.optimisers import SwarmError


@dataclass(frozen=True)
class VoteResult:
    winner: Hashable | None
    tally: dict[Hashable, float]
    agreement: float  # winner's share of total weight, in [0, 1]
    dissent: float  # 1 - agreement
    tied: bool


@dataclass(frozen=True)
class BordaResult:
    ranking: list[Hashable]
    scores: dict[Hashable, float]
    winner: Hashable | None
    agreement: float  # winner's share of the maximum possible points
    dissent: float
    tied: bool


@dataclass(frozen=True)
class RobustEstimate:
    value: float
    kept: list[float]
    rejected: list[float]
    spread: float  # MAD of the kept values (raw, unscaled)
    dissent: float  # rejected fraction of all estimates


def _weights(weights: Sequence[float] | None, n: int) -> list[float]:
    w = [1.0] * n if weights is None else [float(x) for x in weights]
    if len(w) != n or any(x < 0 or not np.isfinite(x) for x in w):
        raise SwarmError("weights must be finite, non-negative and match the inputs")
    return w


def weighted_majority(votes: Sequence[Hashable], weights: Sequence[float] | None = None) -> VoteResult:
    """Weighted plurality. Ties are flagged, and broken by first appearance."""
    if not votes:
        raise SwarmError("no votes")
    w = _weights(weights, len(votes))
    total = sum(w)
    if total <= 0:
        raise SwarmError("total weight must be positive")
    tally: dict[Hashable, float] = {}
    for v, x in zip(votes, w, strict=True):
        tally[v] = tally.get(v, 0.0) + x
    top = max(tally.values())
    leaders = [k for k, x in tally.items() if x == top]
    agreement = top / total
    return VoteResult(leaders[0], tally, agreement, 1.0 - agreement, len(leaders) > 1)


def borda_count(rankings: Sequence[Sequence[Hashable]], weights: Sequence[float] | None = None) -> BordaResult:
    """Borda count over full rankings (best first); n-1 points for first place."""
    if not rankings:
        raise SwarmError("no rankings")
    items = set(rankings[0])
    if any(set(r) != items or len(set(r)) != len(r) for r in rankings):
        raise SwarmError("every ranking must list the same distinct candidates")
    w = _weights(weights, len(rankings))
    n = len(items)
    scores: dict[Hashable, float] = dict.fromkeys(rankings[0], 0.0)
    for r, x in zip(rankings, w, strict=True):
        for pos, cand in enumerate(r):
            scores[cand] += x * (n - 1 - pos)
    order = sorted(scores, key=lambda k: -scores[k])  # stable: first appearance on ties
    top = scores[order[0]]
    tied = sum(1 for k in scores if scores[k] == top) > 1
    max_pts = sum(w) * (n - 1)
    agreement = top / max_pts if max_pts > 0 else 0.0
    return BordaResult(order, scores, order[0], agreement, 1.0 - agreement, tied)


def robust_median(estimates: Sequence[float], *, z_threshold: float = 3.5) -> RobustEstimate:
    """Median of estimates after rejecting outliers by modified z-score
    (0.6745 * |x - median| / MAD > threshold). If MAD is 0, anything differing
    from the median is rejected."""
    x = np.asarray(estimates, dtype=float)
    if x.size == 0 or not np.all(np.isfinite(x)):
        raise SwarmError("estimates must be non-empty and finite")
    med = float(np.median(x))
    mad = float(np.median(np.abs(x - med)))
    mask = x == med if mad == 0.0 else 0.6745 * np.abs(x - med) / mad <= z_threshold
    kept = x[mask]
    value = float(np.median(kept))
    spread = float(np.median(np.abs(kept - value)))
    rejected = x[~mask]
    return RobustEstimate(value, kept.tolist(), rejected.tolist(), spread, rejected.size / x.size)


def agreement_summary(votes: Mapping[str, Hashable]) -> VoteResult:
    """Unweighted vote over a ``{agent: choice}`` mapping."""
    return weighted_majority(list(votes.values()))
