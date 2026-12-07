# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Release assurance adapter — the independent release gate as a
Red Team capability adapter.

This adapter exposes the independent release assurance engine as a
standard Red Team capability, so the release gate can be invoked
through the ToolBus with the same approval and audit pipeline as any
other Red Team operation.

All capabilities are at the **INTELLIGENCE** operating level: they
*assess* and *recommend*, they never *execute* anything. The
release gate is a decision-producing operation, not a state-changing
one.
"""

from __future__ import annotations

from typing import Any

from ai.redteam.capabilities import RedTeamAdapter, RedTeamAdapterSpec
from ai.redteam.intelligence import OperatingLevel
from ai.redteam.assurance import IndependentReleaseAssurance
from ai.redteam.adaptive import AdaptiveTestingEngine
from ai.redteam.detection import DetectionEngineeringEngine
from ai.redteam.learning import SecurityMemory


class ReleaseAssuranceAdapter(RedTeamAdapter):
    """Independent release assurance — the final gate before live trading.

    Exposes the release gate, adaptive test planning, and detection
    engineering assessment as standard Red Team capabilities. Every
    capability performs real work against the assurance engines.
    """

    def __init__(self) -> None:
        super().__init__(
            RedTeamAdapterSpec(
                adapter_id="redteam.release_assurance",
                version="1.0.0",
                title="Independent Release Assurance",
                division=20,
                division_name="Purple Team & Remediation Verification",
                level=OperatingLevel.INTELLIGENCE,
                capabilities=(
                    "run_release_gate",
                    "plan_adaptive_tests",
                    "assess_detection_coverage",
                    "recommend_detections",
                ),
                provenance="Internal deterministic release assurance logic with independent re-derivation from security memory, campaign ledger, and evidence chain.",
                license="AGPL-3.0",
            )
        )

    def _execute(self, operation: str, params: dict[str, Any]) -> dict[str, Any]:
        # Each adapter instance gets its own assurance layer
        if not hasattr(self, "_memory"):
            self._memory = SecurityMemory()
        if not hasattr(self, "_assurance"):
            self._assurance = IndependentReleaseAssurance(memory=self._memory)
        if not hasattr(self, "_adaptive"):
            self._adaptive = AdaptiveTestingEngine(memory=self._memory)
        if not hasattr(self, "_detection"):
            self._detection = DetectionEngineeringEngine(memory=self._memory)

        if operation == "run_release_gate":
            target = str(params.get("target", "capability_release"))
            decision = self._assurance.assess(target=target)
            return {
                "decision_id": decision.decision_id,
                "target": decision.target,
                "approved": decision.approved,
                "digest": decision.digest,
                "passed_gates": decision.passed_gates,
                "failed_gates": decision.failed_gates,
                "critical_failures": [{"gate": g.gate, "message": g.message} for g in decision.critical_failures],
                "gates": [
                    {
                        "gate": g.gate,
                        "passed": g.passed,
                        "severity": g.severity,
                        "message": g.message,
                    }
                    for g in decision.gates
                ],
                "note": "Independent release gate assessment. Approved=True only if all critical gates pass.",
            }

        if operation == "plan_adaptive_tests":
            max_candidates = int(params.get("max_candidates", 10))
            plan = self._adaptive.plan_next_tests(max_candidates=max_candidates)
            return {
                "plan_id": plan.plan_id,
                "rationale": plan.rationale,
                "total_candidates": len(plan.candidates),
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
                    }
                    for c in plan.candidates
                ],
                "note": "Adaptive test plan derived from security memory and risk state.",
            }

        if operation == "assess_detection_coverage":
            report = self._detection.assess()
            return {
                "report_id": report.report_id,
                "total_controls": report.total_controls,
                "covered_controls": report.covered_controls,
                "gap_controls": report.gap_controls,
                "coverage_ratio": round(report.coverage_ratio, 4),
                "controls": [
                    {
                        "control_id": c.control_id,
                        "effectiveness": round(c.effectiveness, 4),
                        "observations_count": c.observations_count,
                        "last_observed": c.last_observed,
                        "status": c.status,
                    }
                    for c in report.controls
                ],
                "note": "Detection coverage assessment across all known controls.",
            }

        if operation == "recommend_detections":
            gaps = self._detection.recommend_detections()
            return {
                "total_gaps": len(gaps),
                "gaps": [
                    {
                        "gap_id": g.gap_id,
                        "control_id": g.control_id,
                        "description": g.description,
                        "risk": g.risk,
                        "recommendation": g.recommendation,
                        "related_findings": g.related_findings,
                    }
                    for g in gaps
                ],
                "note": "Recommended detections to fill coverage gaps.",
            }

        raise ValueError(f"unknown operation {operation!r}")


__all__ = ["ReleaseAssuranceAdapter"]
