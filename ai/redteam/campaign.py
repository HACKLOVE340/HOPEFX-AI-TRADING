# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Red-team campaign ledger (crosswalk 3.9.10, Master Spec §11).

Records findings from human red-teamers with the full §11 finding schema:
Finding ID, Title, Description, Affected asset, Affected environment,
Asset owner, Vulnerability class, Threat scenario, Preconditions,
Reproduction steps, Evidence, Confidence, Severity, Business impact,
Financial impact, Data sensitivity, Exposure, Exploitability, Existing
mitigations, Related controls, Related attack techniques, Recommended
remediation, Compensating controls, Assigned owner, Target date, Status,
Approval requirements, Verification method, Regression test reference,
Closure evidence.

Append-only history. A finding can be CLOSED only by someone other than
its reporter, naming the regression test that now fails on the pre-fix
behaviour; ``accepted_risk`` needs an owner rationale. High-risk findings
must not be closed based only on a code change or a developer statement.
In memory; no production caller. It records; it attacks nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

SEVERITIES = ("low", "medium", "high", "critical")
STATUSES = ("open", "fixing", "closed", "accepted_risk")
CONFIDENCE_LEVELS = ("low", "medium", "high", "confirmed")
DATA_SENSITIVITY_LEVELS = ("none", "internal", "confidential", "restricted")


class CampaignError(ValueError):
    pass


@dataclass
class Finding:
    """A complete §11 finding record with all required fields."""

    # ── Identity ──────────────────────────────────────────────────────
    finding_id: str
    title: str
    description: str = ""

    # ── Asset and environment ─────────────────────────────────────────
    surface: str = ""  # Affected asset
    affected_environment: str = ""  # Affected environment
    asset_owner: str = ""  # Asset owner

    # ── Vulnerability classification ─────────────────────────────────
    vulnerability_class: str = ""  # Vulnerability class
    threat_scenario: str = ""  # Threat scenario
    technique: str = ""  # Related attack technique (legacy field)
    preconditions: str = ""
    reproducer: str = ""  # Reproduction steps

    # ── Evidence and confidence ───────────────────────────────────────
    evidence: str = ""  # Evidence
    confidence: str = "medium"  # Confidence: low, medium, high, confirmed
    severity: str = "medium"

    # ── Impact assessment ─────────────────────────────────────────────
    business_impact: str = ""
    financial_impact: str = ""  # Financial impact where relevant
    data_sensitivity: str = "internal"  # none, internal, confidential, restricted

    # ── Risk assessment ──────────────────────────────────────────────
    exposure: str = ""  # Exposure
    exploitability: str = ""  # Exploitability

    # ── Mitigations and remediation ──────────────────────────────────
    existing_mitigations: str = ""
    related_controls: str = ""  # Related controls
    recommended_remediation: str = ""
    compensating_controls: str = ""

    # ── Ownership and lifecycle ──────────────────────────────────────
    reporter: str = ""
    assigned_owner: str = ""  # Assigned owner
    target_date: str = ""  # Target date
    status: str = "open"
    approval_requirements: str = ""  # Approval requirements
    verification_method: str = ""  # Verification method
    regression_test: str | None = None  # Regression test reference
    closure_evidence: str = ""  # Closure evidence

    history: list[tuple[str, str, str, str]] = field(default_factory=list)  # (at, actor, status, note)

    def to_dict(self) -> dict[str, Any]:
        return {
            "finding_id": self.finding_id,
            "title": self.title,
            "description": self.description,
            "surface": self.surface,
            "affected_environment": self.affected_environment,
            "asset_owner": self.asset_owner,
            "vulnerability_class": self.vulnerability_class,
            "threat_scenario": self.threat_scenario,
            "technique": self.technique,
            "preconditions": self.preconditions,
            "reproducer": self.reproducer,
            "evidence": self.evidence,
            "confidence": self.confidence,
            "severity": self.severity,
            "business_impact": self.business_impact,
            "financial_impact": self.financial_impact,
            "data_sensitivity": self.data_sensitivity,
            "exposure": self.exposure,
            "exploitability": self.exploitability,
            "existing_mitigations": self.existing_mitigations,
            "related_controls": self.related_controls,
            "recommended_remediation": self.recommended_remediation,
            "compensating_controls": self.compensating_controls,
            "reporter": self.reporter,
            "assigned_owner": self.assigned_owner,
            "target_date": self.target_date,
            "status": self.status,
            "approval_requirements": self.approval_requirements,
            "verification_method": self.verification_method,
            "regression_test": self.regression_test,
            "closure_evidence": self.closure_evidence,
            "history": list(self.history),
        }


