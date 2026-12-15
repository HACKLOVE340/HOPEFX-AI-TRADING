# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Licence-gated GraphRAG over the assistant's CorpusGate-admitted corpus.

Builds a ``TypedGraph`` and ``GraphRAGIndex`` strictly from sections admitted
by ``ai.assistant.corpus_sources.default_gate()`` (or an injected gate) and
backed by real ``ai.knowledge.registry.Asset`` records. Feature-flagged behind
``CHAT_GRAPHRAG_ENABLED`` (default ``false``) so stock deployments keep their
existing retrieval path until explicitly opted in.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from ai.assistant.corpus_sources import content_sha256, default_gate, source_id_for
from ai.assistant.knowledge import Section, curated_facts
from ai.graph.graphrag import GraphDocument, GraphRAGIndex
from ai.graph.view import TypedGraph
from ai.knowledge.registry import Asset

_TOKEN_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]{3,}")
_STOPWORDS = frozenset(
    {
        "this",
        "that",
        "with",
        "from",
        "have",
        "will",
        "your",
        "into",
        "when",
        "what",
        "where",
        "which",
        "about",
        "there",
        "their",
        "they",
        "them",
        "then",
        "than",
        "only",
        "also",
        "more",
        "most",
        "some",
        "such",
        "each",
        "other",
        "through",
        "used",
        "uses",
        "using",
    }
)


def graphrag_enabled() -> bool:
    """Return True only when ``CHAT_GRAPHRAG_ENABLED`` is explicitly enabled."""
    return os.getenv("CHAT_GRAPHRAG_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}


def _extract_concepts(title: str, body: str, *, limit: int = 6) -> tuple[str, ...]:
    counts: dict[str, int] = {}
    for word in _TOKEN_RE.findall(f"{title} {body}".lower()):
        if word in _STOPWORDS:
            continue
        counts[word] = counts.get(word, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return tuple(f"concept:{w}" for w, _ in ranked[:limit])


def _resolve_asset(gate: Any, sid: str, group: Sequence[Section]) -> Asset | None:
    sha = content_sha256(group)
    reg = getattr(gate, "registry", None)
    if reg is None:
        inner = getattr(gate, "_primary", None) or getattr(gate, "_fallback", None)
        reg = getattr(inner, "registry", None) if inner is not None else None
    if reg is None:
        return None
    try:
        asset = reg.find_by_hash(sha)
    except Exception:
        return None
    if asset is not None and asset.source.id == sid:
        return asset
    return None


def build_corpus_graphrag(
    *,
    gate: Any | None = None,
    pool: Sequence[tuple[str, Section]] | None = None,
    seed: int = 0,
) -> tuple[GraphRAGIndex, dict[str, Any]]:
    """Build a ``GraphRAGIndex`` over CorpusGate-admitted sections with real ``Asset`` records."""
    active_gate = gate if gate is not None else default_gate()
    raw_pool: list[tuple[str, Section]] = list(pool) if pool is not None else [("fact", s) for s in curated_facts()]
    admitted_pool = active_gate.filter(raw_pool)

    by_source: dict[str, list[Section]] = {}
    for kind, sec in admitted_pool:
        sid = source_id_for(kind, sec)
        by_source.setdefault(sid, []).append(sec)

    graph = TypedGraph()
    docs: list[GraphDocument] = []
    now = datetime.now(UTC)
    skipped_without_asset = 0

    for sid, sections in sorted(by_source.items()):
        asset = _resolve_asset(active_gate, sid, sections)
        if asset is None:
            skipped_without_asset += len(sections)
            continue
        graph.add_node(sid, "source", first_seen=now)
        for idx, sec in enumerate(sections):
            doc_id = f"{sid}#{idx}"
            sec_node = f"section:{doc_id}"
            graph.add_edge(sid, "contains", sec_node, now, src_type="source", dst_type="section")
            concepts = _extract_concepts(sec.heading, sec.body)
            for concept in concepts:
                graph.add_edge(sec_node, "mentions", concept, now, src_type="section", dst_type="concept")
            text = f"{sec.heading}. {sec.body}".strip()
            docs.append(GraphDocument(doc_id=doc_id, text=text, entities=(sid, sec_node, *concepts), asset=asset))

    index = GraphRAGIndex(graph, docs, seed=seed)
    stats = {
        "sources_admitted": len(by_source),
        "documents_indexed": len(docs) - len(index.refused),
        "documents_refused": len(index.refused),
        "skipped_without_asset": skipped_without_asset,
        "communities": len(index.communities),
        "nodes": len(graph.nodes()),
        "edges": len(graph.edges),
    }
    return index, stats


def query_corpus_graph(
    query: str,
    *,
    top_communities: int = 2,
    k: int = 4,
    force: bool = False,
    gate: Any | None = None,
    pool: Sequence[tuple[str, Section]] | None = None,
) -> dict[str, Any]:
    """Query the licence-gated corpus GraphRAG index when enabled (or ``force=True``)."""
    enabled = graphrag_enabled()
    if not enabled and not force:
        return {
            "enabled": False,
            "query": query,
            "results": [],
            "reason": "CHAT_GRAPHRAG_ENABLED is false",
        }
    index, stats = build_corpus_graphrag(gate=gate, pool=pool)
    hits = index.retrieve(query, top_communities=top_communities, k=k)
    return {
        "enabled": True,
        "query": query,
        "stats": stats,
        "results": [
            {
                "doc_id": h.doc_id,
                "community_id": h.community_id,
                "entities": list(h.entities),
                "score": round(h.score, 6),
                "fenced": h.fenced,
            }
            for h in hits
        ],
    }


def status() -> dict[str, Any]:
    """Non-sensitive status snapshot for ``GET /api/chat/status``."""
    return {
        "enabled": graphrag_enabled(),
        "env_var": "CHAT_GRAPHRAG_ENABLED",
        "licence_gated": True,
    }


__all__ = [
    "build_corpus_graphrag",
    "graphrag_enabled",
    "query_corpus_graph",
    "status",
]
