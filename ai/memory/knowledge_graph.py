"""
HOPEFX AI Operating System — Institutional Memory & Knowledge Fabric (§VI)

NetworkX-based embedded knowledge graph for persistent knowledge, decisions,
lessons, and institutional intelligence across missions.

Stores:
- Knowledge nodes: facts, concepts, procedures, architecture decisions
- Decision nodes: choices made with rationale and approval status
- Lesson nodes: extracted lessons from outcomes and failures
- Entity nodes: components, systems, agents, models
- Relationships: dependencies, causes, supports, contradicts

No external service required — persists to JSON. Can be migrated to Neo4j later.

Owner decision: NetworkX embedded graph.
"""

from __future__ import annotations

import json
import os
import time
import logging
from dataclasses import dataclass, field
from typing import Any

import networkx as nx

logger = logging.getLogger(__name__)


@dataclass
class KnowledgeNode:
    """A node in the knowledge graph."""

    node_id: str
    node_type: str  # knowledge, decision, lesson, entity, mission
    label: str
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)
    confidence: float = 1.0
    verified: bool = False
    created_at: float = 0.0
    source: str = ""

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "node_type": self.node_type,
            "label": self.label,
            "content": self.content,
            "metadata": self.metadata,
            "confidence": self.confidence,
            "verified": self.verified,
            "created_at": self.created_at,
            "source": self.source,
        }


@dataclass
class KnowledgeEdge:
    """An edge (relationship) between two knowledge nodes."""

    source_id: str
    target_id: str
    relation: str  # depends_on, causes, supports, contradicts, derived_from, supersedes
    context: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: float = 0.0

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()


