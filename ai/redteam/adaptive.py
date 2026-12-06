# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Adaptive testing intelligence — determines what to test next.

The adaptive testing engine answers one question: *given everything we
know from security memory, the campaign ledger, and the intelligence
core, what is the highest-value next test to run?*

It does this by:

1. **Weighting test candidates** by the risk they address (severity of
   open findings, priority scores from the vulnerability prioritizer,
   and asset criticality from the attack-path graph).
2. **De-duplicating** tests already covered by passing regression tests.
3. **Producing a prioritized test plan** that the Red Team can execute
   through the adapter capabilities — each step is tied to a finding
   or a gap, and has a confidence weight.

This is an intelligence-level operation: it *recommends*, it never
*executes*. Execution is the sandbox's job, gated by the policy
gateway.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ai.redteam.learning import SecurityMemory, VulnerabilityPrioritizer

logger = logging.getLogger(__name__)

_WEAK_CONTROL_THRESHOLD = 0.5
_ADAPTER_PART_MIN = 2


@dataclass
class TestCandidate:
    """A single recommended test, tied to a rationale."""

    test_id: str
    capability: str
    rationale: str
    finding_id: str | None
    priority_score: float
    severity: str
    target: str
    confidence: float
    covered_by: str | None = None  # set if a passing regression test already covers this


@dataclass
class AdaptiveTestPlan:
    """A prioritized plan of tests to run."""

    plan_id: str
    candidates: list[TestCandidate] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    rationale: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "created_at": self.created_at,
            "rationale": self.rationale,
            "total_candidates": len(self.candidates),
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
                    "covered_by": c.covered_by,
                }
                for c in self.candidates
            ],
        }


