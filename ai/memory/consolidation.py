# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Memory consolidation planning (crosswalk 3.5.15).

Groups near-duplicate memories (token Jaccard >= ``threshold``) within the
same tenant and kind, and proposes one survivor per group: the most recent,
breaking ties by confidence. It returns a PLAN -- survivors with
``merged_from`` provenance and the ids that would be superseded -- and
deletes nothing. Applying it is the caller's decision through the existing
governed memory write path. Contradictions are not resolved here: two
memories with the same subject and different values are lexically similar
and WILL be grouped, so groups whose texts differ are flagged
``needs_review``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

_TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


@dataclass(frozen=True)
class MemoryRecord:
    memory_id: str
    tenant: str
    kind: str
    text: str
    updated_at: str  # ISO-8601, compared lexically
    confidence: float = 1.0


@dataclass(frozen=True)
class ConsolidationGroup:
    survivor: str
    merged_from: tuple[str, ...]
    needs_review: bool


def _tokens(text: str) -> frozenset[str]:
    return frozenset(_TOKEN.findall(text.lower()))


def jaccard(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta | tb) if ta | tb else 1.0


def plan_consolidation(records: Sequence[MemoryRecord], *, threshold: float = 0.8) -> list[ConsolidationGroup]:
    if not 0.0 < threshold <= 1.0:
        raise ValueError("threshold must be in (0, 1]")
    parent = list(range(len(records)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(records)):
        for j in range(i + 1, len(records)):
            a, b = records[i], records[j]
            if (a.tenant, a.kind) == (b.tenant, b.kind) and jaccard(a.text, b.text) >= threshold:
                parent[find(j)] = find(i)
    groups: dict[int, list[MemoryRecord]] = {}
    for i, r in enumerate(records):
        groups.setdefault(find(i), []).append(r)
    out: list[ConsolidationGroup] = []
    for members in groups.values():
        if len(members) < 2:  # noqa: PLR2004
            continue
        surv = max(members, key=lambda r: (r.updated_at, r.confidence, r.memory_id))
        others = tuple(sorted(r.memory_id for r in members if r is not surv))
        differs = len({_tokens(r.text) for r in members}) > 1
        out.append(ConsolidationGroup(surv.memory_id, others, differs))
    return sorted(out, key=lambda g: g.survivor)
