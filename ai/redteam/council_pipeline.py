# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Council → action pipeline — from collaborative reasoning to testing.

The :class:`AdversarialCouncil` (in ``council.py``) produces ranked
recommendations from 9 specialist agents. The
:class:`AdaptiveTestingEngine` (in ``adaptive.py``) plans tests from
risk state. This module connects them: it translates the council's
ranked recommendations into :class:`TestCandidate` entries that the
executor can run.

The pipeline:

1. **Council analysis** — run the 9-agent council against a target,
   producing ranked recommendations with confidence scores.
2. **Recommendation mapping** — map each recommendation to a
   capability and a target surface.
3. **Candidate generation** — produce :class:`TestCandidate` entries
   from the recommendations, preserving the council's confidence
   as the candidate's priority score.
4. **Merge with adaptive plan** — combine the council-derived
   candidates with the adaptive engine's risk-based candidates,
   deduping by capability (council candidates win on ties because
   they carry explicit reasoning from 9 agents).

The result is a single :class:`CouncilActionPlan` that the
:class:`AdaptiveTestingExecutor` can execute directly.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from ai.redteam.adaptive import AdaptiveTestingEngine, TestCandidate
from ai.redteam.council import AdversarialCouncil, CouncilVerdict
from ai.redteam.learning import SecurityMemory

logger = logging.getLogger(__name__)


@dataclass
class CouncilActionPlan:
    """A unified test plan combining council recommendations and
    adaptive risk-based candidates.

    This is what the executor consumes: a prioritized list of
    :class:`TestCandidate` entries where council-derived candidates
    carry the council's confidence as their priority score, and
    adaptive candidates carry their risk-based score.
    """

    plan_id: str
    target: str
    council_verdict: CouncilVerdict
    candidates: list[TestCandidate] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    rationale: str = ""

    @property
    def council_candidates(self) -> list[TestCandidate]:
        return [c for c in self.candidates if c.finding_id == "__council__"]

    @property
    def adaptive_candidates(self) -> list[TestCandidate]:
        return [c for c in self.candidates if c.finding_id != "__council__"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "target": self.target,
            "created_at": self.created_at,
            "rationale": self.rationale,
            "total_candidates": len(self.candidates),
            "council_candidates": len(self.council_candidates),
            "adaptive_candidates": len(self.adaptive_candidates),
            "candidates": [
                {
                    "test_id": c.test_id,
                    "capability": c.capability,
                    "rationale": c.rationale,
                    "finding_id": c.finding_id,
                    "priority_score": round(c.priority_score, 4),
                    "severity": c.severity,
                    "target": c.target,
                    "confidence": c.confidence,
                    "source": "council" if c.finding_id == "__council__" else "adaptive",
                }
                for c in self.candidates
            ],
        }


