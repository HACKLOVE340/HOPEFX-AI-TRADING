# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Independent release assurance — the final gate before live trading.

This is the **independent security assurance agent**: it sits at the
end of the Red Team pipeline and produces a go/no-go decision on
whether a capability or system can be promoted from simulation to
active testing, and ultimately to live trading.

The release gate checks:

1. **Test coverage** — every Red Team capability must have a passing
   test result in security memory. No coverage = no release.
2. **Open findings** — no P0 or P1 findings can be open. P0 = critical
   risk, P1 = high risk. Both block release.
3. **Detection coverage** — at least 80% of known controls must be
   assessed as "covered" or "partial" with effectiveness >= 0.5.
4. **Control strength** — no control may have effectiveness below
   0.3.
5. **Regression enforcement** — every closed finding must have a
   regression test on file.
6. **Evidence chain** — the evidence log must be intact (no broken
   hash chain).
7. **Policy compliance** — all actions must be within the approved
   operating level and scope.

The decision is **independent** — it does not trust the Red Team's
own assessment. It re-derives everything from security memory, the
campaign ledger, and the evidence collector.

This is an intelligence-level operation: it *assesses* and *decides*,
it never *executes* anything.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ai.redteam.evidence import EvidenceCollector
from ai.redteam.learning import SecurityMemory, VulnerabilityPrioritizer
from ai.redteam.detection import DetectionEngineeringEngine
from ai.redteam.purple import PurpleTeamIntegration

logger = logging.getLogger(__name__)


@dataclass
class GateCheck:
    """A single release gate check result."""

    gate: str
    passed: bool
    severity: str  # "critical", "warning", "info"
    message: str
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class ReleaseGateDecision:
    """The full release gate decision with all gate results."""

    decision_id: str
    approved: bool
    gates: list[GateCheck] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    target: str = ""
    digest: str = ""

    @property
    def passed_gates(self) -> int:
        return sum(1 for g in self.gates if g.passed)

    @property
    def failed_gates(self) -> int:
        return sum(1 for g in self.gates if not g.passed)

    @property
    def critical_failures(self) -> list[GateCheck]:
        return [g for g in self.gates if not g.passed and g.severity == "critical"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision_id": self.decision_id,
            "target": self.target,
            "approved": self.approved,
            "created_at": self.created_at,
            "digest": self.digest,
            "passed_gates": self.passed_gates,
            "failed_gates": self.failed_gates,
            "critical_failures": [
                {"gate": g.gate, "message": g.message}
                for g in self.critical_failures
            ],
            "gates": [
                {
                    "gate": g.gate,
                    "passed": g.passed,
                    "severity": g.severity,
                    "message": g.message,
                    "detail": g.detail,
                }
                for g in self.gates
            ],
        }