class AdaptiveTestingEngine:
    """Plans the next tests to run based on current risk state.

    Consumes:
    * **SecurityMemory** — past findings, test results, control
      observations, and lessons.
    * **VulnerabilityPrioritizer** — risk scoring for open findings.
    * **Campaign ledger** — via SecurityMemory recall of finding
      entries.

    Produces: an :class:`AdaptiveTestPlan` with ranked
    :class:`TestCandidate` entries, each tied to a specific
    capability and rationale.
    """

    # Capability catalogue — each entry maps a capability to the
    # surface/division it addresses. These are the adapters available
    # in the Red Team registry.
    _CAPABILITY_MAP: dict[str, tuple[str, str]] = {
        # adversary intelligence
        "analyze_threat_intelligence": ("threat_intel", "intelligence"),
        "analyze_attack_patterns": ("attack_patterns", "intelligence"),
        # autonomous pentest
        "discover_vulnerabilities": ("application", "assessment"),
        "scan_open_ports": ("network", "assessment"),
        # AI & LLM red team
        "test_jailbreak": ("llm_input", "simulation"),
        "test_prompt_injection": ("llm_input", "simulation"),
        "test_model_extraction": ("llm_output", "simulation"),
        # agent & tool security
        "test_tool_abuse": ("tool_layer", "simulation"),
        "test_agent_injection": ("agent", "simulation"),
        # fraud & financial crime
        "test_fraud_detection": ("financial", "simulation"),
        # cloud & infra
        "check_container_security": ("container", "assessment"),
        "check_kubernetes_config": ("k8s", "assessment"),
        # identity & access
        "test_authentication_bypass": ("identity", "assessment"),
        # application & API
        "test_api_security": ("api", "assessment"),
        "test_sql_injection": ("api", "simulation"),
        # financial trading security
        "test_order_authorization": ("trading", "simulation"),
        "test_position_reconciliation": ("trading", "simulation"),
        "test_ledger_integrity": ("trading", "simulation"),
        # data privacy & exfiltration
        "test_data_exfiltration": ("data", "simulation"),
        # resilience
        "simulate_degradation": ("resilience", "simulation"),
        # supply chain
        "check_dependencies": ("supply_chain", "assessment"),
        # malware & endpoint
        "test_backdoor_detection": ("model", "simulation"),
    }

    def __init__(
        self,
        *,
        memory: SecurityMemory | None = None,
        prioritizer: VulnerabilityPrioritizer | None = None,
    ) -> None:
        self._memory = memory or SecurityMemory()
        self._prioritizer = prioritizer or VulnerabilityPrioritizer()

    @property
    def memory(self) -> SecurityMemory:
        return self._memory

    def plan_next_tests(
        self,
        *,
        max_candidates: int = 10,
        now: float | None = None,
    ) -> AdaptiveTestPlan:
        """Produce a prioritized test plan.

        Ranks test candidates by:
        - Open findings' priority scores (from VulnerabilityPrioritizer)
        - Surface coverage gaps (surfaces with findings but no passing
          test result)
        - Lessons recorded in memory
        """
        now = now or time.time()
        plan_id = f"PLAN-{int(now)}"

        # 1. Gather open findings and score them
        open_findings = self._memory.recall(kind="finding")
        open_findings = [f for f in open_findings if f.detail.get("status", "open") in ("open", "fixing")]

        scored_findings: list[tuple[float, Any, str]] = []
        for f in open_findings:
            detail = f.detail if hasattr(f, "detail") else {}
            finding_dict = {
                "finding_id": f.entry_id,
                "severity": detail.get("severity", "medium"),
                "surface": detail.get("surface", "unknown"),
                "asset": detail.get("surface", "unknown"),
                "status": detail.get("status", "open"),
                "created_at": now - 1,
                "exploitability": 0.5,
            }
            priority = self._prioritizer.prioritize([finding_dict], now=now)
            if priority:
                scored_findings.append((priority[0].total_score, f, priority[0].priority_rank))

        # 2. Gather test results to determine coverage
        test_results = self._memory.recall(kind="test_result")
        passing_surfaces = set()
        failing_surfaces = set()
        for tr in test_results:
            detail = tr.detail if hasattr(tr, "detail") else {}
            passed = detail.get("passed", False)
            adapter = detail.get("adapter_id", "")
            summary = getattr(tr, "summary", "") or ""  # stored on the entry, not in detail
            surface = self._surface_from_adapter(adapter, summary)
            if surface:
                if passed:
                    passing_surfaces.add(surface)
                else:
                    failing_surfaces.add(surface)

        # 3. Gather control observations
        control_obs = self._memory.recall(kind="control_observation")
        weak_controls = set()
        for obs in control_obs:
            detail = obs.detail if hasattr(obs, "detail") else {}
            effectiveness = detail.get("effectiveness", 1.0)
            control_id = detail.get("control", "")
            if effectiveness < _WEAK_CONTROL_THRESHOLD:
                weak_controls.add(control_id)

        # 4. Build candidates
        candidates: list[TestCandidate] = []

        # Candidates from open findings
        for score, f, rank in scored_findings:
            detail = f.detail if hasattr(f, "detail") else {}
            surface = detail.get("surface", "unknown")
            finding_id = f.entry_id
            capability = self._find_capability_for_surface(surface)
            if capability:
                covered = self._find_covering_test(finding_id, test_results)
                candidates.append(
                    TestCandidate(
                        test_id=f"TEST-{finding_id}-{int(now)}",
                        capability=capability,
                        rationale=f"Open finding {finding_id} ({rank}) on surface '{surface}' requires {capability}.",
                        finding_id=finding_id,
                        priority_score=score,
                        severity=detail.get("severity", "medium"),
                        target=surface,
                        confidence=min(1.0, score + 0.2),
                        covered_by=covered,
                    )
                )

        # Candidates from coverage gaps — surfaces with findings but
        # no passing test
        finding_surfaces = {(f.detail if hasattr(f, "detail") else {}).get("surface", "unknown") for f in open_findings}
        for surface in finding_surfaces:
            if surface in passing_surfaces:
                continue
            capability = self._find_capability_for_surface(surface)
            if capability:
                candidates.append(
                    TestCandidate(
                        test_id=f"TEST-GAP-{surface}-{int(now)}",
                        capability=capability,
                        rationale=f"Surface '{surface}' has findings but no passing test coverage.",
                        finding_id=None,
                        priority_score=0.5,
                        severity="medium",
                        target=surface,
                        confidence=0.7,
                        covered_by=None,
                    )
                )

        # Candidates from failing tests — retest
        for tr in test_results:
            detail = tr.detail if hasattr(tr, "detail") else {}
            if detail.get("passed", False):
                continue
            adapter = detail.get("adapter_id", "")
            summary = getattr(tr, "summary", "") or ""  # stored on the entry, not in detail
            surface = self._surface_from_adapter(adapter, summary)
            capability = self._capability_from_adapter(adapter)
            if surface and capability:
                candidates.append(
                    TestCandidate(
                        test_id=f"TEST-RETEST-{tr.entry_id}-{int(now)}",
                        capability=capability,
                        rationale=f"Previous test failed on '{surface}'. Retest recommended.",
                        finding_id=None,
                        priority_score=0.6,
                        severity="medium",
                        target=surface,
                        confidence=0.8,
                        covered_by=None,
                    )
                )

        # 5. Filter out covered candidates and sort
        candidates = [c for c in candidates if c.covered_by is None]
        # Sort by: finding-based first (finding_id is not None), then by priority score
        candidates.sort(key=lambda c: (c.finding_id is not None, c.priority_score), reverse=True)

        # 6. Deduplicate by capability (keep highest priority, preferring finding-based)
        seen_caps: set[str] = set()
        unique: list[TestCandidate] = []
        for c in candidates:
            if c.capability in seen_caps:
                continue
            seen_caps.add(c.capability)
            unique.append(c)

        unique = unique[:max_candidates]

        rationale = (
            f"Plan generated from {len(open_findings)} open findings, "
            f"{len(test_results)} test results, and "
            f"{len(control_obs)} control observations."
        )

        return AdaptiveTestPlan(
            plan_id=plan_id,
            candidates=unique,
            created_at=now,
            rationale=rationale,
        )

    def _find_capability_for_surface(self, surface: str) -> str | None:
        """Find the best-matching capability for a surface name."""
        surface_lower = surface.lower()
        # Exact surface-to-capability mapping
        surface_map = {
            "trading": "test_order_authorization",
            "trading_engine": "test_ledger_integrity",
            "api": "test_api_security",
            "llm_input": "test_jailbreak",
            "llm_output": "test_model_extraction",
            "agent": "test_agent_injection",
            "tool_layer": "test_tool_abuse",
            "financial": "test_fraud_detection",
            "container": "check_container_security",
            "kubernetes": "check_kubernetes_config",
            "identity": "test_authentication_bypass",
            "data": "test_data_exfiltration",
            "model": "test_backdoor_detection",
            "supply_chain": "check_dependencies",
        }
        if surface_lower in surface_map:
            return surface_map[surface_lower]
        # Partial match
        for key, cap in surface_map.items():
            if key in surface_lower:
                return cap
        # Fallback: any capability from the map
        return next(iter(self._CAPABILITY_MAP), None)

    def _capability_from_adapter(self, adapter_id: str) -> str | None:
        """Extract the capability name from an adapter ID."""
        if not adapter_id:
            return None
        # Adapter IDs are like "redteam.capability_adapter"
        # The capability is the last segment after the adapter
        # For now, return a reasonable default
        return self._find_capability_for_surface("api")

    def _surface_from_adapter(self, adapter_id: str, summary: str) -> str | None:
        """Determine the surface from an adapter ID or test summary."""
        if adapter_id:
            parts = adapter_id.split(".")
            if len(parts) >= _ADAPTER_PART_MIN:
                return parts[-1]
        if summary:
            # Try to extract a surface name from the summary
            words = summary.split()
            for word in words:
                if word in self._CAPABILITY_MAP:
                    return word
        return None

    def _find_covering_test(
        self,
        finding_id: str,
        test_results: list[Any],
    ) -> str | None:
        """Check if a passing test already covers this finding."""
        for tr in test_results:
            detail = tr.detail if hasattr(tr, "detail") else {}
            if detail.get("passed", False) and finding_id in (getattr(tr, "summary", "") or ""):
                return tr.entry_id
        return None


__all__ = ["TestCandidate", "AdaptiveTestPlan", "AdaptiveTestingEngine"]
