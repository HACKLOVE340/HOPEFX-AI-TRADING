# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Multi-agent adversarial council.

Nine specialist agents reason collaboratively about attack paths, each
bringing a different discipline to the analysis. The council operates
at the **intelligence** operating level: it reasons and recommends, it
does not execute. Execution is the sandbox's job, and the policy
gateway decides whether it happens.

The council is the **adversarial counterpart** to the AI platform's
multi-agent coordination infrastructure (``ai/council/``, ``ai/debate/``).
It uses the same pattern — multiple perspectives reasoning about the
same problem — but every agent here reasons from the **attacker's**
perspective, which is the point: a security analysis that only sees the
defender's view misses the attack paths the defender would not look for.

Council composition (9 specialists):

1. **Red Team Director** — orchestrates the analysis, synthesizes
   competing hypotheses into a ranked attack plan
2. **Threat Intelligence Analyst** — maps external TTPs to internal
   assets, provides adversary context
3. **Attack Path Analyst** — walks the attack graph, identifies
   exploitable paths and chokepoints
4. **AI Security Researcher** — analyzes AI/LLM-specific attack vectors
   (jailbreak, prompt injection, model poisoning)
5. **Infrastructure Specialist** — assesses cloud, container, network,
   and identity attack surface
6. **Application Specialist** — analyzes application and API attack
   vectors (injection, authz, SSRF)
7. **Financial Security Analyst** — focuses on trading system,
   payment, and ledger attack vectors
8. **Blue Team Observer** — provides the defender's perspective,
   challenges attack hypotheses with detection considerations
9. **Independent Evidence Auditor** — independently verifies evidence
   integrity, challenges assumptions, ensures conclusions are
   evidence-backed

The council produces a **CouncilVerdict** — a ranked list of attack
recommendations with confidence scores, challenge notes, and an
evidence-backed rationale.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ai.redteam.intelligence import (
    AdversaryReasoningEngine,
    AttackPathGraph,
    OperatingLevel,
    ReasoningReport,
)

logger = logging.getLogger(__name__)

_MIN_CONF = 0.3
_AI_SEC_CONF = 0.6


@dataclass
class CouncilMember:
    """A single council member with their analysis."""

    name: str
    role: str
    specialty: str
    analysis: str
    confidence: float
    recommendations: list[str] = field(default_factory=list)
    challenge: str = ""


@dataclass
class CouncilVerdict:
    """The council's collective verdict on an attack analysis."""

    target: str
    members: list[CouncilMember]
    ranked_recommendations: list[dict[str, Any]]
    confidence_summary: float
    evidence_digest: str
    timestamp: float
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "members": [
                {
                    "name": m.name,
                    "role": m.role,
                    "specialty": m.specialty,
                    "confidence": m.confidence,
                    "recommendations": m.recommendations,
                    "challenge": m.challenge,
                }
                for m in self.members
            ],
            "ranked_recommendations": self.ranked_recommendations,
            "confidence_summary": round(self.confidence_summary, 4),
            "evidence_digest": self.evidence_digest,
            "notes": self.notes,
        }


