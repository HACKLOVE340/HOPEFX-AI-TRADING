# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""GraphRAG: retrieve through graph communities, not only through documents (crosswalk 3.5.11).

1. Communities come from ``ai.graph.community.label_propagation`` on a
   ``TypedGraph`` (or ``SqliteGraphStore.to_typed_graph()``).
2. Each community gets an EXTRACTIVE summary: its member entities by degree and
   the leading sentences of the documents attached to them. No model writes the
   summary, so it can contain nothing the documents do not.
3. ``retrieve(query)`` ranks communities by similarity of query to summary, then
   ranks the documents inside the best communities, and returns them fenced by
   ``ai.guardrails.untrusted.guard`` with their community and entity provenance.

Documents are admitted only if their ``ai.knowledge`` asset passes
``can_retrieve``; a refused document is counted, never indexed.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from ai.fewshot.text import bow, cosine
from ai.graph.community import label_propagation
from ai.graph.view import TypedGraph
from ai.guardrails.untrusted import guard
from ai.knowledge.registry import Asset, can_retrieve


@dataclass(frozen=True)
class GraphDocument:
    doc_id: str
    text: str
    entities: tuple[str, ...]
    asset: Asset


@dataclass(frozen=True)
class Community:
    community_id: int
    members: tuple[str, ...]
    summary: str
    doc_ids: tuple[str, ...]


@dataclass(frozen=True)
class RetrievedContext:
    doc_id: str
    community_id: int
    entities: tuple[str, ...]
    score: float
    fenced: str


_SENT = re.compile(r"(?<=[.!?])\s+")


class GraphRAGIndex:
    def __init__(self, graph: TypedGraph, documents: Sequence[GraphDocument], *, seed: int = 0) -> None:
        self.refused: list[str] = []
        self._docs: dict[str, GraphDocument] = {}
        for d in documents:
            if can_retrieve(d.asset):
                self._docs[d.doc_id] = d
            else:
                self.refused.append(d.doc_id)
        adj = graph.adjacency()
        groups = label_propagation(graph, seed=seed)
        self.communities: list[Community] = []
        for cid, members in enumerate(groups):
            mset = set(members)
            docs = sorted(i for i, d in self._docs.items() if mset & set(d.entities))
            by_degree = sorted(members, key=lambda n: (-len(adj.get(n, ())), n))
            lead = [_SENT.split(self._docs[i].text.strip())[0] for i in docs]
            summary = "Entities: " + ", ".join(by_degree) + (". " + " ".join(lead) if lead else "")
            self.communities.append(Community(cid, tuple(members), summary, tuple(docs)))

    def retrieve(self, query: str, *, top_communities: int = 2, k: int = 4) -> list[RetrievedContext]:
        q = bow(query)
        ranked = sorted(self.communities, key=lambda c: (-cosine(q, bow(c.summary)), c.community_id))
        out: list[RetrievedContext] = []
        for c in ranked[:top_communities]:
            if cosine(q, bow(c.summary)) <= 0:
                continue
            for doc_id in c.doc_ids:
                d = self._docs[doc_id]
                score = cosine(q, bow(d.text + " " + " ".join(d.entities)))
                if score <= 0:
                    continue
                fenced = guard(d.text, f"graphrag:{doc_id}").fenced
                out.append(RetrievedContext(doc_id, c.community_id, d.entities, score, fenced))
        dedup: dict[str, RetrievedContext] = {}
        for r in out:
            if r.doc_id not in dedup or r.score > dedup[r.doc_id].score:
                dedup[r.doc_id] = r
        return sorted(dedup.values(), key=lambda r: (-r.score, r.doc_id))[:k]
