# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Entity resolution: propose merges for near-duplicate node names. Nothing is applied."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

from ai.graph.view import TypedGraph

_SUFFIXES = frozenset(
    {"inc", "incorporated", "ltd", "limited", "llc", "plc", "corp", "corporation", "co", "company", "sa", "ag", "gmbh"}
)


def normalise(name: str) -> str:
    """Casefold, strip accents and punctuation, drop legal suffixes, collapse spaces."""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    tokens = re.sub(r"[^\w\s]|_", " ", text).split()
    kept = [t for t in tokens if t not in _SUFFIXES]
    return " ".join(kept or tokens)


@dataclass(frozen=True)
class MergeProposal:
    keep: str
    drop: str
    similarity: float
    node_type: str
    applied: bool = False


def propose_merges(graph: TypedGraph, threshold: float = 0.88) -> list[MergeProposal]:
    """Same-type node pairs whose normalised names have similarity >= threshold.

    `keep` is the better-connected node (ties: lexicographically smaller). The
    graph is not modified; merging is a human or caller decision. Pairwise, so
    O(n^2) in nodes: fine for the bounded memory graph, not for millions.
    """
    if not 0.0 < threshold <= 1.0:
        raise ValueError("threshold must be in (0, 1]")
    adj = graph.adjacency()
    nodes = graph.nodes()
    names = {n: normalise(n) for n in nodes}
    out = []
    for i, a in enumerate(nodes):
        for b in nodes[i + 1 :]:
            if graph.node_type(a) != graph.node_type(b) or not names[a] or not names[b]:
                continue
            sim = SequenceMatcher(None, names[a], names[b]).ratio()
            if sim >= threshold:
                keep, drop = sorted((a, b), key=lambda n: (-len(adj[n]), n))
                out.append(MergeProposal(keep, drop, round(sim, 6), graph.node_type(a)))
    out.sort(key=lambda m: (-m.similarity, m.keep, m.drop))
    return out
