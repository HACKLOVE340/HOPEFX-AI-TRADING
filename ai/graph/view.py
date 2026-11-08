# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A typed, timestamped property-graph view with a read-only memory adapter.

Nodes carry a type; edges carry a relation and a timestamp. The view is a
separate structure: `from_memory` copies edges out of `ai.memory.graph` through
its public `evidence()` reader and never calls `link`, so the memory module's
behaviour (and its per-operator deletion) is untouched.

`as_of(t)` returns a new graph holding only edges with timestamp <= t, which is
the no-look-ahead rule every scorer and the evaluation use.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

DEFAULT_TYPE = "entity"


def parse_ts(value: datetime | str) -> datetime:
    """Return an aware datetime; naive values are taken as UTC."""
    ts = datetime.fromisoformat(value) if isinstance(value, str) else value
    return ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts


@dataclass(frozen=True)
class GraphEdge:
    src: str
    relation: str
    dst: str
    ts: datetime


class TypedGraph:
    """Nodes with a type, edges with a relation and a timestamp."""

    def __init__(self) -> None:
        self._types: dict[str, str] = {}
        self._first_seen: dict[str, datetime | None] = {}
        self._edges: list[GraphEdge] = []

    # -- construction ----------------------------------------------------------

    def add_node(self, node: str, node_type: str = DEFAULT_TYPE, first_seen: datetime | str | None = None) -> None:
        if not node.strip():
            raise ValueError("a node needs an id")
        known = self._types.get(node)
        if known is not None and known != node_type and DEFAULT_TYPE not in (known, node_type):
            raise ValueError(f"node {node!r} is already typed {known!r}, not {node_type!r}")
        if known is None or known == DEFAULT_TYPE:
            self._types[node] = node_type
        if first_seen is not None:
            ts = parse_ts(first_seen)
            old = self._first_seen.get(node)
            self._first_seen[node] = ts if old is None or ts < old else old
        else:
            self._first_seen.setdefault(node, None)

    def add_edge(
        self,
        src: str,
        relation: str,
        dst: str,
        ts: datetime | str,
        *,
        src_type: str = DEFAULT_TYPE,
        dst_type: str = DEFAULT_TYPE,
    ) -> GraphEdge:
        self.add_node(src, src_type)
        self.add_node(dst, dst_type)
        edge = GraphEdge(src, relation, dst, parse_ts(ts))
        self._edges.append(edge)
        return edge

    # -- reading ---------------------------------------------------------------

    @property
    def edges(self) -> tuple[GraphEdge, ...]:
        return tuple(self._edges)

    def nodes(self) -> list[str]:
        return sorted(self._types)

    def node_type(self, node: str) -> str:
        return self._types[node]

    def __contains__(self, node: object) -> bool:
        return node in self._types

    def adjacency(self) -> dict[str, frozenset[str]]:
        """Undirected neighbour sets, ignoring relation and self-loops."""
        adj: dict[str, set[str]] = {n: set() for n in self._types}
        for e in self._edges:
            if e.src != e.dst:
                adj[e.src].add(e.dst)
                adj[e.dst].add(e.src)
        return {n: frozenset(v) for n, v in adj.items()}

    def pairs(self) -> list[tuple[str, str]]:
        """Distinct undirected connected pairs, sorted, as (a, b) with a < b."""
        return sorted({(min(e.src, e.dst), max(e.src, e.dst)) for e in self._edges if e.src != e.dst})

    # -- derived views (always new graphs) --------------------------------------

    def as_of(self, when: datetime | str) -> TypedGraph:
        """Only edges with ts <= when. A node survives if an edge does, or it was first seen by then."""
        cut = parse_ts(when)
        out = TypedGraph()
        for e in self._edges:
            if e.ts <= cut:
                out.add_edge(e.src, e.relation, e.dst, e.ts, src_type=self._types[e.src], dst_type=self._types[e.dst])
        for node, seen in self._first_seen.items():
            if seen is not None and seen <= cut:
                out.add_node(node, self._types[node], seen)
        return out

    def without_pairs(self, pairs: Iterable[tuple[str, str]]) -> TypedGraph:
        """A copy with every edge between the given pairs removed; all nodes kept."""
        drop = {(min(a, b), max(a, b)) for a, b in pairs}
        out = TypedGraph()
        for node, kind in self._types.items():
            out.add_node(node, kind, self._first_seen.get(node))
        for e in self._edges:
            if (min(e.src, e.dst), max(e.src, e.dst)) not in drop:
                out.add_edge(e.src, e.relation, e.dst, e.ts)
        return out


def from_memory(
    operator: str,
    *,
    node_types: Mapping[str, str] | None = None,
    type_of: Callable[[str], str] | None = None,
) -> TypedGraph:
    """Build a view of one operator's memory graph. Read-only.

    Memory edges carry no node types, so types come from the caller
    (`node_types` by id, then `type_of`) and otherwise stay "entity".
    """
    from ai.memory import graph as memory_graph  # local: only the reader is used

    out = TypedGraph()
    for env in memory_graph.evidence(operator=operator):
        row = env.payload
        subject, entity = row["subject"], row["entity"]
        out.add_edge(
            subject,
            row["relation"],
            entity,
            row["at"],
            src_type=_type(subject, node_types, type_of),
            dst_type=_type(entity, node_types, type_of),
        )
    return out


def _type(node: str, node_types: Mapping[str, str] | None, type_of: Callable[[str], str] | None) -> str:
    if node_types and node in node_types:
        return node_types[node]
    return type_of(node) if type_of else DEFAULT_TYPE
