# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Held-out evaluation: measure each scorer's AUC instead of claiming quality."""

from __future__ import annotations

import random
from datetime import datetime

from ai.graph.link_prediction import SCORERS
from ai.graph.view import TypedGraph


_MIN_EDGES = 2


def auc(positives: list[float], negatives: list[float]) -> float:
    """P(positive scores above negative), ties counting half. Exact pairwise."""
    if not positives or not negatives:
        raise ValueError("AUC needs at least one positive and one negative")
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in positives for n in negatives)
    return wins / (len(positives) * len(negatives))


def evaluate_scorers(
    graph: TypedGraph,
    *,
    holdout: float = 0.2,
    seed: int = 0,
    as_of: datetime | str | None = None,
) -> dict[str, float]:
    """Hide a seeded fraction of edges, score them against equal-count non-edges, report AUC.

    Scores are computed on the graph WITHOUT the held-out edges. Negatives are
    sampled from pairs absent from the full (as_of) graph.
    """
    if not 0.0 < holdout < 1.0:
        raise ValueError("holdout must be in (0, 1)")
    view = graph.as_of(as_of) if as_of is not None else graph
    rng = random.Random(seed)
    pairs = view.pairs()
    if len(pairs) < _MIN_EDGES:
        raise ValueError("need at least two edges to hold one out")
    n_hold = max(1, round(len(pairs) * holdout))
    held = sorted(rng.sample(pairs, n_hold))
    existing = set(pairs)
    nodes = view.nodes()
    negatives: set[tuple[str, str]] = set()
    attempts = 0
    while len(negatives) < n_hold and attempts < 200 * n_hold:
        attempts += 1
        a, b = rng.sample(nodes, 2)
        pair = (min(a, b), max(a, b))
        if pair not in existing:
            negatives.add(pair)
    if not negatives:
        raise ValueError("graph has no non-edges to sample")
    neg = sorted(negatives)
    adj = view.without_pairs(held).adjacency()
    return {
        name: auc([fn(adj, a, b) for a, b in held], [fn(adj, a, b) for a, b in neg]) for name, fn in SCORERS.items()
    }