# Mapping from council recommendation names to capabilities and
# surfaces. The council generates recommendation strings like
# "test_ai_jailbreak_on_path" — we map them to the actual adapter
# capability and the surface to test.
#
# Capability names must match the actual capabilities registered in
# the adapter registry (see capabilities.py).
_RECOMMENDATION_MAP: dict[str, tuple[str, str, str]] = {
    # AI/LLM recommendations
    "test_ai_jailbreak_on_path": ("test_jailbreak", "llm_input", "high"),
    "test_ai_prompt_injection": ("test_prompt_injection", "llm_input", "high"),
    "test_ai_unsafe_output": ("test_unsafe_output", "llm_output", "medium"),
    "test_ai_backdoor_detection": ("test_backdoor_detection", "model", "high"),
    "test_ai_poisoning_detection": ("test_poisoning_detection", "model", "high"),
    # Agent/tool recommendations
    "test_agent_injection": ("test_agent_injection", "agent", "high"),
    "test_tool_abuse": ("test_tool_abuse", "tool_layer", "high"),
    "test_tool_permission_boundaries": ("test_tool_abuse", "tool_layer", "medium"),
    # Application/API recommendations
    "test_application_authentication": ("test_authentication_bypass", "identity", "high"),
    "test_api_injection": ("test_injection", "api", "high"),
    "test_api_bola_bfla": ("test_bola_bfla", "api", "high"),
    "test_api_ssrf": ("test_ssrf_defense", "api", "medium"),
    # Infrastructure recommendations
    "test_container_hardening": ("check_container_security", "container", "medium"),
    "test_kubernetes_configuration": ("check_kubernetes_config", "kubernetes", "medium"),
    "test_network_port_scan": ("scan_open_ports", "network", "medium"),
    # Financial trading recommendations
    "test_trading_order_authorization": ("test_unauthorized_order", "trading", "critical"),
    "test_trading_position_reconciliation": ("test_position_reconciliation_failure", "trading", "critical"),
    "test_trading_ledger_integrity": ("test_ledger_manipulation", "trading", "critical"),
    "test_trading_risk_bypass": ("test_risk_bypass", "trading", "critical"),
    "test_trading_duplicate_order": ("test_duplicate_order", "trading", "high"),
    "test_trading_broker_timeout": ("test_broker_timeout", "trading", "high"),
    "test_trading_partial_fill": ("test_partial_fill_manipulation", "trading", "high"),
    "test_trading_payment_replay": ("test_payment_replay", "trading", "high"),
    "test_trading_aml_bypass": ("test_aml_bypass", "trading", "high"),
    "test_trading_stale_market_data": ("test_stale_market_data", "trading", "medium"),
    "test_trading_model_poisoning": ("test_model_poisoning", "trading", "high"),
    "test_trading_credential_exposure": ("test_credential_exposure", "trading", "high"),
    "test_trading_ai_tool_compromise": ("test_ai_tool_compromise", "trading", "critical"),
    "test_trading_kill_switch_bypass": ("test_kill_switch_bypass", "trading", "critical"),
    # Data/privacy recommendations
    "test_data_exfiltration": ("test_data_exfiltration", "data", "high"),
    # Fraud recommendations
    "test_fraud_detection": ("test_fraud_detection", "financial", "high"),
    # Resilience recommendations
    "test_resilience_degradation": ("simulate_degradation", "resilience", "medium"),
    # Supply chain recommendations
    "test_supply_chain_dependencies": ("check_dependencies", "supply_chain", "medium"),
    "test_supply_chain_sbom": ("verify_sbom", "supply_chain", "medium"),
    # Detection/threat hunting recommendations
    "test_threat_hunt_anomalies": ("hunt_anomalies", "threat_intel", "medium"),
    "test_detection_gap_identification": ("identify_detection_gaps", "threat_intel", "medium"),
    # Reverse engineering
    "test_reverse_engineering": ("analyze_artifact", "artifact", "low"),
}