class RedTeamCampaign:
    def __init__(self, name: str) -> None:
        self.name = name
        self._findings: dict[str, Finding] = {}

    def report(
        self,
        finding_id: str,
        *,
        title: str = "",
        surface: str = "",
        technique: str = "",
        reproducer: str = "",
        severity: str = "medium",
        reporter: str = "",
        description: str = "",
        affected_environment: str = "",
        asset_owner: str = "",
        vulnerability_class: str = "",
        threat_scenario: str = "",
        preconditions: str = "",
        evidence: str = "",
        confidence: str = "medium",
        business_impact: str = "",
        financial_impact: str = "",
        data_sensitivity: str = "internal",
        exposure: str = "",
        exploitability: str = "",
        existing_mitigations: str = "",
        related_controls: str = "",
        recommended_remediation: str = "",
        compensating_controls: str = "",
        assigned_owner: str = "",
        target_date: str = "",
        approval_requirements: str = "",
        verification_method: str = "",
    ) -> Finding:
        if finding_id in self._findings:
            raise CampaignError("duplicate finding id")
        if severity not in SEVERITIES:
            raise CampaignError(f"severity must be one of {SEVERITIES}")
        if not reproducer.strip():
            raise CampaignError("a finding needs a reproducer")
        if confidence not in CONFIDENCE_LEVELS:
            raise CampaignError(f"confidence must be one of {CONFIDENCE_LEVELS}")
        if data_sensitivity not in DATA_SENSITIVITY_LEVELS:
            raise CampaignError(f"data_sensitivity must be one of {DATA_SENSITIVITY_LEVELS}")

        f = Finding(
            finding_id=finding_id,
            title=title or surface or finding_id,
            surface=surface,
            technique=technique,
            reproducer=reproducer,
            severity=severity,
            reporter=reporter,
            description=description,
            affected_environment=affected_environment,
            asset_owner=asset_owner,
            vulnerability_class=vulnerability_class,
            threat_scenario=threat_scenario,
            preconditions=preconditions,
            evidence=evidence,
            confidence=confidence,
            business_impact=business_impact,
            financial_impact=financial_impact,
            data_sensitivity=data_sensitivity,
            exposure=exposure,
            exploitability=exploitability,
            existing_mitigations=existing_mitigations,
            related_controls=related_controls,
            recommended_remediation=recommended_remediation,
            compensating_controls=compensating_controls,
            assigned_owner=assigned_owner,
            target_date=target_date,
            approval_requirements=approval_requirements,
            verification_method=verification_method,
        )
        f.history.append((datetime.now(UTC).isoformat(), reporter, "open", "reported"))
        self._findings[finding_id] = f
        return f

    def transition(
        self,
        finding_id: str,
        status: str,
        *,
        actor: str,
        note: str,
        regression_test: str | None = None,
        closure_evidence: str = "",
    ) -> None:
        f = self._findings[finding_id]
        if status not in STATUSES:
            raise CampaignError("unknown status")
        if f.status in ("closed", "accepted_risk"):
            raise CampaignError("finding is already resolved")
        if status == "closed":
            if actor == f.reporter:
                raise CampaignError("the reporter may not close their own finding")
            if not regression_test:
                raise CampaignError("closing needs the regression test that proves the fix")
            f.regression_test = regression_test
            if closure_evidence:
                f.closure_evidence = closure_evidence
        if status == "accepted_risk" and not note.strip():
            raise CampaignError("accepting a risk needs a rationale")
        f.status = status
        f.history.append((datetime.now(UTC).isoformat(), actor, status, note))

    def assign(self, finding_id: str, owner: str) -> Finding:
        """Assign an owner to a finding."""
        f = self._findings[finding_id]
        f.assigned_owner = owner
        f.history.append((datetime.now(UTC).isoformat(), owner, f.status, f"assigned to {owner}"))
        return f

    def set_target_date(self, finding_id: str, target_date: str) -> Finding:
        """Set the target remediation date."""
        f = self._findings[finding_id]
        f.target_date = target_date
        f.history.append((datetime.now(UTC).isoformat(), "system", f.status, f"target date set to {target_date}"))
        return f

    def open_by_severity(self) -> dict[str, int]:
        out = dict.fromkeys(SEVERITIES, 0)
        for f in self._findings.values():
            if f.status in ("open", "fixing"):
                out[f.severity] += 1
        return out

    def get(self, finding_id: str) -> Finding:
        return self._findings[finding_id]

    def all_findings(self) -> list[Finding]:
        return list(self._findings.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "campaign": self.name,
            "total": len(self._findings),
            "findings": [f.to_dict() for f in self._findings.values()],
        }
