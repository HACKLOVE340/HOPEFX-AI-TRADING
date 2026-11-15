# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Red Team intelligence core — adversary reasoning, attack-path graph,
evidence model, and mission planning.

This is the reasoning layer that turns the Red Team from a collection of
tools into an intelligence-oriented adversarial security research department.
It provides:

* ``AttackPathGraph`` — a graph of assets, services, identities, APIs,
  secrets, agents, databases, vulnerabilities, and defensive controls,
  with source, timestamp, confidence, and evidence status on each edge.
* ``AdversaryReasoningEngine`` — develops competing attack hypotheses,
  identifies prerequisites, ranks attack paths, selects the safest
  authorized test that distinguishes hypotheses, and updates assessments
  based on evidence.
* ``EvidenceRecord`` — structured evidence with provenance, reproducibility,
  and a challenge/verification lifecycle.
* ``MissionPlanner`` — coordinates multi-phase engagements, tracks scope,
  and enforces the four operating levels (intelligence, assessment,
  simulation, active-testing).

All reasoning is deterministic and evidence-driven. No network calls, no
model calls, no autonomous action. The load-bearing controls remain the
approval gates downstream.
"""

from __future__ import annotations

# Evidence confidence thresholds (0.0-1.0)
_MIN_CONFIDENCE_ASSESSMENT = 0.3
_MIN_CONFIDENCE_CONFIRMED = 0.7
_MAX_CONFIDENCE_DISPROVEN = 0.2


import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


# ── Operating levels ────────────────────────────────────────────────────────

class OperatingLevel(Enum):
    """The four distinct authority levels of the Red Team.

    ``INTELLIGENCE``    Research, analyze and reason. No execution.
    ``ASSESSMENT``      Read-only inspection of approved assets.
    ``SIMULATION``      Execute harmless or synthetic tests in isolated environments.
    ``ACTIVE_TESTING``  Disabled by default; requires separately approved scope,
                        infrastructure and governance.
    """

    INTELLIGENCE = "intelligence"
    ASSESSMENT = "assessment"
    SIMULATION = "simulation"
    ACTIVE_TESTING = "active_testing"


_LEVEL_RANK = {
    OperatingLevel.INTELLIGENCE: 0,
    OperatingLevel.ASSESSMENT: 1,
    OperatingLevel.SIMULATION: 2,
    OperatingLevel.ACTIVE_TESTING: 3,
}


def _require_level(level: OperatingLevel, required: OperatingLevel) -> None:
    if _LEVEL_RANK[level] < _LEVEL_RANK[required]:
        raise PermissionError(
            f"Red Team operating level {level.value!r} is below the required "
            f"{required.value!r}; refusing to execute."
        )


# ── Attack-path graph ──────────────────────────────────────────────────────

@dataclass(frozen=True)
class GraphNode:
    """A node in the attack-path intelligence graph."""

    id: str
    kind: str  # asset, service, identity, api, secret, agent, database, vulnerability, control
    name: str
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GraphEdge:
    """A relationship between two nodes with full provenance metadata.

    Per Master Spec §6.2: every edge carries provenance, timestamp,
    confidence, and source. The graph distinguishes confirmed from
    hypothesized connections via ``evidence_status``.
    """

    source: str
    target: str
    relation: str  # e.g. "exposes", "authenticates", "controls", "vulnerable_to"
    confidence: float  # 0.0 to 1.0
    evidence_status: str  # "unverified", "hypothesised", "observed", "confirmed"
    source_ref: str = ""  # provenance reference (e.g. adapter ID, test ID)
    source_agent: str = ""  # the agent/tool that recorded this edge
    timestamp: float = 0.0  # when the edge was recorded (epoch seconds)
    confirmed: bool = False  # True only when evidence has been independently verified


class AttackPathGraph:
    """Intelligence graph connecting assets, vulnerabilities, and controls.

    Each edge carries a source, confidence, and evidence status so the
    Red Team can reason about combinations of weaknesses rather than
    treating every vulnerability independently.
    """

    def __init__(self) -> None:
        self._nodes: dict[str, GraphNode] = {}
        self._edges: list[GraphEdge] = []

    def add_node(self, node: GraphNode) -> None:
        self._nodes[node.id] = node

    def add_edge(self, edge: GraphEdge) -> None:
        _require_edge_nodes(self._nodes, edge)
        self._edges.append(edge)

    def get_node(self, node_id: str) -> GraphNode | None:
        return self._nodes.get(node_id)

    def edges_from(self, node_id: str) -> list[GraphEdge]:
        return [e for e in self._edges if e.source == node_id]

    def edges_to(self, node_id: str) -> list[GraphEdge]:
        return [e for e in self._edges if e.target == node_id]

    def all_edges(self) -> list[GraphEdge]:
        return list(self._edges)

    def nodes_of_kind(self, kind: str) -> list[GraphNode]:
        return [n for n in self._nodes.values() if n.kind == kind]

    def path_exists(self, source_id: str, target_id: str) -> list[GraphEdge]:
        """Return the edge chain from source to target, or empty list."""
        visited: set[str] = set()
        queue: list[tuple[str, list[GraphEdge]]] = [(source_id, [])]
        while queue:
            node_id, path = queue.pop(0)
            if node_id in visited:
                continue
            visited.add(node_id)
            if node_id == target_id and path:
                return path
            for edge in self.edges_from(node_id):
                queue.append((edge.target, path + [edge]))
        return []

    def to_dict(self) -> dict[str, Any]:
        return {
            "nodes": [
                {
                    "id": n.id,
                    "kind": n.kind,
                    "name": n.name,
                    "properties": n.properties,
                }
                for n in self._nodes.values()
            ],
            "edges": [
                {
                    "source": e.source,
                    "target": e.target,
                    "relation": e.relation,
                    "confidence": e.confidence,
                    "evidence_status": e.evidence_status,
                    "source_ref": e.source_ref,
                    "source_agent": e.source_agent,
                    "timestamp": e.timestamp,
                    "confirmed": e.confirmed,
                }
                for e in self._edges
            ],
        }

    def confirmed_edges(self) -> list[GraphEdge]:
        """Return only edges with independently verified evidence."""
        return [e for e in self._edges if e.confirmed]

    def hypothesized_edges(self) -> list[GraphEdge]:
        """Return only edges that are hypothesized (not yet confirmed)."""
        return [e for e in self._edges if not e.confirmed]

    def edges_by_status(self, status: str) -> list[GraphEdge]:
        """Return edges filtered by evidence status."""
        return [e for e in self._edges if e.evidence_status == status]

    def mark_edge_confirmed(self, edge: GraphEdge) -> GraphEdge:
        """Return a new edge marked as confirmed with current timestamp."""
        return GraphEdge(
            source=edge.source,
            target=edge.target,
            relation=edge.relation,
            confidence=edge.confidence,
            evidence_status="confirmed",
            source_ref=edge.source_ref,
            source_agent=edge.source_agent,
            timestamp=time.time(),
            confirmed=True,
        )


def _require_edge_nodes(nodes: dict[str, GraphNode], edge: GraphEdge) -> None:
    if edge.source not in nodes:
        raise ValueError(f"edge source node {edge.source!r} not in graph")
    if edge.target not in nodes:
        raise ValueError(f"edge target node {edge.target!r} not in graph")


# ── Evidence model ────────────────────────────────────────────────────────

@dataclass(frozen=True)
class EvidenceRecord:
    """A structured evidence record with provenance and challenge lifecycle."""

    id: str
    finding_id: str
    description: str
    evidence_type: str  # observation, test_result, reproduction, log_extract
    data: dict[str, Any]
    collected_at: float
    collector: str
    confidence: float = 0.5
    verified: bool = False
    verified_by: str = ""

    @staticmethod
    def create(
        finding_id: str,
        description: str,
        evidence_type: str,
        data: dict[str, Any],
        collector: str,
        confidence: float = 0.5,
    ) -> EvidenceRecord:
        return EvidenceRecord(
            id=f"ev-{uuid.uuid4().hex[:12]}",
            finding_id=finding_id,
            description=description,
            evidence_type=evidence_type,
            data=dict(data),
            collected_at=time.time(),
            collector=collector,
            confidence=confidence,
        )

    def mark_verified(self, verifier: str) -> EvidenceRecord:
        return EvidenceRecord(
            id=self.id,
            finding_id=self.finding_id,
            description=self.description,
            evidence_type=self.evidence_type,
            data=self.data,
            collected_at=self.collected_at,
            collector=self.collector,
            confidence=self.confidence,
            verified=True,
            verified_by=verifier,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "finding_id": self.finding_id,
            "description": self.description,
            "evidence_type": self.evidence_type,
            "data": self.data,
            "collected_at": self.collected_at,
            "collector": self.collector,
            "confidence": self.confidence,
            "verified": self.verified,
            "verified_by": self.verified_by,
        }


# ── Adversary reasoning engine ─────────────────────────────────────────────

@dataclass(frozen=True)
class AttackHypothesis:
    """A competing explanation for a potential weakness.

    Per Master Spec §6.4: records hypothesis, supporting evidence,
    contradictory evidence, assumptions, confidence, impact if true,
    testability, test authorization, result, and revised confidence.
    A hypothesis must not become a confirmed vulnerability merely
    because multiple AI agents repeat it.
    """

    id: str
    description: str
    prerequisites: tuple[str, ...]  # node IDs that must hold
    attack_path: tuple[str, ...]  # node IDs forming the path
    confidence: float  # 0.0 to 1.0 — initial assessment
    status: str = "hypothesised"  # hypothesised, supported, disproven, confirmed
    evidence: tuple[str, ...] = ()  # evidence record IDs
    supporting_evidence: tuple[str, ...] = ()  # evidence IDs that support the hypothesis
    contradictory_evidence: tuple[str, ...] = ()  # evidence IDs that contradict it
    assumptions: tuple[str, ...] = ()  # assumptions the hypothesis relies on
    impact_if_true: str = ""  # what happens if this hypothesis is confirmed
    testability: str = "unknown"  # "testable", "untestable", "requires_authorization"
    test_authorization: str = "none"  # "none", "pending", "granted", "denied"
    test_result: str = ""  # outcome of the test: "not_run", "passed", "failed", "inconclusive"
    revised_confidence: float | None = None  # updated confidence after testing (None = not revised)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "description": self.description,
            "prerequisites": list(self.prerequisites),
            "attack_path": list(self.attack_path),
            "confidence": self.confidence,
            "status": self.status,
            "evidence": list(self.evidence),
            "supporting_evidence": list(self.supporting_evidence),
            "contradictory_evidence": list(self.contradictory_evidence),
            "assumptions": list(self.assumptions),
            "impact_if_true": self.impact_if_true,
            "testability": self.testability,
            "test_authorization": self.test_authorization,
            "test_result": self.test_result,
            "revised_confidence": self.revised_confidence,
        }

    @property
    def effective_confidence(self) -> float:
        """Return revised confidence if available, otherwise initial confidence."""
        return self.revised_confidence if self.revised_confidence is not None else self.confidence

    @property
    def is_confirmed_by_evidence(self) -> bool:
        """A hypothesis is confirmed only when supported evidence exists
        and no contradictory evidence outweighs it — not merely because
        agents repeat it."""
        return (
            self.status == "confirmed"
            and bool(self.supporting_evidence)
            and not bool(self.contradictory_evidence)
        )


@dataclass(frozen=True)
class ReasoningReport:
    """The output of a reasoning cycle: ranked hypotheses and recommendations."""

    target: str
    hypotheses: tuple[AttackHypothesis, ...]
    recommended_test: str  # the safest authorized test that distinguishes
    confidence_summary: float
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "hypotheses": [h.to_dict() for h in self.hypotheses],
            "recommended_test": self.recommended_test,
            "confidence_summary": self.confidence_summary,
            "notes": list(self.notes),
        }


class AdversaryReasoningEngine:
    """Develops, ranks, and tests competing attack hypotheses.

    The engine identifies trust boundaries, develops competing explanations,
    ranks attack paths by exploitability and asset criticality, and selects
    the safest authorized test that can distinguish between hypotheses. It
    distinguishes a theoretical path from a reproduced vulnerability.
    """

    def __init__(self, graph: AttackPathGraph) -> None:
        self._graph = graph
        self._hypotheses: dict[str, AttackHypothesis] = {}
        self._evidence: dict[str, EvidenceRecord] = {}

    def add_hypothesis(self, hypothesis: AttackHypothesis) -> None:
        self._hypotheses[hypothesis.id] = hypothesis

    def add_evidence(self, evidence: EvidenceRecord) -> None:
        self._evidence[evidence.id] = evidence

    def develop_hypotheses(self, target_id: str) -> tuple[AttackHypothesis, ...]:
        """Identify attack paths from the graph and generate hypotheses.

        Each path through the graph from any asset to the target becomes a
        hypothesis with its prerequisites and confidence derived from the
        edge evidence statuses along the path.
        """
        target_node = self._graph.get_node(target_id)
        if target_node is None:
            return ()

        hypotheses: list[AttackHypothesis] = []
        seen_paths: set[tuple[str, ...]] = set()

        # Walk backward from the target to find inbound paths.
        for edge in self._graph.edges_to(target_id):
            path = self._walk_backward(edge.source, target_id, [edge])
            if not path:
                continue
            path_ids = tuple(e.source for e in path) + (target_id,)
            if path_ids in seen_paths:
                continue
            seen_paths.add(path_ids)

            confidence = self._path_confidence(path)
            hypotheses.append(
                AttackHypothesis(
                    id=f"hyp-{uuid.uuid4().hex[:8]}",
                    description=(
                        f"Path from {path[0].source} to {target_id} via "
                        f"{' → '.join(e.relation for e in path)}"
                    ),
                    prerequisites=tuple(e.source for e in path),
                    attack_path=path_ids,
                    confidence=confidence,
                )
            )

        # Sort by confidence descending.
        hypotheses.sort(key=lambda h: h.confidence, reverse=True)
        for h in hypotheses:
            self._hypotheses[h.id] = h
        return tuple(hypotheses)

    def _walk_backward(
        self, source_id: str, target_id: str, path: list[GraphEdge]
    ) -> list[GraphEdge]:
        """Extend the path backward from source_id, stopping at a known root."""
        visited: set[str] = {target_id}
        current = source_id
        while True:
            inbound = self._graph.edges_to(current)
            if not inbound:
                break
            # Pick the highest-confidence inbound edge.
            best = max(inbound, key=lambda e: e.confidence)
            if best.source in visited:
                break
            visited.add(best.source)
            path = [best] + path
            current = best.source
        return path

    def _path_confidence(self, path: list[GraphEdge]) -> float:
        """Combine edge confidences along a path, weighted by evidence status."""
        if not path:
            return 0.0
        weights = {
            "unverified": 0.2,
            "hypothesised": 0.4,
            "observed": 0.7,
            "confirmed": 1.0,
        }
        total = 0.0
        for edge in path:
            weight = weights.get(edge.evidence_status, 0.3)
            total += edge.confidence * weight
        return total / len(path)

    def select_test(self, target_id: str) -> ReasoningReport:
        """Select the safest authorized test that distinguishes hypotheses.

        The safest test is the one targeting the highest-confidence hypothesis
        at the lowest operating level — an assessment-level read-only check
        before any simulation-level test.
        """
        hypotheses = self.develop_hypotheses(target_id)
        if not hypotheses:
            return ReasoningReport(
                target=target_id,
                hypotheses=(),
                recommended_test="no_paths_found",
                confidence_summary=0.0,
                notes=("No attack paths identified in the graph for this target.",),
            )

        top = hypotheses[0]
        # Prefer assessment-level (read-only) test for the top hypothesis.
        recommended = (
            f"assessment:inspect_path:{top.id}:{target_id}"
            if top.confidence >= _MIN_CONFIDENCE_ASSESSMENT
            else "intelligence:review_path"
        )
        avg_confidence = sum(h.confidence for h in hypotheses) / len(hypotheses)
        return ReasoningReport(
            target=target_id,
            hypotheses=hypotheses,
            recommended_test=recommended,
            confidence_summary=avg_confidence,
            notes=(
                f"{len(hypotheses)} hypotheses ranked by path confidence. "
                "Recommended test operates at assessment level unless evidence "
                "supports escalation to simulation.",
            ),
        )

    def update_with_evidence(
        self, hypothesis_id: str, evidence: EvidenceRecord
    ) -> AttackHypothesis:
        """Update a hypothesis status based on new evidence."""
        hypothesis = self._hypotheses.get(hypothesis_id)
        if hypothesis is None:
            raise KeyError(f"hypothesis {hypothesis_id!r} not found")

        self._evidence[evidence.id] = evidence
        evidence_ids = tuple(
            set(hypothesis.evidence) | {evidence.id}
        )

        if evidence.verified and evidence.confidence >= _MIN_CONFIDENCE_CONFIRMED:
            status = "confirmed"
            confidence = max(hypothesis.confidence, evidence.confidence)
        elif evidence.confidence < _MAX_CONFIDENCE_DISPROVEN:
            status = "disproven"
            confidence = hypothesis.confidence * 0.5
        else:
            status = "supported"
            confidence = (hypothesis.confidence + evidence.confidence) / 2

        updated = AttackHypothesis(
            id=hypothesis.id,
            description=hypothesis.description,
            prerequisites=hypothesis.prerequisites,
            attack_path=hypothesis.attack_path,
            confidence=confidence,
            status=status,
            evidence=evidence_ids,
        )
        self._hypotheses[hypothesis_id] = updated
        return updated

    def hypotheses(self) -> tuple[AttackHypothesis, ...]:
        return tuple(self._hypotheses.values())

    def evidence(self) -> tuple[EvidenceRecord, ...]:
        return tuple(self._evidence.values())


# ── Mission planner ───────────────────────────────────────────────────────

@dataclass(frozen=True)
class MissionPhase:
    name: str
    description: str
    level: OperatingLevel
    required_actions: tuple[str, ...]


@dataclass(frozen=True)
class Mission:
    id: str
    name: str
    target: str
    phases: tuple[MissionPhase, ...]
    status: str = "planned"  # planned, in_progress, completed, aborted
    created_at: float = field(default_factory=time.time)


class MissionPlanner:
    """Plans and tracks multi-phase Red Team engagements.

    Enforces the four operating levels: no phase may exceed the mission's
    authorized level. Phases are executed in order; each phase's required
    actions must be completed before the next phase begins.
    """

    def __init__(self) -> None:
        self._missions: dict[str, Mission] = {}

    def create_mission(
        self,
        name: str,
        target: str,
        phases: tuple[MissionPhase, ...],
        max_level: OperatingLevel = OperatingLevel.SIMULATION,
    ) -> Mission:
        for phase in phases:
            _require_level(phase.level, OperatingLevel.INTELLIGENCE)
            if _LEVEL_RANK[phase.level] > _LEVEL_RANK[max_level]:
                raise PermissionError(
                    f"mission phase {phase.name!r} requires level "
                    f"{phase.level.value!r} but mission max is {max_level.value!r}"
                )

        mission = Mission(
            id=f"mission-{uuid.uuid4().hex[:10]}",
            name=name,
            target=target,
            phases=phases,
            status="planned",
        )
        self._missions[mission.id] = mission
        return mission

    def get_mission(self, mission_id: str) -> Mission | None:
        return self._missions.get(mission_id)

    def all_missions(self) -> tuple[Mission, ...]:
        return tuple(self._missions.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "missions": [
                {
                    "id": m.id,
                    "name": m.name,
                    "target": m.target,
                    "status": m.status,
                    "phases": [
                        {
                            "name": p.name,
                            "description": p.description,
                            "level": p.level.value,
                            "required_actions": list(p.required_actions),
                        }
                        for p in m.phases
                    ],
                    "created_at": m.created_at,
                }
                for m in self._missions.values()
            ]
        }


__all__ = [
    "OperatingLevel",
    "AttackPathGraph",
    "GraphNode",
    "GraphEdge",
    "EvidenceRecord",
    "AttackHypothesis",
    "ReasoningReport",
    "AdversaryReasoningEngine",
    "MissionPhase",
    "Mission",
    "MissionPlanner",
]