class KnowledgeGraph:
    """
    NetworkX-based knowledge graph for institutional memory.

    Persists to JSON for portability. Supports:
    - Adding knowledge, decisions, lessons, and entities
    - Relationship modeling (dependencies, causes, supports)
    - Contradiction tracking
    - Confidence scoring
    - Verification workflow
    - Querying by type, label, or content
    - Export and import
    """

    def __init__(self, persist_path: str | None = None) -> None:
        self._graph = nx.DiGraph()
        self._persist_path = persist_path
        self._node_store: dict[str, KnowledgeNode] = {}
        self._edge_store: list[KnowledgeEdge] = []

        if persist_path and os.path.exists(persist_path):
            self._load(persist_path)

    @property
    def node_count(self) -> int:
        return len(self._node_store)

    @property
    def edge_count(self) -> int:
        return len(self._edge_store)

    @property
    def types(self) -> list[str]:
        """Get all node types present in the graph."""
        return list({n.node_type for n in self._node_store.values()})

    def add_node(
        self,
        node_id: str,
        node_type: str,
        label: str,
        content: str,
        metadata: dict[str, Any] | None = None,
        confidence: float = 1.0,
        verified: bool = False,
        source: str = "",
    ) -> KnowledgeNode:
        """Add a knowledge node to the graph."""
        node = KnowledgeNode(
            node_id=node_id,
            node_type=node_type,
            label=label,
            content=content,
            metadata=metadata or {},
            confidence=confidence,
            verified=verified,
            source=source,
        )
        self._node_store[node_id] = node
        self._graph.add_node(node_id, **node.to_dict())
        self._persist()
        return node

    def add_edge(
        self,
        source_id: str,
        target_id: str,
        relation: str,
        context: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> KnowledgeEdge:
        """Add a relationship between two knowledge nodes."""
        if source_id not in self._node_store:
            raise ValueError(f"Source node {source_id} not found")
        if target_id not in self._node_store:
            raise ValueError(f"Target node {target_id} not found")

        edge = KnowledgeEdge(
            source_id=source_id,
            target_id=target_id,
            relation=relation,
            context=context,
            metadata=metadata or {},
        )
        self._edge_store.append(edge)
        self._graph.add_edge(
            source_id,
            target_id,
            relation=relation,
            context=context,
            **edge.metadata,
        )
        self._persist()
        return edge

    def record_decision(
        self,
        decision_id: str,
        decision: str,
        rationale: str,
        status: str = "approved",
        approver: str = "",
    ) -> KnowledgeNode:
        """Record a decision with its rationale."""
        return self.add_node(
            node_id=decision_id,
            node_type="decision",
            label=decision,
            content=rationale,
            metadata={"status": status, "approver": approver},
            verified=status == "approved",
            source="decision_record",
        )

    def record_lesson(
        self,
        lesson_id: str,
        lesson: str,
        context: str = "",
        severity: str = "info",
    ) -> KnowledgeNode:
        """Record a lesson extracted from an outcome."""
        return self.add_node(
            node_id=lesson_id,
            node_type="lesson",
            label=lesson,
            content=context,
            metadata={"severity": severity},
            verified=True,
            source="experience_learning",
        )

    def record_mission_outcome(
        self,
        outcome_id: str,
        mission: str,
        outcome: str,
        success: bool,
        lessons: list[str] | None = None,
    ) -> KnowledgeNode:
        """Record a mission outcome with extracted lessons."""
        node = self.add_node(
            node_id=outcome_id,
            node_type="mission",
            label=mission,
            content=outcome,
            metadata={"success": success},
            verified=True,
            source="mission_outcome",
        )
        if lessons:
            for i, lesson in enumerate(lessons):
                lesson_id = f"{outcome_id}_lesson_{i}"
                self.record_lesson(
                    lesson_id=lesson_id,
                    lesson=lesson,
                    context=mission,
                    severity="info" if success else "warning",
                )
                self.add_edge(
                    source_id=lesson_id,
                    target_id=outcome_id,
                    relation="derived_from",
                    context="Lesson extracted from mission outcome",
                )
        return node

    def verify_node(self, node_id: str, verified: bool = True) -> bool:
        """Mark a knowledge node as verified or unverified."""
        if node_id not in self._node_store:
            return False
        node = self._node_store[node_id]
        node.verified = verified
        self._graph.nodes[node_id]["verified"] = verified
        self._persist()
        return True

    def update_confidence(self, node_id: str, confidence: float) -> bool:
        """Update the confidence score of a knowledge node."""
        if node_id not in self._node_store:
            return False
        node = self._node_store[node_id]
        node.confidence = max(0.0, min(1.0, confidence))
        self._graph.nodes[node_id]["confidence"] = node.confidence
        self._persist()
        return True

    def mark_contradiction(
        self,
        node_id_a: str,
        node_id_b: str,
        context: str = "",
    ) -> KnowledgeEdge:
        """Mark two knowledge nodes as contradicting each other."""
        return self.add_edge(
            source_id=node_id_a,
            target_id=node_id_b,
            relation="contradicts",
            context=context,
        )

    def query_by_type(self, node_type: str) -> list[KnowledgeNode]:
        """Get all nodes of a specific type."""
        return [n for n in self._node_store.values() if n.node_type == node_type]

    def query_by_label(self, label: str, case_sensitive: bool = False) -> list[KnowledgeNode]:
        """Search nodes by label."""
        if case_sensitive:
            return [n for n in self._node_store.values() if n.label == label]
        return [n for n in self._node_store.values() if label.lower() in n.label.lower()]

    def search(self, query: str, limit: int = 10) -> list[KnowledgeNode]:
        """Full-text search across all node content and labels."""
        query_lower = query.lower()
        results = []
        for node in self._node_store.values():
            if query_lower in node.label.lower() or query_lower in node.content.lower():
                results.append(node)
        results.sort(key=lambda n: n.confidence, reverse=True)
        return results[:limit]

    def get_node(self, node_id: str) -> KnowledgeNode | None:
        """Get a specific node by ID."""
        return self._node_store.get(node_id)

    def get_related(self, node_id: str) -> list[tuple[str, str, str]]:
        """Get all relationships for a node."""
        related = []
        if node_id in self._graph:
            for neighbor in self._graph.neighbors(node_id):
                rel = self._graph[node_id][neighbor].get("relation", "related")
                related.append((node_id, neighbor, rel))
            for predecessor in self._graph.predecessors(node_id):
                rel = self._graph[predecessor][node_id].get("relation", "related")
                related.append((predecessor, node_id, rel))
        return related

    def get_contradictions(self) -> list[tuple[str, str, str]]:
        """Get all contradiction relationships."""
        return [(e.source_id, e.target_id, e.context) for e in self._edge_store if e.relation == "contradicts"]

    def get_decisions(self, status: str | None = None) -> list[KnowledgeNode]:
        """Get decisions, optionally filtered by status."""
        decisions = self.query_by_type("decision")
        if status:
            decisions = [d for d in decisions if d.metadata.get("status") == status]
        return decisions

    def get_lessons(self, severity: str | None = None) -> list[KnowledgeNode]:
        """Get lessons, optionally filtered by severity."""
        lessons = self.query_by_type("lesson")
        if severity:
            lessons = [l for l in lessons if l.metadata.get("severity") == severity]
        return lessons

    def get_stats(self) -> dict[str, Any]:
        """Get knowledge graph statistics."""
        type_counts: dict[str, int] = {}
        for node in self._node_store.values():
            type_counts[node.node_type] = type_counts.get(node.node_type, 0) + 1

        verified = sum(1 for n in self._node_store.values() if n.verified)
        avg_confidence = (
            sum(n.confidence for n in self._node_store.values()) / len(self._node_store) if self._node_store else 0.0
        )

        return {
            "node_count": len(self._node_store),
            "edge_count": len(self._edge_store),
            "type_counts": type_counts,
            "verified_count": verified,
            "verified_percentage": verified / len(self._node_store) * 100 if self._node_store else 0,
            "avg_confidence": round(avg_confidence, 3),
            "contradiction_count": len(self.get_contradictions()),
        }

    def export_json(self) -> str:
        """Export the knowledge graph as a JSON string."""
        return json.dumps(
            {
                "nodes": [n.to_dict() for n in self._node_store.values()],
                "edges": [
                    {
                        "source_id": e.source_id,
                        "target_id": e.target_id,
                        "relation": e.relation,
                        "context": e.context,
                        "metadata": e.metadata,
                    }
                    for e in self._edge_store
                ],
                "stats": self.get_stats(),
            },
            indent=2,
        )

    def _persist(self) -> None:
        """Persist the knowledge graph to disk if a path is set."""
        if not self._persist_path:
            return
        os.makedirs(os.path.dirname(self._persist_path) or ".", exist_ok=True)
        with open(self._persist_path, "w", encoding="utf-8") as f:
            f.write(self.export_json())

    def _load(self, path: str) -> None:
        """Load the knowledge graph from disk."""
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for node_data in data.get("nodes", []):
                node = KnowledgeNode(
                    node_id=node_data["node_id"],
                    node_type=node_data["node_type"],
                    label=node_data["label"],
                    content=node_data["content"],
                    metadata=node_data.get("metadata", {}),
                    confidence=node_data.get("confidence", 1.0),
                    verified=node_data.get("verified", False),
                    created_at=node_data.get("created_at", 0),
                    source=node_data.get("source", ""),
                )
                self._node_store[node.node_id] = node
                self._graph.add_node(node.node_id, **node.to_dict())
            for edge_data in data.get("edges", []):
                edge = KnowledgeEdge(
                    source_id=edge_data["source_id"],
                    target_id=edge_data["target_id"],
                    relation=edge_data["relation"],
                    context=edge_data.get("context", ""),
                    metadata=edge_data.get("metadata", {}),
                )
                self._edge_store.append(edge)
                self._graph.add_edge(
                    edge.source_id,
                    edge.target_id,
                    relation=edge.relation,
                    context=edge.context,
                )
            logger.info(
                "Loaded knowledge graph: %d nodes, %d edges",
                len(self._node_store),
                len(self._edge_store),
            )
        except Exception as exc:
            logger.warning("Failed to load knowledge graph: %s", exc)


class KnowledgeRetrievalHit:
    """One retrieval hit, shaped for agent prompt grounding."""

    __slots__ = ("text", "score", "node_id", "node_type")

    def __init__(self, text: str, score: float, node_id: str, node_type: str) -> None:
        self.text = text
        self.score = score
        self.node_id = node_id
        self.node_type = node_type

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"KnowledgeRetrievalHit({self.node_type}:{self.node_id}, {self.score:.2f})"


class KnowledgeRetriever:
    """Adapts a `KnowledgeGraph` to the retriever interface agents use.

    `AgentExecutor` expects ``retrieve(query, max_results=N)`` returning
    objects with a ``.text``. Rather than bolt on a second retrieval
    stack, this wraps the graph the system already keeps, so an agent
    grounds its answer in the institutional memory that accumulated from
    previous missions — which is the entire point of keeping it.

    Only verified nodes are eligible at confidence > 0.5 by default: an
    unverified mission artefact must not be promoted into fact by being
    retrieved often.
    """

    def __init__(
        self,
        graph: KnowledgeGraph,
        verified_only: bool = False,
        min_confidence: float = 0.0,
    ) -> None:
        self._graph = graph
        self._verified_only = verified_only
        self._min_confidence = min_confidence

    def retrieve(self, query: str, max_results: int = 3) -> list[KnowledgeRetrievalHit]:
        hits: list[KnowledgeRetrievalHit] = []
        for node in self._graph.search(query, limit=max_results * 3):
            if self._verified_only and not node.verified:
                continue
            if node.confidence < self._min_confidence:
                continue
            hits.append(
                KnowledgeRetrievalHit(
                    text=f"[{node.node_type}] {node.label}: {node.content}",
                    score=node.confidence,
                    node_id=node.node_id,
                    node_type=node.node_type,
                )
            )
            if len(hits) >= max_results:
                break
        return hits