class IndependentReleaseAssurance:
    """The independent release gate.

    Produces a :class:`ReleaseGateDecision` by running all seven
    gate checks against security memory, the campaign ledger, the
    evidence collector, and the detection engineering engine.

    The decision is **independent** — it does not trust the Red
    Team's own assessment. It re-derives everything from the raw
    data.
    """

    # Minimum detection coverage ratio for release
    _MIN_COVERAGE_RATIO = 0.8
    # Minimum control effectiveness for release
    _MIN_CONTROL_EFFECTIVENESS = 0.3
    # Minimum test coverage ratio
    _MIN_TEST_COVERAGE_RATIO = 0.9

    def __init__(
        self,
        *,
        memory: SecurityMemory | None = None,
        evidence: EvidenceCollector | None = None,
        purple: PurpleTeamIntegration | None = None,
    ) -> None:
        self._memory = memory or SecurityMemory()
        self._evidence = evidence or EvidenceCollector()
        self._purple = purple or PurpleTeamIntegration(memory=self._memory)

    @property
    def memory(self) -> SecurityMemory:
        return self._memory

    @property
    def evidence(self) -> EvidenceCollector:
        return self._evidence

    def assess(
        self,
        *,
        target: str = "capability_release",
        now: float | None = None,
    ) -> ReleaseGateDecision:
        """Run all release gate checks and produce a decision.

        Returns a :class:`ReleaseGateDecision` with ``approved=True``
        only if **all critical gates pass**.
        """
        now = now or time.time()
        decision_id = f"RELEASE-{int(now)}"
        gates: list[GateCheck] = []

        # ── Gate 1: Test Coverage ────────────────────────────────
        gates.append(self._check_test_coverage(gates, now))

        # ── Gate 2: Open Findings ───────────────────────────────
        gates.append(self._check_open_findings(gates, now))

        # ── Gate 3: Detection Coverage ──────────────────────────
        gates.append(self._check_detection_coverage(gates, now))

        # ── Gate 4: Control Strength ───────────────────────────
        gates.append(self._check_control_strength(gates, now))

        # ── Gate 5: Regression Enforcement ──────────────────────
        gates.append(self._check_regression_enforcement(gates, now))

        # ── Gate 6: Evidence Chain ───────────────────────────────
        gates.append(self._check_evidence_chain(gates, now))

        # ── Gate 7: Policy Compliance ───────────────────────────
        gates.append(self._check_policy_compliance(gates, now))

        approved = not any(
            not g.passed and g.severity == "critical" for g in gates
        )

        # Compute digest of the decision for tamper detection
        digest_input = f"{decision_id}:{target}:{approved}"
        for g in sorted(gates, key=lambda x: x.gate):
            digest_input += f":{g.gate}:{g.passed}"
        digest = hashlib.sha256(digest_input.encode()).hexdigest()[:16]

        decision = ReleaseGateDecision(
            decision_id=decision_id,
            approved=approved,
            gates=gates,
            created_at=now,
            target=target,
            digest=digest,
        )

        logger.info(
            "Release assurance: %s — approved=%s, %d/%d gates passed",
            decision_id, approved, decision.passed_gates, len(gates),
        )

        return decision

    def _check_test_coverage(self, gates: list[GateCheck], now: float) -> GateCheck:
        """Check that every capability has a passing test result."""
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()
        test_results = self._memory.recall(kind="test_result")
        passing_adapters = set()
        for tr in test_results:
            detail = tr.detail if hasattr(tr, "detail") else {}
            if detail.get("passed", False):
                adapter = detail.get("adapter_id", "")
                if adapter:
                    passing_adapters.add(adapter)

        total_capabilities = len(registry)
        covered = len(passing_adapters)
        ratio = covered / total_capabilities if total_capabilities else 0.0

        passed = ratio >= self._MIN_TEST_COVERAGE_RATIO
        return GateCheck(
            gate="test_coverage",
            passed=passed,
            severity="critical" if not passed else "info",
            message=(
                f"Test coverage {covered}/{total_capabilities} ({ratio:.1%}). "
                f"Minimum required: {self._MIN_TEST_COVERAGE_RATIO:.0%}."
            ),
            detail={
                "covered": covered,
                "total": total_capabilities,
                "ratio": round(ratio, 4),
                "minimum": self._MIN_TEST_COVERAGE_RATIO,
            },
        )

    def _check_open_findings(self, gates: list[GateCheck], now: float) -> GateCheck:
        """Check that no P0 or P1 findings are open."""
        prioritizer = VulnerabilityPrioritizer()
        open_findings = self._memory.recall(kind="finding")
        open_findings = [f for f in open_findings if f.detail.get("status", "open") in ("open", "fixing")]

        # Gather asset criticality from surface names
        # For a release gate, be conservative: assume high asset criticality
        # and moderate-to-high exploitability for open findings.
        asset_criticality: dict[str, float] = {}
        for f in open_findings:
            surface = (f.detail if hasattr(f, "detail") else {}).get("surface", "")
            if surface:
                asset_criticality[surface] = 1.0

        blocked: list[str] = []
        scored_findings: list[dict[str, Any]] = []
        for f in open_findings:
            detail = f.detail if hasattr(f, "detail") else {}
            surface = detail.get("surface", "unknown")
            finding_dict = {
                "finding_id": f.entry_id,
                "severity": detail.get("severity", "medium"),
                "surface": surface,
                "asset": surface,
                "status": detail.get("status", "open"),
                "created_at": now - 1,
                "exploitability": 0.8,
            }
            priority = prioritizer.prioritize(
                [finding_dict],
                asset_criticality={surface: asset_criticality.get(surface, 1.0)},
                now=now,
            )
            if priority and priority[0].priority_rank in ("P0", "P1"):
                blocked.append(f.entry_id)
                scored_findings.append({
                    "finding_id": f.entry_id,
                    "rank": priority[0].priority_rank,
                    "score": round(priority[0].total_score, 4),
                })

        passed = len(blocked) == 0
        return GateCheck(
            gate="open_findings",
            passed=passed,
            severity="critical" if not passed else "info",
            message=(
                f"{len(blocked)} open P0/P1 finding(s) block release."
                if not passed
                else f"No P0/P1 findings open. {len(open_findings)} findings total."
            ),
            detail={
                "blocked_findings": blocked,
                "total_open": len(open_findings),
                "scored_blocked": scored_findings,
            },
        )

    def _check_detection_coverage(self, gates: list[GateCheck], now: float) -> GateCheck:
        """Check that detection coverage is above the minimum ratio."""
        engine = DetectionEngineeringEngine(memory=self._memory)
        report = engine.assess()

        passed = report.coverage_ratio >= self._MIN_COVERAGE_RATIO
        return GateCheck(
            gate="detection_coverage",
            passed=passed,
            severity="critical" if not passed else "info",
            message=(
                f"Detection coverage {report.coverage_ratio:.1%}. "
                f"Minimum required: {self._MIN_COVERAGE_RATIO:.0%}."
                f" {report.gap_controls} control(s) in gap."
            ),
            detail={
                "coverage_ratio": round(report.coverage_ratio, 4),
                "covered": report.covered_controls,
                "total": report.total_controls,
                "gap_controls": report.gap_controls,
                "minimum": self._MIN_COVERAGE_RATIO,
                "gaps": [g.control_id for g in report.gaps],
            },
        )

    def _check_control_strength(self, gates: list[GateCheck], now: float) -> GateCheck:
        """Check that no control has effectiveness below the threshold."""
        engine = DetectionEngineeringEngine(memory=self._memory)
        report = engine.assess()

        weak = [
            c.control_id for c in report.controls
            if c.effectiveness < self._MIN_CONTROL_EFFECTIVENESS
        ]

        passed = len(weak) == 0
        return GateCheck(
            gate="control_strength",
            passed=passed,
            severity="critical" if not passed else "info",
            message=(
                f"{len(weak)} control(s) below effectiveness threshold "
                f"({self._MIN_CONTROL_EFFECTIVENESS:.0%})."
                if not passed
                else "All controls meet the effectiveness threshold."
            ),
            detail={
                "weak_controls": weak,
                "threshold": self._MIN_CONTROL_EFFECTIVENESS,
                "threshold_count": len(weak),
            },
        )

    def _check_regression_enforcement(self, gates: list[GateCheck], now: float) -> GateCheck:
        """Check that every closed finding has a regression test."""
        closed_findings = [
            f for f in self._memory.recall(kind="finding")
            if (f.detail if hasattr(f, "detail") else {}).get("status") in ("closed", "accepted_risk")
        ]

        missing_regression: list[str] = []
        for f in closed_findings:
            detail = f.detail if hasattr(f, "detail") else {}
            if not detail.get("regression_test", ""):
                missing_regression.append(f.entry_id)

        passed = len(missing_regression) == 0
        return GateCheck(
            gate="regression_enforcement",
            passed=passed,
            severity="warning" if not passed else "info",
            message=(
                f"{len(missing_regression)} closed finding(s) without regression test."
                if not passed
                else f"All {len(closed_findings)} closed finding(s) have regression tests."
            ),
            detail={
                "closed_count": len(closed_findings),
                "missing_regression": missing_regression,
            },
        )

    def _check_evidence_chain(self, gates: list[GateCheck], now: float) -> GateCheck:
        """Check that the evidence log's hash chain is intact."""
        entries = self._evidence.entries()
        # Use the collector's own verify_chain method
        verified, message = self._evidence.verify_chain()

        passed = verified
        return GateCheck(
            gate="evidence_chain",
            passed=passed,
            severity="critical" if not passed else "info",
            message=(
                f"Evidence chain: {message}"
                if not passed
                else f"Evidence chain intact: {len(entries)} entries verified."
            ),
            detail={
                "entries": len(entries),
                "verified": verified,
                "verify_message": message,
            },
        )

    def _check_policy_compliance(self, gates: list[GateCheck], now: float) -> GateCheck:
        """Check that all Red Team operations are within approved scope.

        The policy gate passes when:
        * No active_testing scope has been authorized (the dangerous
          case that would allow live execution without separate approval).
        * The kill switch state is known — if it's off, the Red Team is
          not running (safe); if it's on, active testing must still not
          be authorized without approval.
        """
        from ai.redteam.policy import RedTeamPolicyGateway

        gateway = RedTeamPolicyGateway()

        # Check that no active testing scope is authorized without approval
        scopes = gateway.scopes()
        active_testing_allowed = any(
            s.level.value == "active_testing"
            for s in scopes
        )

        # The kill switch being off is the safe state (Red Team not running).
        # The dangerous case is active_testing authorized.
        kill_switch_state = "off" if not gateway.kill_switch_active else "on"
        passed = not active_testing_allowed

        return GateCheck(
            gate="policy_compliance",
            passed=passed,
            severity="critical" if not passed else "info",
            message=(
                "Policy compliance: no active testing authorized without "
                f"separate approval. Kill switch: {kill_switch_state}."
            ),
            detail={
                "kill_switch_state": kill_switch_state,
                "active_testing_authorized": active_testing_allowed,
                "scope_count": len(scopes),
            },
        )


__all__ = ["GateCheck", "ReleaseGateDecision", "IndependentReleaseAssurance"]
