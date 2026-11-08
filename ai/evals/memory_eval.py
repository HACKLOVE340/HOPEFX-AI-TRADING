# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Memory evaluation (crosswalk 3.9.14).

Plants known facts among distractors in a caller-supplied memory, then asks
probe questions and checks whether the right fact is retrieved: recall@k, MRR,
and -- for memories that support update -- whether the CURRENT value outranks
a superseded one (staleness). The memory is driven only through two callables,
``write(key, text)`` and ``search(query, k) -> list[key]``, so any store can be
measured. Synthetic probes measure retrieval, not answer quality.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Probe:
    query: str
    expected_key: str
    stale_key: str | None = None


@dataclass(frozen=True)
class MemoryEvalResult:
    recall_at_k: float
    mrr: float
    stale_preferred: int
    n_probes: int
    misses: tuple[str, ...]


def evaluate_memory(
    write: Callable[[str, str], None],
    search: Callable[[str, int], Sequence[str]],
    facts: dict[str, str],
    probes: Sequence[Probe],
    *,
    k: int = 5,
) -> MemoryEvalResult:
    if not probes:
        raise ValueError("at least one probe is required")
    for key, text in facts.items():
        write(key, text)
    hits = 0
    rr = 0.0
    stale = 0
    misses: list[str] = []
    for p in probes:
        got = list(search(p.query, k))[:k]
        if p.expected_key in got:
            hits += 1
            rank = got.index(p.expected_key) + 1
            rr += 1.0 / rank
            if p.stale_key in got and got.index(p.stale_key) < rank - 1:
                stale += 1
        else:
            misses.append(p.query)
            if p.stale_key in got:
                stale += 1
    n = len(probes)
    return MemoryEvalResult(hits / n, rr / n, stale, n, tuple(misses))
