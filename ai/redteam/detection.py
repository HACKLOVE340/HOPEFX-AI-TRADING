# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Detection engineering intelligence — assesses coverage and gaps.

Detection engineering is the practice of designing, building, and
maintaining the telemetry and alerts that tell the Blue Team when
something adversarial is happening. This module provides the
intelligence layer: it analyzes what detections exist, how effective
they are, and where the gaps are.

The module consumes:

* **SecurityMemory** — control observations (recorded by control
  verification capabilities) and test results (which serve as
  evidence of detection effectiveness).
* **Campaign ledger** — open findings indicate detection gaps.

It produces:

* :class:`DetectionCoverageReport` — per-control coverage assessment.
* :class:`DetectionGap` — specific gaps with recommended detections.
* :class:`DetectionEngineeringEngine` — the engine that assesses and
  recommends.

This is an intelligence-level operation: it *recommends* detections,
it never *deploys* them.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from ai.redteam.learning import SecurityMemory

logger = logging.getLogger(__name__)

_COVERED_THRESHOLD = 0.8
_PARTIAL_THRESHOLD = 0.5


@dataclass
class DetectionCoverage:
    """Coverage assessment for a single control."""

    control_id: str
    effectiveness: float
    observations_count: int
    last_observed: str
    status: str  # "covered", "partial", "gap"


@dataclass
class DetectionGap:
    """A gap in detection coverage, with a recommended detection."""

    gap_id: str
    control_id: str
    description: str
    risk: str  # "high", "medium", "low"
    recommendation: str
    related_findings: list[str] = field(default_factory=list)


@dataclass
class DetectionCoverageReport:
    """Full assessment of detection coverage across all controls."""

    report_id: str
    controls: list[DetectionCoverage] = field(default_factory=list)
    gaps: list[DetectionGap] = field(default_factory=list)
    total_controls: int = 0
    covered_controls: int = 0
    gap_controls: int = 0

    @property
    def coverage_ratio(self) -> float:
        if self.total_controls == 0:
            return 0.0
        return self.covered_controls / self.total_controls

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_id": self.report_id,
            "total_controls": self.total_controls,
            "covered_controls": self.covered_controls,
            "gap_controls": self.gap_controls,
            "coverage_ratio": round(self.coverage_ratio, 4),
            "controls": [
                {
                    "control_id": c.control_id,
                    "effectiveness": round(c.effectiveness, 4),
                    "observations_count": c.observations_count,
                    "last_observed": c.last_observed,
                    "status": c.status,
                }
                for c in self.controls
            ],
            "gaps": [
                {
                    "gap_id": g.gap_id,
                    "control_id": g.control_id,
                    "description": g.description,
                    "risk": g.risk,
                    "recommendation": g.recommendation,
                    "related_findings": g.related_findings,
                }
                for g in self.gaps
            ],
        }


# Known controls in the HOPEFX platform — each is a detection or
# preventive control that the Red Team can assess.
_KNOWN_CONTROLS: dict[str, str] = {
    "risk_kernel": "Central risk-decision gate that authorizes or blocks all order and transaction paths.",
    "approval_gateway": "Durable approval system that binds authorization to specific parameter hashes.",
    "idempotency_guard": "Prevents duplicate order execution by tracking request idempotency keys.",
    "audit_trail": "Hash-chained audit trail that records every tool invocation and decision.",
    "sandbox_isolation": "Isolated execution environment for adversarial testing with resource limits.",
    "input_validation": "Input sanitization and schema validation on all tool entry points.",
    "monitoring_alerts": "Real-time alerting on anomalous trading patterns and system behavior.",
}


