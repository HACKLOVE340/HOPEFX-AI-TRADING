"""
HOPEFX AI Operating System — Blue-Team Defense (§IX)

The blue-team is the defensive counterpart to the existing red-team.
It does not merely wait for red-team findings — it continuously:

- Inventories the attack surface (endpoints, tools, credentials, agents)
- Evaluates controls against a threat library
- Maps findings to defences (with effectiveness scoring)
- Produces remediation proposals (never auto-applied)
- Verifies that remediations actually closed the issue
- Tracks defence coverage over time

Complements ai/security/redteam.py. All remediation is advisory: the
blue-team proposes, the owner (or an authorised engineering flow) applies.

Security posture: no offensive tooling is executed here. The blue-team
operates entirely on the defensive side of the existing test harness.
"""

from __future__ import annotations

import time
import uuid
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class ControlCategory(str, Enum):
    """Categories of defensive controls."""

    AUTHENTICATION = "authentication"
    AUTHORIZATION = "authorization"
    INPUT_VALIDATION = "input_validation"
    SECRETS = "secrets"  # pragma: allowlist secret  (an enum value, not a credential)
    RATE_LIMITING = "rate_limiting"
    AUDIT_LOGGING = "audit_logging"
    EXECUTION_GUARD = "execution_guard"
    DATA_INTEGRITY = "data_integrity"
    NETWORK = "network"
    AGENT_BOUNDARY = "agent_boundary"


class ControlStatus(str, Enum):
    PRESENT = "present"
    PARTIAL = "partial"
    ABSENT = "absent"
    UNKNOWN = "unknown"


class RemediationState(str, Enum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    APPLIED = "applied"
    VERIFIED = "verified"
    REJECTED = "rejected"


@dataclass
class AttackSurfaceEntry:
    """An element of the attack surface under defence."""

    entry_id: str
    name: str
    kind: str  # endpoint, tool, agent, credential_store, data_source
    exposed: bool = True
    requires_auth: bool = True
    notes: str = ""
    created_at: float = 0.0

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()

    @property
    def risk_score(self) -> float:
        """Simple risk heuristic: exposure without auth is highest risk."""
        if not self.exposed:
            return 0.1
        if not self.requires_auth:
            return 0.9
        return 0.5


@dataclass
class ControlAssessment:
    """Assessment of one defensive control against the attack surface."""

    control_id: str
    category: ControlCategory
    name: str
    status: ControlStatus
    effectiveness: float  # 0.0–1.0
    evidence: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    assessed_at: float = 0.0

    def __post_init__(self) -> None:
        if self.assessed_at == 0.0:
            self.assessed_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "control_id": self.control_id,
            "category": self.category.value,
            "name": self.name,
            "status": self.status.value,
            "effectiveness": round(self.effectiveness, 3),
            "gaps": self.gaps,
        }


@dataclass
class Remediation:
    """A proposed defensive improvement."""

    remediation_id: str
    title: str
    description: str
    control_category: ControlCategory
    addresses: list[str] = field(default_factory=list)  # finding/control IDs
    priority: str = "medium"  # low, medium, high, critical
    state: RemediationState = RemediationState.PROPOSED
    verification_note: str = ""
    created_at: float = 0.0
    history: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()

    def transition(self, state: RemediationState, note: str = "") -> None:
        self.history.append(
            {
                "from": self.state.value,
                "to": state.value,
                "note": note,
                "at": time.time(),
            }
        )
        self.state = state

    def to_dict(self) -> dict[str, Any]:
        return {
            "remediation_id": self.remediation_id,
            "title": self.title,
            "control_category": self.control_category.value,
            "priority": self.priority,
            "state": self.state.value,
            "addresses": self.addresses,
        }


