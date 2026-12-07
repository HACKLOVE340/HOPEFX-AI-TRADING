# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Community detection by asynchronous label propagation, deterministic given a seed."""

from __future__ import annotations

import random
from collections import Counter

from ai.graph.view import TypedGraph


def label_propagation(graph: TypedGraph, seed: int = 0, max_iter: int = 100) -> list[list[str]]:
    """Return communities as sorted member lists, ordered by smallest member.

    Visit order is shuffled per sweep from `seed`; label ties break to the
    smallest label, so equal seeds give equal output.
    """
    adj = graph.adjacency()
    rng = random.Random(seed)
    label = {n: n for n in sorted(adj)}
    order = sorted(adj)
    for _ in range(max_iter):
        rng.shuffle(order)
        changed = False
        for n in order:
            if not adj[n]:
                continue
            counts = Counter(label[m] for m in adj[n])
            best = max(counts.values())
            new = min(lab for lab, c in counts.items() if c == best)
            if new != label[n]:
                label[n] = new
                changed = True
        if not changed:
            break
    groups: dict[str, list[str]] = {}
    for n, lab in label.items():
        groups.setdefault(lab, []).append(n)
    return sorted((sorted(g) for g in groups.values()), key=lambda g: g[0])
