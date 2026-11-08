# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Link-prediction scores over a TypedGraph. Proposals only: nothing is written back."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from ai.graph.view import TypedGraph

Adjacency = dict[str, frozenset[str]]


def common_neighbours(adj: Adjacency, a: str, b: str) -> float:
    return float(len(adj[a] & adj[b]))


def jaccard(adj: Adjacency, a: str, b: str) -> float:
    union = adj[a] | adj[b]
    return len(adj[a] & adj[b]) / len(union) if union else 0.0


def adamic_adar(adj: Adjacency, a: str, b: str) -> float:
    # A shared neighbour touches both a and b, so its degree is >= 2 and ln > 0.
    return sum(1.0 / math.log(len(adj[z])) for z in adj[a] & adj[b])


def preferential_attachment(adj: Adjacency, a: str, b: str) -> float:
    return float(len(adj[a]) * len(adj[b]))


SCORERS: dict[str, Callable[[Adjacency, str, str], float]] = {
    "common_neighbours": common_neighbours,
    "jaccard": jaccard,
    "adamic_adar": adamic_adar,
    "preferential_attachment": preferential_attachment,
}


@dataclass(frozen=True)
class LinkSuggestion:
    """A proposed link. `shared_neighbours` is the explanation; nothing here is applied."""

    node: str
    candidate: str
    score: float
    scorer: str
    shared_neighbours: tuple[str, ...]
    proposal_only: bool = True


def suggest_links(
    graph: TypedGraph,
    node: str,
    k: int = 5,
    *,
    scorer: str = "adamic_adar",
    as_of: datetime | str | None = None,
    candidate_type: str | None = None,
) -> list[LinkSuggestion]:
    """Top-k non-neighbours of `node` sharing at least one neighbour, best first.

    With `as_of`, only edges with timestamp <= as_of are used. Ties break by
    candidate id so the order is deterministic.
    """
    if scorer not in SCORERS:
        raise ValueError(f"unknown scorer {scorer!r}; choose from {sorted(SCORERS)}")
    view = graph.as_of(as_of) if as_of is not None else graph
    if node not in view:
        return []
    adj = view.adjacency()
    fn = SCORERS[scorer]
    out = []
    for cand in sorted(adj):
        if cand == node or cand in adj[node]:
            continue
        if candidate_type is not None and view.node_type(cand) != candidate_type:
            continue
        shared = adj[node] & adj[cand]
        if not shared:
            continue
        out.append(LinkSuggestion(node, cand, fn(adj, node, cand), scorer, tuple(sorted(shared))))
    out.sort(key=lambda s: (-s.score, s.candidate))
    return out[: max(k, 0)]