class BlueTeam:
    """
    Defensive security assessment and remediation tracking.

    Workflow:
    1. register_surface() — inventory what must be defended
    2. assess_control() — evaluate each control's presence/effectiveness
    3. propose_remediation() — for gaps
    4. approve / apply / verify — governed remediation lifecycle
    5. coverage_report() — measure defensive posture over time

    Remediations are never auto-applied. Approval is explicit.
    """

    def __init__(self) -> None:
        self._surface: dict[str, AttackSurfaceEntry] = {}
        self._controls: dict[str, ControlAssessment] = {}
        self._remediations: dict[str, Remediation] = {}

    # ── Attack surface ────────────────────────────────────────────────

    def register_surface(
        self,
        name: str,
        kind: str,
        exposed: bool = True,
        requires_auth: bool = True,
        notes: str = "",
    ) -> AttackSurfaceEntry:
        """Register an element of the attack surface."""
        entry = AttackSurfaceEntry(
            entry_id=f"surface_{uuid.uuid4().hex[:10]}",
            name=name,
            kind=kind,
            exposed=exposed,
            requires_auth=requires_auth,
            notes=notes,
        )
        self._surface[entry.entry_id] = entry
        return entry

    def surface_entries(self) -> list[AttackSurfaceEntry]:
        return list(self._surface.values())

    def high_risk_surface(self, threshold: float = 0.7) -> list[AttackSurfaceEntry]:
        """Get attack-surface entries above a risk threshold."""
        return [e for e in self._surface.values() if e.risk_score >= threshold]

    # ── Control assessment ───────────────────────────────────────────

    def assess_control(
        self,
        category: ControlCategory,
        name: str,
        status: ControlStatus,
        effectiveness: float,
        evidence: list[str] | None = None,
        gaps: list[str] | None = None,
    ) -> ControlAssessment:
        """Record an assessment of one defensive control."""
        assessment = ControlAssessment(
            control_id=f"ctrl_{uuid.uuid4().hex[:10]}",
            category=category,
            name=name,
            status=status,
            effectiveness=max(0.0, min(1.0, effectiveness)),
            evidence=evidence or [],
            gaps=gaps or [],
        )
        self._controls[assessment.control_id] = assessment
        return assessment

    def controls(self) -> list[ControlAssessment]:
        return list(self._controls.values())

    def controls_by_category(self, category: ControlCategory) -> list[ControlAssessment]:
        return [c for c in self._controls.values() if c.category == category]

    def absent_controls(self) -> list[ControlAssessment]:
        return [c for c in self._controls.values() if c.status == ControlStatus.ABSENT]

    def weak_controls(self, min_effectiveness: float = 0.6) -> list[ControlAssessment]:
        """Controls that are present but not effective enough."""
        return [
            c
            for c in self._controls.values()
            if c.status in (ControlStatus.PARTIAL, ControlStatus.PRESENT) and c.effectiveness < min_effectiveness
        ]

    def coverage_report(self) -> dict[str, Any]:
        """Compute defensive coverage across control categories."""
        by_category: dict[str, dict[str, Any]] = {}
        for c in self._controls.values():
            bucket = by_category.setdefault(
                c.category.value,
                {"count": 0, "avg_effectiveness": 0.0, "absent": 0},
            )
            bucket["count"] += 1
            bucket["avg_effectiveness"] += c.effectiveness
            if c.status == ControlStatus.ABSENT:
                bucket["absent"] += 1

        for bucket in by_category.values():
            if bucket["count"]:
                bucket["avg_effectiveness"] = round(bucket["avg_effectiveness"] / bucket["count"], 3)

        total = len(self._controls)
        present = sum(1 for c in self._controls.values() if c.status in (ControlStatus.PRESENT, ControlStatus.PARTIAL))

        return {
            "controls_assessed": total,
            "controls_present": present,
            "coverage_ratio": round(present / total, 3) if total else 0.0,
            "absent_controls": total - present,
            "weak_controls": len(self.weak_controls()),
            "by_category": by_category,
            "high_risk_surface": len(self.high_risk_surface()),
        }

    # ── Remediation lifecycle ────────────────────────────────────────

    def propose_remediation(
        self,
        title: str,
        description: str,
        control_category: ControlCategory,
        addresses: list[str] | None = None,
        priority: str = "medium",
    ) -> Remediation:
        """Propose a defensive remediation. Never applied automatically."""
        remediation = Remediation(
            remediation_id=f"rem_{uuid.uuid4().hex[:10]}",
            title=title,
            description=description,
            control_category=control_category,
            addresses=addresses or [],
            priority=priority,
        )
        self._remediations[remediation.remediation_id] = remediation
        return remediation

    def approve_remediation(self, remediation_id: str, approver: str = "") -> bool:
        """Approve a remediation (required before it can be applied)."""
        rem = self._remediations.get(remediation_id)
        if rem is None or rem.state != RemediationState.PROPOSED:
            return False
        rem.transition(RemediationState.APPROVED, f"Approved by {approver or 'owner'}")
        return True

    def apply_remediation(self, remediation_id: str, note: str = "") -> bool:
        """Mark an approved remediation as applied."""
        rem = self._remediations.get(remediation_id)
        if rem is None or rem.state != RemediationState.APPROVED:
            return False
        rem.transition(RemediationState.APPLIED, note or "Applied")
        return True

    def verify_remediation(self, remediation_id: str, closed: bool, note: str = "") -> bool:
        """Verify whether an applied remediation actually closed the gap."""
        rem = self._remediations.get(remediation_id)
        if rem is None or rem.state != RemediationState.APPLIED:
            return False
        if closed:
            rem.verification_note = note or "Verified closed"
            rem.transition(RemediationState.VERIFIED, rem.verification_note)
        else:
            rem.verification_note = note or "Not closed — reopened"
            rem.transition(RemediationState.APPROVED, rem.verification_note)
        return True

    def reject_remediation(self, remediation_id: str, reason: str = "") -> bool:
        rem = self._remediations.get(remediation_id)
        if rem is None:
            return False
        rem.transition(RemediationState.REJECTED, reason or "Rejected")
        return True

    def remediations(self) -> list[Remediation]:
        return list(self._remediations.values())

    def open_remediations(self) -> list[Remediation]:
        return [
            r for r in self._remediations.values() if r.state in (RemediationState.PROPOSED, RemediationState.APPROVED)
        ]

    def remediation_stats(self) -> dict[str, Any]:
        states: dict[str, int] = {}
        for r in self._remediations.values():
            states[r.state.value] = states.get(r.state.value, 0) + 1
        return {
            "total": len(self._remediations),
            "by_state": states,
            "open": len(self.open_remediations()),
            "verified_closed": states.get("verified", 0),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "surface": [
                {
                    "name": e.name,
                    "kind": e.kind,
                    "risk_score": round(e.risk_score, 2),
                }
                for e in self._surface.values()
            ],
            "coverage": self.coverage_report(),
            "controls": [c.to_dict() for c in self._controls.values()],
            "remediations": [r.to_dict() for r in self._remediations.values()],
        }
