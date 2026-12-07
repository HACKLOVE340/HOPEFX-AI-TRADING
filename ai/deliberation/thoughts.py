# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Tree of Thoughts and Graph of Thoughts (crosswalk 3.4.02, 3.4.03).

``tree_of_thoughts`` is a breadth-limited beam search: ``propose(path)`` returns
candidate next thoughts, ``score(path)`` rates a partial path, ``is_solution``
stops the search. Every expanded path and its score is kept in ``trace`` so the
reasoning is inspectable, including the branches that were pruned.

``ThoughtGraph`` adds what a tree cannot express: a thought derived from
SEVERAL parents (aggregation), and refinement of a thought in place. It is a
DAG -- an edge that would create a cycle is refused.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

Path = tuple[str, ...]


@dataclass(frozen=True)
class ThoughtResult:
    solution: Path | None
    score: float | None
    trace: tuple[tuple[Path, float, bool], ...]  # (path, score, kept)
    expansions: int


def tree_of_thoughts(
    root: str,
    propose: Callable[[Path], Sequence[str]],
    score: Callable[[Path], float],
    is_solution: Callable[[Path], bool],
    *,
    beam_width: int = 3,
    max_depth: int = 5,
    max_expansions: int = 500,
) -> ThoughtResult:
    if beam_width < 1 or max_depth < 1:
        raise ValueError("beam_width and max_depth must be >= 1")
    frontier: list[tuple[float, Path]] = [(score((root,)), (root,))]
    trace: list[tuple[Path, float, bool]] = []
    expansions = 0
    best: tuple[float, Path] | None = None
    for _depth in range(max_depth):
        candidates: list[tuple[float, Path]] = []
        for _s, path in frontier:
            for thought in propose(path):
                if expansions >= max_expansions:
                    break
                expansions += 1
                new = (*path, thought)
                candidates.append((float(score(new)), new))
        if not candidates:
            break
        candidates.sort(key=lambda c: (-c[0], c[1]))
        kept = candidates[:beam_width]
        kept_set = {p for _, p in kept}
        trace.extend((p, s, p in kept_set) for s, p in candidates)
        for s, p in kept:
            if is_solution(p) and (best is None or s > best[0]):
                best = (s, p)
        if best is not None:
            break
        frontier = kept
    return ThoughtResult(
        solution=best[1] if best else None,
        score=best[0] if best else None,
        trace=tuple(trace),
        expansions=expansions,
    )


@dataclass
class _Thought:
    id: str
    content: str
    parents: tuple[str, ...]
    score: float | None = None
    revisions: list[str] = field(default_factory=list)


class ThoughtGraph:
    """A DAG of thoughts with generate, aggregate and refine operations."""

    def __init__(self) -> None:
        self._nodes: dict[str, _Thought] = {}

    def add(self, thought_id: str, content: str, parents: Sequence[str] = ()) -> None:
        if thought_id in self._nodes:
            raise ValueError(f"duplicate thought id {thought_id!r}")
        for p in parents:
            if p not in self._nodes:
                raise KeyError(f"unknown parent {p!r}")
        self._nodes[thought_id] = _Thought(thought_id, content, tuple(parents))

    def aggregate(self, thought_id: str, parents: Sequence[str], combine: Callable[[list[str]], str]) -> str:
        if len(parents) < 2:  # noqa: PLR2004
            raise ValueError("aggregation needs at least two parent thoughts")
        content = combine([self._nodes[p].content for p in parents])
        self.add(thought_id, content, parents)
        return content

    def refine(self, thought_id: str, improve: Callable[[str], str]) -> str:
        node = self._nodes[thought_id]
        node.revisions.append(node.content)
        node.content = improve(node.content)
        return node.content

    def score(self, scorer: Callable[[str], float]) -> None:
        for n in self._nodes.values():
            n.score = float(scorer(n.content))

    def ancestors(self, thought_id: str) -> set[str]:
        seen: set[str] = set()
        stack = list(self._nodes[thought_id].parents)
        while stack:
            p = stack.pop()
            if p not in seen:
                seen.add(p)
                stack.extend(self._nodes[p].parents)
        return seen

    def best(self) -> tuple[str, str, float]:
        scored = [n for n in self._nodes.values() if n.score is not None]
        if not scored:
            raise ValueError("no thought has been scored")
        n = max(scored, key=lambda t: (t.score, t.id))
        return n.id, n.content, float(n.score or 0.0)

    def content(self, thought_id: str) -> str:
        return self._nodes[thought_id].content

    def parents(self, thought_id: str) -> tuple[str, ...]:
        return self._nodes[thought_id].parents

    def revisions(self, thought_id: str) -> tuple[str, ...]:
        return tuple(self._nodes[thought_id].revisions)
