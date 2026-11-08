# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A persisted property-graph store on stdlib SQLite (crosswalk 3.5.09).

Not Neo4j: no Cypher, no clustering. It is a real on-disk graph database in the
narrow sense -- typed nodes and typed, directed relationships with JSON
properties, indexed adjacency, multi-hop traversal via a recursive CTE, shortest
path, and triple-pattern matching -- that survives a restart and interoperates
with ``ai.graph.view.TypedGraph`` so link prediction / communities run on it.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections import deque
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from ai.graph.view import TypedGraph

_SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS node (id TEXT PRIMARY KEY, type TEXT NOT NULL, props TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS edge (
  src TEXT NOT NULL REFERENCES node(id), rel TEXT NOT NULL, dst TEXT NOT NULL REFERENCES node(id),
  props TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (src, rel, dst));
CREATE INDEX IF NOT EXISTS edge_dst ON edge(dst, rel);
CREATE INDEX IF NOT EXISTS node_type ON node(type);
"""


class SqliteGraphStore:
    def __init__(self, path: str = ":memory:") -> None:
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.executescript(_SCHEMA)
        self._lock = threading.Lock()

    def close(self) -> None:
        self._db.close()

    def upsert_node(self, node_id: str, node_type: str, props: Mapping[str, Any] | None = None) -> None:
        if not node_id or not node_type:
            raise ValueError("node id and type are required")
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO node VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET type=excluded.type, props=excluded.props",
                (node_id, node_type, json.dumps(dict(props or {}), sort_keys=True)),
            )

    def add_edge(
        self, src: str, rel: str, dst: str, props: Mapping[str, Any] | None = None, *, ts: str | None = None
    ) -> None:
        if not rel:
            raise ValueError("relationship type is required")
        with self._lock, self._db:
            try:
                self._db.execute(
                    "INSERT OR REPLACE INTO edge VALUES (?,?,?,?,?)",
                    (src, rel, dst, json.dumps(dict(props or {}), sort_keys=True), ts or datetime.now(UTC).isoformat()),
                )
            except sqlite3.IntegrityError as exc:
                raise KeyError(f"both endpoints must exist: {src!r} -> {dst!r}") from exc

    def node(self, node_id: str) -> dict[str, Any] | None:
        row = self._db.execute("SELECT id, type, props FROM node WHERE id=?", (node_id,)).fetchone()
        return None if row is None else {"id": row[0], "type": row[1], "props": json.loads(row[2])}

    def counts(self) -> tuple[int, int]:
        n = self._db.execute("SELECT COUNT(*) FROM node").fetchone()[0]
        e = self._db.execute("SELECT COUNT(*) FROM edge").fetchone()[0]
        return int(n), int(e)

    def neighbours(self, node_id: str, *, rel: str | None = None, direction: str = "out") -> list[str]:
        if direction not in {"out", "in", "both"}:
            raise ValueError("direction must be out, in or both")
        out: set[str] = set()
        clause, args = ("AND rel=?", [rel]) if rel else ("", [])
        if direction in {"out", "both"}:
            out |= {r[0] for r in self._db.execute(f"SELECT dst FROM edge WHERE src=? {clause}", [node_id, *args])}
        if direction in {"in", "both"}:
            out |= {r[0] for r in self._db.execute(f"SELECT src FROM edge WHERE dst=? {clause}", [node_id, *args])}
        return sorted(out)

    def within_hops(self, node_id: str, max_hops: int) -> dict[str, int]:
        """Undirected multi-hop reach via recursive CTE: {node: min hops}."""
        if max_hops < 0:
            raise ValueError("max_hops must be >= 0")
        rows = self._db.execute(
            """
            WITH RECURSIVE und(a, b) AS (SELECT src, dst FROM edge UNION SELECT dst, src FROM edge),
            reach(n, d) AS (SELECT ?, 0 UNION SELECT und.b, reach.d + 1 FROM reach JOIN und ON und.a = reach.n
                            WHERE reach.d < ?)
            SELECT n, MIN(d) FROM reach GROUP BY n
            """,
            (node_id, max_hops),
        ).fetchall()
        return {r[0]: int(r[1]) for r in rows}

    def shortest_path(self, a: str, b: str) -> list[str] | None:
        if a == b:
            return [a]
        prev: dict[str, str] = {a: a}
        queue = deque([a])
        while queue:
            cur = queue.popleft()
            for nxt in self.neighbours(cur, direction="both"):
                if nxt in prev:
                    continue
                prev[nxt] = cur
                if nxt == b:
                    path = [b]
                    while path[-1] != a:
                        path.append(prev[path[-1]])
                    return path[::-1]
                queue.append(nxt)
        return None

    def match(self, src_type: str | None = None, rel: str | None = None, dst_type: str | None = None) -> list[tuple]:
        """Triple pattern ``(:src_type)-[:rel]->(:dst_type)``; None is a wildcard."""
        sql = "SELECT e.src, e.rel, e.dst FROM edge e JOIN node s ON s.id=e.src JOIN node d ON d.id=e.dst WHERE 1=1"
        args: list[str] = []
        for col, val in (("s.type", src_type), ("e.rel", rel), ("d.type", dst_type)):
            if val is not None:
                sql += f" AND {col}=?"
                args.append(val)
        return [tuple(r) for r in self._db.execute(sql + " ORDER BY 1,2,3", args)]

    def to_typed_graph(self) -> TypedGraph:
        g = TypedGraph()
        for nid, ntype in self._db.execute("SELECT id, type FROM node"):
            g.add_node(nid, ntype)
        for src, rel, dst, ts in self._db.execute("SELECT src, rel, dst, ts FROM edge"):
            g.add_edge(src, rel, dst, ts)
        return g