class DetectionEngineeringEngine:
    """Assess detection coverage and recommend gap-filling detections.

    The engine examines control observations in security memory to
    determine which controls are effective, which are weak, and where
    there are no observations at all (a coverage gap). It then
    recommends specific detections to fill each gap.
    """

    def __init__(self, *, memory: SecurityMemory | None = None) -> None:
        self._memory = memory or SecurityMemory()

    @property
    def memory(self) -> SecurityMemory:
        return self._memory

    def assess(self) -> DetectionCoverageReport:
        """Produce a full detection coverage assessment.

        Evaluates every known control based on observations in
        security memory:
        * Controls with effectiveness >= 0.8 and observations are
          **covered**.
        * Controls with effectiveness 0.5–0.8 or limited observations
          are **partial**.
        * Controls with no observations or effectiveness < 0.5 are
          **gaps**.
        """
        report_id = f"DETECTION-{id(self) & 0xFFFFFF:06x}"

        control_obs = self._memory.recall(kind="control_observation")

        # Aggregate observations per control
        control_data: dict[str, list[dict[str, Any]]] = {}
        for obs in control_obs:
            detail = obs.detail if hasattr(obs, "detail") else {}
            control_id = detail.get("control", "")
            control_data.setdefault(control_id, []).append(detail)

        # Findings for gap context
        findings = self._memory.recall(kind="finding")

        controls: list[DetectionCoverage] = []
        gaps: list[DetectionGap] = []
        covered = 0
        gap_count = 0

        for control_id, description in _KNOWN_CONTROLS.items():
            obs_list = control_data.get(control_id, [])
            if obs_list:
                avg_effectiveness = sum(o.get("effectiveness", 1.0) for o in obs_list) / len(obs_list)
                last_observed = obs_list[-1].get("observation", "")
                if avg_effectiveness >= _COVERED_THRESHOLD:
                    status = "covered"
                    covered += 1
                elif avg_effectiveness >= _PARTIAL_THRESHOLD:
                    status = "partial"
                else:
                    status = "gap"
                    gap_count += 1
                    gaps.append(
                        self._make_gap(
                            control_id,
                            description,
                            avg_effectiveness,
                            findings,
                        )
                    )
                controls.append(
                    DetectionCoverage(
                        control_id=control_id,
                        effectiveness=avg_effectiveness,
                        observations_count=len(obs_list),
                        last_observed=last_observed,
                        status=status,
                    )
                )
            else:
                # No observations at all — this is a coverage gap
                status = "gap"
                gap_count += 1
                gaps.append(
                    self._make_gap(
                        control_id,
                        description,
                        0.0,
                        findings,
                    )
                )
                controls.append(
                    DetectionCoverage(
                        control_id=control_id,
                        effectiveness=0.0,
                        observations_count=0,
                        last_observed="never",
                        status=status,
                    )
                )

        return DetectionCoverageReport(
            report_id=report_id,
            controls=controls,
            gaps=gaps,
            total_controls=len(_KNOWN_CONTROLS),
            covered_controls=covered,
            gap_controls=gap_count,
        )

    def recommend_detections(self) -> list[DetectionGap]:
        """Return only the recommended gap-filling detections."""
        return self.assess().gaps

    def _make_gap(
        self,
        control_id: str,
        description: str,
        effectiveness: float,
        findings: list[Any],
    ) -> DetectionGap:
        """Create a DetectionGap with a specific recommendation."""
        related: list[str] = []
        for f in findings:
            detail = f.detail if hasattr(f, "detail") else {}
            if control_id in detail.get("surface", "") or control_id in detail.get("technique", ""):
                related.append(f.entry_id)

        risk = "high" if effectiveness == 0.0 else "medium"

        recommendation = self._recommendation_for(control_id, description, effectiveness)

        return DetectionGap(
            gap_id=f"GAP-{control_id}",
            control_id=control_id,
            description=description,
            risk=risk,
            recommendation=recommendation,
            related_findings=related,
        )

    def _recommendation_for(self, control_id: str, description: str, effectiveness: float) -> str:
        """Generate a specific detection recommendation for a gap."""
        if effectiveness == 0.0:
            return (
                f"No observations recorded for control '{control_id}'. "
                f"Deploy telemetry and alerting for {description} "
                f"and run a control verification capability to validate coverage."
            )
        return (
            f"Control '{control_id}' has low effectiveness ({effectiveness:.2f}). "
            f"Strengthen {description} by tightening detection rules and "
            f"re-running control verification."
        )


__all__ = [
    "DetectionCoverage",
    "DetectionGap",
    "DetectionCoverageReport",
    "DetectionEngineeringEngine",
]
