"""Directed acyclic causal graphs with d-separation and the backdoor criterion."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


class GraphCycleError(ValueError):
    """Raised when an edge set would make the causal graph cyclic."""


class AdjustmentRefused(ValueError):
    """Raised when an adjustment set fails the backdoor criterion."""


@dataclass(frozen=True)
class BackdoorResult:
    """Outcome of a backdoor-criterion check. ``valid`` False carries a reason."""

    treatment: str
    outcome: str
    adjustment_set: frozenset[str] | None
    valid: bool
    reason: str


class CausalGraph:
    """A DAG over named variables. Cycles are refused at construction and on add."""

    def __init__(self, edges: Iterable[tuple[str, str]] = (), nodes: Iterable[str] = ()) -> None:
        self._parents: dict[str, set[str]] = {}
        self._children: dict[str, set[str]] = {}
        for node in nodes:
            self.add_node(node)
        for src, dst in edges:
            self.add_edge(src, dst)

    @property
    def nodes(self) -> set[str]:
        return set(self._parents)

    def add_node(self, node: str) -> None:
        self._parents.setdefault(node, set())
        self._children.setdefault(node, set())

    def add_edge(self, src: str, dst: str) -> None:
        if src == dst:
            raise GraphCycleError(f"self-loop refused: {src} -> {dst}")
        self.add_node(src)
        self.add_node(dst)
        if src in self.descendants(dst):
            raise GraphCycleError(f"edge {src} -> {dst} would create a cycle")
        self._parents[dst].add(src)
        self._children[src].add(dst)

    def edge_list(self) -> list[tuple[str, str]]:
        return sorted((p, c) for c, ps in self._parents.items() for p in ps)

    def parents(self, node: str) -> set[str]:
        return set(self._parents[node])

    def children(self, node: str) -> set[str]:
        return set(self._children[node])

    @staticmethod
    def _reach(start: Iterable[str], step: dict[str, set[str]]) -> set[str]:
        seen: set[str] = set()
        stack = list(start)
        while stack:
            for nxt in step.get(stack.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return seen

    def descendants(self, node: str) -> set[str]:
        return self._reach([node], self._children)

    def ancestors(self, node: str) -> set[str]:
        return self._reach([node], self._parents)

    def _require(self, names: Iterable[str]) -> None:
        missing = [n for n in names if n not in self._parents]
        if missing:
            raise KeyError(f"unknown variables: {sorted(missing)}")

    def d_separated(self, xs: Iterable[str], ys: Iterable[str], zs: Iterable[str] = ()) -> bool:
        """True when every X is d-separated from every Y given Z.

        Moralised ancestral graph method: restrict to ancestors of X, Y, Z; marry
        co-parents; drop directions; delete Z; test undirected reachability.
        """
        xs, ys, zs = set(xs), set(ys), set(zs)
        self._require(xs | ys | zs)
        if xs & ys:
            return False
        keep = set(xs | ys | zs)
        for n in xs | ys | zs:
            keep |= self.ancestors(n)
        adj: dict[str, set[str]] = {n: set() for n in keep}
        for child in keep:
            ps = self._parents[child] & keep
            for p in ps:
                adj[p].add(child)
                adj[child].add(p)
                for q in ps:
                    if q != p:
                        adj[p].add(q)
        seen = set(xs)
        stack = list(xs)
        while stack:
            for nxt in adj[stack.pop()]:
                if nxt in zs or nxt in seen:
                    continue
                if nxt in ys:
                    return False
                seen.add(nxt)
                stack.append(nxt)
        return True

    def _without_outgoing(self, node: str) -> CausalGraph:
        return CausalGraph(edges=[(p, c) for p, c in self.edge_list() if p != node], nodes=self.nodes)

    def check_backdoor(self, treatment: str, outcome: str, adjustment: Iterable[str]) -> BackdoorResult:
        """Pearl's backdoor criterion for (treatment -> outcome) given ``adjustment``."""
        z = frozenset(adjustment)
        self._require({treatment, outcome} | z)
        if treatment in z or outcome in z:
            return BackdoorResult(treatment, outcome, z, False, "adjustment set contains treatment or outcome")
        bad = sorted(z & self.descendants(treatment))
        if bad:
            return BackdoorResult(
                treatment,
                outcome,
                z,
                False,
                f"adjustment set contains descendants of {treatment}: {bad}",
            )
        if not self._without_outgoing(treatment).d_separated({treatment}, {outcome}, z):
            return BackdoorResult(
                treatment,
                outcome,
                z,
                False,
                f"a backdoor path between {treatment} and {outcome} remains open",
            )
        return BackdoorResult(treatment, outcome, z, True, "backdoor criterion satisfied")

    def find_adjustment_set(self, treatment: str, outcome: str) -> BackdoorResult:
        """Try parents(T), then non-descendant ancestors of T and Y; refuse otherwise."""
        self._require({treatment, outcome})
        if outcome in self.ancestors(treatment):
            return BackdoorResult(treatment, outcome, None, False, f"{outcome} is an ancestor of {treatment}")
        candidates = [
            self.parents(treatment),
            (self.ancestors(treatment) | self.ancestors(outcome)) - self.descendants(treatment) - {treatment, outcome},
        ]
        for cand in candidates:
            res = self.check_backdoor(treatment, outcome, cand)
            if res.valid:
                return res
        return BackdoorResult(treatment, outcome, None, False, "no valid backdoor adjustment set found")