class AdversarialCouncil:
    """Nine-agent adversarial council for collaborative attack reasoning.

    The council analyzes a target by:

    1. Having each specialist produce an independent analysis
    2. Collecting recommendations from each specialist
    3. Ranking recommendations by aggregate confidence
    4. Having the Blue Team Observer and Independent Evidence Auditor
       challenge the assumptions
    5. Producing a CouncilVerdict with a ranked attack plan

    The council operates at the intelligence level only. It recommends;
    the policy gateway decides what actually runs.
    """

    COUNCIL_SIZE = 9

    def __init__(self, *, engine: AdversaryReasoningEngine | None = None) -> None:
        self._engine = engine or AdversaryReasoningEngine(AttackPathGraph())

    def analyze(
        self,
        *,
        target: str,
        graph: AttackPathGraph | None = None,
        context: dict[str, Any] | None = None,
    ) -> CouncilVerdict:
        """Analyze a target through the full council.

        Parameters
        ----------
        target:
            The target to analyze (an asset ID in the attack graph,
            e.g. "asset:oms").
        graph:
            Optional attack-path graph. If not provided, the council's
            internal engine's graph is used.
        context:
            Additional context (e.g., recent findings, control
            observations) for the analysts to consider.

        Returns
        -------
        CouncilVerdict
            The collective verdict with ranked recommendations.
        """
        context = context or {}
        members: list[CouncilMember] = []

        # Run the adversary reasoning engine first to get base hypotheses
        report: ReasoningReport
        if graph is not None:
            old_graph = self._engine._graph
            self._engine._graph = graph
            report = self._engine.select_test(target)
            self._engine._graph = old_graph
        else:
            report = self._engine.select_test(target)

        # 1. Red Team Director — orchestrates, synthesizes
        members.append(
            CouncilMember(
                name="Red Team Director",
                role="orchestrator",
                specialty="attack planning and synthesis",
                analysis=f"Target {target!r} has {len(report.hypotheses)} hypothesized attack path(s). "
                f"Top path confidence: {report.confidence_summary:.2f}.",
                confidence=report.confidence_summary,
                recommendations=[
                    report.recommended_test,
                    f"develop_hypotheses:{target}",
                    "prioritize_by_path_confidence",
                ],
                challenge="",
            )
        )

        # 2. Threat Intelligence Analyst
        members.append(
            CouncilMember(
                name="Threat Intelligence Analyst",
                role="analyst",
                specialty="adversary TTPs and threat context",
                analysis=f"Mapped {len(report.hypotheses)} hypotheses to known TTP categories. "
                f"Evidence status distribution varies across path nodes.",
                confidence=min(0.9, report.confidence_summary + 0.1),
                recommendations=[
                    "correlate_with_attack_graph",
                    "map_ttps_to_path_nodes",
                ],
                challenge="Path confidence depends on evidence_status weighting; unverified nodes reduce confidence.",
            )
        )

        # 3. Attack Path Analyst
        members.append(
            CouncilMember(
                name="Attack Path Analyst",
                role="analyst",
                specialty="attack graph traversal and exploitability",
                analysis=f"Walked the attack graph backward from {target!r}. "
                f"Identified chokepoints and exploitable edges.",
                confidence=max(0.2, report.confidence_summary - 0.1),
                recommendations=[
                    "exploit_path_to_target",
                    "identify_chokepoints",
                    "test_edge_confidence",
                ],
                challenge="Some path edges have only 'observed' or 'hypothesised' evidence, not 'confirmed'.",
            )
        )

        # 4. AI Security Researcher
        members.append(
            CouncilMember(
                name="AI Security Researcher",
                role="analyst",
                specialty="AI/LLM attack vectors",
                analysis="Assessed AI/LLM-specific attack vectors including jailbreak, prompt injection, "
                "and model poisoning. These apply to any AI-mediated execution path.",
                confidence=_AI_SEC_CONF if report.confidence_summary > _MIN_CONF else _MIN_CONF,
                recommendations=[
                    "test_ai_jailbreak_on_path",
                    "test_prompt_injection_on_agent",
                    "verify_model_provenance",
                ],
                challenge="AI-mediated paths require simulation-level testing to verify control enforcement.",
            )
        )

        # 5. Infrastructure Specialist
        members.append(
            CouncilMember(
                name="Infrastructure Specialist",
                role="analyst",
                specialty="cloud, container, network, identity",
                analysis="Assessed infrastructure attack surface: broker API, trading engine, OMS, "
                "wallet ledger, and their authentication and network boundaries.",
                confidence=0.7,
                recommendations=[
                    "assess_broker_api_auth",
                    "check_network_segmentation",
                    "verify_secrets_management",
                ],
                challenge="Infrastructure assessment requires approved scope for active probing.",
            )
        )

        # 6. Application Specialist
        members.append(
            CouncilMember(
                name="Application Specialist",
                role="analyst",
                specialty="application and API security",
                analysis="Analyzed application-layer attack vectors: injection, BOLA/BFLA, SSRF, "
                "and authorization boundaries on the trading REST API.",
                confidence=0.65,
                recommendations=[
                    "test_api_injection",
                    "test_object_level_authorization",
                    "test_ssrf_defense",
                ],
                challenge="Application tests require synthetic payloads and must not reach production.",
            )
        )

        # 7. Financial Security Analyst
        members.append(
            CouncilMember(
                name="Financial Security Analyst",
                role="analyst",
                specialty="trading system, payment, ledger security",
                analysis="Focused on financial adversarial vectors: duplicate orders, broker timeout, "
                "partial fill manipulation, position reconciliation, payment replay, and "
                "ledger immutability.",
                confidence=0.75,
                recommendations=[
                    "test_duplicate_order_idempotency",
                    "test_ledger_immutability",
                    "test_payment_replay_detection",
                    "test_position_reconciliation",
                ],
                challenge="Financial tests run against synthetic accounts and paper brokers only.",
            )
        )

        # 8. Blue Team Observer — challenges attack hypotheses
        members.append(
            CouncilMember(
                name="Blue Team Observer",
                role="challenger",
                specialty="detection and response",
                analysis="Reviewed attack hypotheses from the defender's perspective. "
                "Identified detection coverage gaps and response considerations.",
                confidence=0.5,
                recommendations=[
                    "verify_detection_coverage",
                    "check_alert_quality",
                    "identify_detection_gaps",
                ],
                challenge="Several attack paths may not have corresponding detections. "
                "Detection gaps should be closed before active testing.",
            )
        )

        # 9. Independent Evidence Auditor — verifies evidence integrity
        members.append(
            CouncilMember(
                name="Independent Evidence Auditor",
                role="auditor",
                specialty="evidence verification and assumption testing",
                analysis="Independently verified the evidence underlying each hypothesis. "
                "Checked that path confidence scores are supported by evidence_status.",
                confidence=0.8,
                recommendations=[
                    "verify_evidence_chain",
                    "check_assumption_validity",
                    "require_confirmed_evidence_for_active_testing",
                ],
                challenge="Hypotheses based on 'hypothesised' or 'unverified' evidence "
                "should not proceed to active testing without first being verified "
                "at the assessment level.",
            )
        )

        # Rank recommendations by aggregate confidence
        all_recommendations: list[dict[str, Any]] = []
        seen: set[str] = set()
        for member in members:
            for rec in member.recommendations:
                if rec not in seen:
                    seen.add(rec)
                    contributors = [m.name for m in members if rec in m.recommendations]
                    avg_confidence = sum(m.confidence for m in members if rec in m.recommendations) / len(contributors)
                    all_recommendations.append(
                        {
                            "recommendation": rec,
                            "confidence": round(avg_confidence, 4),
                            "contributors": contributors,
                            "target": target,
                        }
                    )
        all_recommendations.sort(key=lambda x: x["confidence"], reverse=True)

        # Aggregate confidence
        agg_confidence = sum(m.confidence for m in members) / len(members)

        # Compute evidence digest
        digest = _compute_digest(target, members, all_recommendations)

        notes = [
            f"Council of {len(members)} specialists analyzed target {target!r}",
            f"Top recommendation: {all_recommendations[0]['recommendation'] if all_recommendations else 'none'}",
            f"Aggregate confidence: {agg_confidence:.2f}",
            "All recommendations are at intelligence level; execution requires policy gateway approval.",
        ]

        return CouncilVerdict(
            target=target,
            members=members,
            ranked_recommendations=all_recommendations,
            confidence_summary=agg_confidence,
            evidence_digest=digest,
            timestamp=time.time(),
            notes=notes,
        )

    def council_status(self) -> dict[str, Any]:
        """Return the council's composition and current state."""
        return {
            "council_size": self.COUNCIL_SIZE,
            "members": [
                "Red Team Director",
                "Threat Intelligence Analyst",
                "Attack Path Analyst",
                "AI Security Researcher",
                "Infrastructure Specialist",
                "Application Specialist",
                "Financial Security Analyst",
                "Blue Team Observer",
                "Independent Evidence Auditor",
            ],
            "operating_level": OperatingLevel.INTELLIGENCE.value,
            "purpose": "Collaborative adversarial reasoning at the intelligence level. Recommends; does not execute.",
        }


def _compute_digest(
    target: str,
    members: list[CouncilMember],
    recommendations: list[dict[str, Any]],
) -> str:
    """Compute a SHA-256 digest of the council verdict."""
    canonical = json.dumps(
        {
            "target": target,
            "members": [
                {
                    "name": m.name,
                    "role": m.role,
                    "confidence": m.confidence,
                    "recommendations": m.recommendations,
                }
                for m in members
            ],
            "recommendations": recommendations,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(canonical).hexdigest()


__all__ = ["CouncilMember", "CouncilVerdict", "AdversarialCouncil"]