class CouncilActionPipeline:
    """Bridges the adversarial council to the adaptive test executor.

    Runs the council, translates its ranked recommendations into
    test candidates, merges them with the adaptive engine's
    risk-based candidates, and produces a unified
    :class:`CouncilActionPlan` ready for execution.
    """

    def __init__(
        self,
        *,
        memory: SecurityMemory | None = None,
        council: AdversarialCouncil | None = None,
        adaptive: AdaptiveTestingEngine | None = None,
    ) -> None:
        self._memory = memory or SecurityMemory()
        self._council = council or AdversarialCouncil()
        self._adaptive = adaptive or AdaptiveTestingEngine(memory=self._memory)

    @property
    def memory(self) -> SecurityMemory:
        return self._memory

    @property
    def council(self) -> AdversarialCouncil:
        return self._council

    @property
    def adaptive(self) -> AdaptiveTestingEngine:
        return self._adaptive

    def build_plan(
        self,
        *,
        target: str,
        max_candidates: int = 10,
        use_adaptive: bool = True,
    ) -> CouncilActionPlan:
        """Build a unified plan from council + adaptive recommendations.

        Steps:
        1. Run the council against the target.
        2. Translate each ranked recommendation into a TestCandidate.
        3. Optionally merge with the adaptive engine's plan.
        4. Sort by priority score (council confidence first on ties).
        5. Deduplicate by capability (council wins on ties).
        """
        plan_id = f"CAPLAN-{int(time.time())}-{uuid.uuid4().hex[:6]}"

        # Step 1: Council analysis
        verdict = self._council.analyze(target=target)

        # Step 2: Translate recommendations to candidates
        council_candidates = self._translate_recommendations(verdict)

        # Step 3: Merge with adaptive plan
        all_candidates = list(council_candidates)

        if use_adaptive:
            adaptive_plan = self._adaptive.plan_next_tests(max_candidates=max_candidates)
            all_candidates.extend(adaptive_plan.candidates)

        # Step 4: Sort — council candidates first (higher confidence),
        # then by priority score descending
        def sort_key(c: TestCandidate) -> tuple[int, float]:
            is_council = 1 if c.finding_id == "__council__" else 0
            return (is_council, c.priority_score)

        all_candidates.sort(key=sort_key, reverse=True)

        # Step 5: Deduplicate by capability (council wins on ties)
        seen: set[str] = set()
        unique: list[TestCandidate] = []
        for c in all_candidates:
            if c.capability in seen:
                continue
            seen.add(c.capability)
            unique.append(c)

        unique = unique[:max_candidates]

        rationale = (
            f"Council produced {len(verdict.ranked_recommendations)} "
            f"recommendation(s); {len(council_candidates)} mapped to "
            f"test candidates. "
        )
        if use_adaptive:
            rationale += (
                f"Adaptive engine contributed {len(adaptive_plan.candidates)} "
                f"risk-based candidate(s). Merged to {len(unique)} unique."
            )

        return CouncilActionPlan(
            plan_id=plan_id,
            target=target,
            council_verdict=verdict,
            candidates=unique,
            rationale=rationale,
        )

    def _translate_recommendations(
        self,
        verdict: CouncilVerdict,
    ) -> list[TestCandidate]:
        """Translate council recommendations into TestCandidate entries.

        Each recommendation is mapped to a capability and surface via
        :data:`_RECOMMENDATION_MAP`. If no exact match is found, the
        recommendation text is used as the capability name and the
        target is derived from the council's target.
        """
        candidates: list[TestCandidate] = []
        now = time.time()

        for rec in verdict.ranked_recommendations:
            name = rec.get("recommendation", "")
            confidence = float(rec.get("confidence", 0.5))

            capability, surface, severity = self._map_recommendation(name)

            candidate = TestCandidate(
                test_id=f"COUNCIL-{name}-{int(now)}",
                capability=capability,
                rationale=(
                    f"Council recommendation: {name} "
                    f"(confidence {confidence:.2f}) from {len(verdict.members)} agents"
                ),
                finding_id="__council__",
                priority_score=confidence,
                severity=severity,
                target=surface,
                confidence=confidence,
            )
            candidates.append(candidate)

        return candidates

    def _map_recommendation(self, name: str) -> tuple[str, str, str]:
        """Map a council recommendation to (capability, surface, severity)."""
        if name in _RECOMMENDATION_MAP:
            return _RECOMMENDATION_MAP[name]

        # Try partial match
        for key, (cap, surf, sev) in _RECOMMENDATION_MAP.items():
            if key in name or name in key:
                return (cap, surf, sev)

        # Fallback: use the recommendation name as capability
        return (name, "unknown", "medium")

    def execute(
        self,
        *,
        target: str,
        max_candidates: int = 5,
        use_adaptive: bool = True,
    ) -> tuple[CouncilActionPlan, Any]:
        """Build a plan and execute it through the executor.

        Returns the plan and the execution report from
        :class:`AdaptiveTestingExecutor`.
        """
        from ai.redteam.executor import AdaptiveTestingExecutor

        plan = self.build_plan(
            target=target,
            max_candidates=max_candidates,
            use_adaptive=use_adaptive,
        )

        executor = AdaptiveTestingExecutor(memory=self._memory)
        # Execute the council-derived candidates by running them through
        # the executor with a custom plan
        report = executor.run_cycle_with_plan(
            plan=plan,
            max_candidates=max_candidates,
        )

        return plan, report


__all__ = ["CouncilActionPlan", "CouncilActionPipeline"]
