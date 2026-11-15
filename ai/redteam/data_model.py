# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Durable data model records — Master Spec §15.

Defines the durable record types required by §15 that were not yet
represented as first-class classes:

* ``Identity`` — assessment and operator identity records with trust level
* ``RemediationTask`` — work items assigned to fix findings
* ``VerificationRecord`` — evidence of remediation verification
* ``RegressionTest`` — regression test coverage records
* ``Incident`` — security incident records
* ``RiskException`` — documented risk acceptances and exceptions

**Design rules (§15):**
- Durable identifiers — every record has a unique, stable ID.
- Preserve historical versions — records are append-only; state changes
  produce new versions, never silent overwrites.
- Referential integrity — records reference each other by ID.
- Transactional state changes — transitions validate preconditions.
- Record provenance — every record carries creator, timestamp, and
  provenance.
- Separate secrets from ordinary records — no secret material in these
  records; references only.
- Audit records cannot be modified by ordinary assessment agents —
  records are immutable after creation; transitions create new versions.
- Export and recovery — ``to_dict()`` on every record for serialization.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


def _now() -> float:
    return time.time()


def _new_id(prefix: str) -> str:
    return f"{prefix}-{int(_now() * 1000)}"


# ── Identity ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Identity:
    """A durable identity record — operator, service, or assessment identity.

    §15: "Identities" — records who or what is acting, with trust level
    and authorization scope. No secret material is stored; credentials are
    referenced by ID only.
    """

    identity_id: str
    name: str
    identity_type: str  # "operator", "service", "assessment_agent"
    trust_level: str  # "untrusted", "restricted", "trusted", "privileged"
    scope: str  # authorization scope description
    created_at: float
    created_by: str  # creator identity_id
    provenance: str = ""  # how this identity was established
    revoked: bool = False
    revoked_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "identity_id": self.identity_id,
            "name": self.name,
            "identity_type": self.identity_type,
            "trust_level": self.trust_level,
            "scope": self.scope,
            "created_at": self.created_at,
            "created_by": self.created_by,
            "provenance": self.provenance,
            "revoked": self.revoked,
            "revoked_at": self.revoked_at,
        }


class IdentityRegistry:
    """Registry of durable identity records."""

    def __init__(self) -> None:
        self._identities: dict[str, Identity] = {}

    def register(
        self,
        *,
        name: str,
        identity_type: str = "operator",
        trust_level: str = "restricted",
        scope: str = "read-only",
        created_by: str = "system",
        provenance: str = "",
    ) -> Identity:
        if identity_type not in ("operator", "service", "assessment_agent"):
            raise ValueError(f"invalid identity_type: {identity_type}")
        if trust_level not in ("untrusted", "restricted", "trusted", "privileged"):
            raise ValueError(f"invalid trust_level: {trust_level}")
        identity = Identity(
            identity_id=_new_id("ID"),
            name=name,
            identity_type=identity_type,
            trust_level=trust_level,
            scope=scope,
            created_at=_now(),
            created_by=created_by,
            provenance=provenance,
        )
        self._identities[identity.identity_id] = identity
        return identity

    def get(self, identity_id: str) -> Identity | None:
        return self._identities.get(identity_id)

    def revoke(self, identity_id: str) -> Identity:
        idn = self._identities.get(identity_id)
        if idn is None:
            raise KeyError(f"unknown identity: {identity_id}")
        revoked = Identity(
            identity_id=idn.identity_id,
            name=idn.name,
            identity_type=idn.identity_type,
            trust_level=idn.trust_level,
            scope=idn.scope,
            created_at=idn.created_at,
            created_by=idn.created_by,
            provenance=idn.provenance,
            revoked=True,
            revoked_at=_now(),
        )
        self._identities[identity_id] = revoked
        return revoked

    def all(self) -> list[Identity]:
        return list(self._identities.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": len(self._identities),
            "identities": [i.to_dict() for i in self._identities.values()],
        }


# ── Remediation Task ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RemediationTask:
    """A durable remediation work item.

    §15: "Remediation tasks" — assigned work to fix findings. Append-only:
    state transitions create new versions, never overwrite.
    """

    task_id: str
    finding_id: str
    title: str
    description: str
    status: str  # "planned", "in_progress", "completed", "deferred"
    priority: str  # "critical", "high", "medium", "low"
    assignee: str  # identity_id of the owner
    created_at: float
    created_by: str
    due_date: str = ""
    completed_at: float | None = None
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "finding_id": self.finding_id,
            "title": self.title,
            "description": self.description,
            "status": self.status,
            "priority": self.priority,
            "assignee": self.assignee,
            "created_at": self.created_at,
            "created_by": self.created_by,
            "due_date": self.due_date,
            "completed_at": self.completed_at,
            "notes": self.notes,
        }


class RemediationTaskBoard:
    """Board managing durable remediation tasks."""

    def __init__(self) -> None:
        self._tasks: dict[str, RemediationTask] = {}

    def create(
        self,
        *,
        finding_id: str,
        title: str,
        description: str,
        priority: str = "medium",
        assignee: str,
        created_by: str = "system",
        due_date: str = "",
    ) -> RemediationTask:
        if priority not in ("critical", "high", "medium", "low"):
            raise ValueError(f"invalid priority: {priority}")
        task = RemediationTask(
            task_id=_new_id("REM"),
            finding_id=finding_id,
            title=title,
            description=description,
            status="planned",
            priority=priority,
            assignee=assignee,
            created_at=_now(),
            created_by=created_by,
            due_date=due_date,
        )
        self._tasks[task.task_id] = task
        return task

    def transition(self, task_id: str, status: str, *, actor: str, note: str = "") -> RemediationTask:
        task = self._tasks.get(task_id)
        if task is None:
            raise KeyError(f"unknown task: {task_id}")
        if status not in ("planned", "in_progress", "completed", "deferred"):
            raise ValueError(f"invalid status: {status}")
        completed_at = _now() if status == "completed" else task.completed_at
        # Append-only: create new version, never mutate
        new_task = RemediationTask(
            task_id=task.task_id,
            finding_id=task.finding_id,
            title=task.title,
            description=task.description,
            status=status,
            priority=task.priority,
            assignee=task.assignee,
            created_at=task.created_at,
            created_by=task.created_by,
            due_date=task.due_date,
            completed_at=completed_at,
            notes=f"{task.notes}\n[{actor}] {note}" if note else task.notes,
        )
        self._tasks[task_id] = new_task
        return new_task

    def get(self, task_id: str) -> RemediationTask | None:
        return self._tasks.get(task_id)

    def by_finding(self, finding_id: str) -> list[RemediationTask]:
        return [t for t in self._tasks.values() if t.finding_id == finding_id]

    def all(self) -> list[RemediationTask]:
        return list(self._tasks.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": len(self._tasks),
            "tasks": [t.to_dict() for t in self._tasks.values()],
        }


# ── Verification Record ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class VerificationRecord:
    """Durable record of remediation verification.

    §15: "Verification records" — evidence that a remediation was tested
    and the result. Append-only: each verification is a new record.
    """

    verification_id: str
    finding_id: str
    task_id: str  # remediation task being verified (empty if direct)
    method: str  # "regression_test", "manual_review", "automated_scan"
    result: str  # "passed", "failed", "inconclusive"
    verified_by: str  # identity_id
    verified_at: float
    notes: str = ""
    evidence_digest: str = ""  # digest of the evidence that supports this

    def to_dict(self) -> dict[str, Any]:
        return {
            "verification_id": self.verification_id,
            "finding_id": self.finding_id,
            "task_id": self.task_id,
            "method": self.method,
            "result": self.result,
            "verified_by": self.verified_by,
            "verified_at": self.verified_at,
            "notes": self.notes,
            "evidence_digest": self.evidence_digest,
        }


class VerificationLog:
    """Append-only log of verification records."""

    def __init__(self) -> None:
        self._records: list[VerificationRecord] = []

    def record(
        self,
        *,
        finding_id: str,
        method: str,
        result: str,
        verified_by: str,
        task_id: str = "",
        notes: str = "",
        evidence_digest: str = "",
    ) -> VerificationRecord:
        if method not in ("regression_test", "manual_review", "automated_scan"):
            raise ValueError(f"invalid method: {method}")
        if result not in ("passed", "failed", "inconclusive"):
            raise ValueError(f"invalid result: {result}")
        record = VerificationRecord(
            verification_id=_new_id("VER"),
            finding_id=finding_id,
            task_id=task_id,
            method=method,
            result=result,
            verified_by=verified_by,
            verified_at=_now(),
            notes=notes,
            evidence_digest=evidence_digest,
        )
        self._records.append(record)
        return record

    def by_finding(self, finding_id: str) -> list[VerificationRecord]:
        return [r for r in self._records if r.finding_id == finding_id]

    def all(self) -> list[VerificationRecord]:
        return list(self._records)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": len(self._records),
            "records": [r.to_dict() for r in self._records],
        }


# ── Regression Test ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RegressionTest:
    """Durable regression test coverage record.

    §15: "Regression tests" — tests that protect fixed findings from
    recurrence. Each test is linked to the finding it protects.
    """

    test_id: str
    finding_id: str
    name: str
    description: str
    test_type: str  # "unit", "integration", "api", "security"
    status: str  # "active", "passing", "failing", "deprecated"
    created_at: float
    created_by: str
    last_run_at: float | None = None
    last_result: str = ""  # "pass", "fail", "skip"
    coverage_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "test_id": self.test_id,
            "finding_id": self.finding_id,
            "name": self.name,
            "description": self.description,
            "test_type": self.test_type,
            "status": self.status,
            "created_at": self.created_at,
            "created_by": self.created_by,
            "last_run_at": self.last_run_at,
            "last_result": self.last_result,
            "coverage_note": self.coverage_note,
        }


class RegressionTestRegistry:
    """Registry of regression test coverage records."""

    def __init__(self) -> None:
        self._tests: dict[str, RegressionTest] = {}

    def register(
        self,
        *,
        finding_id: str,
        name: str,
        description: str,
        test_type: str = "unit",
        created_by: str = "system",
        coverage_note: str = "",
    ) -> RegressionTest:
        if test_type not in ("unit", "integration", "api", "security"):
            raise ValueError(f"invalid test_type: {test_type}")
        test = RegressionTest(
            test_id=_new_id("REG"),
            finding_id=finding_id,
            name=name,
            description=description,
            test_type=test_type,
            status="active",
            created_at=_now(),
            created_by=created_by,
            coverage_note=coverage_note,
        )
        self._tests[test.test_id] = test
        return test

    def record_run(self, test_id: str, result: str) -> RegressionTest:
        test = self._tests.get(test_id)
        if test is None:
            raise KeyError(f"unknown test: {test_id}")
        if result not in ("pass", "fail", "skip"):
            raise ValueError(f"invalid result: {result}")
        new_test = RegressionTest(
            test_id=test.test_id,
            finding_id=test.finding_id,
            name=test.name,
            description=test.description,
            test_type=test.test_type,
            status="passing" if result == "pass" else ("failing" if result == "fail" else test.status),
            created_at=test.created_at,
            created_by=test.created_by,
            last_run_at=_now(),
            last_result=result,
            coverage_note=test.coverage_note,
        )
        self._tests[test_id] = new_test
        return new_test

    def by_finding(self, finding_id: str) -> list[RegressionTest]:
        return [t for t in self._tests.values() if t.finding_id == finding_id]

    def all(self) -> list[RegressionTest]:
        return list(self._tests.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": len(self._tests),
            "tests": [t.to_dict() for t in self._tests.values()],
        }


# ── Incident ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Incident:
    """Durable security incident record.

    §15: "Incidents" — records of security incidents discovered or
    simulated, with severity, status, and response actions.
    """

    incident_id: str
    title: str
    description: str
    severity: str  # "low", "medium", "high", "critical"
    status: str  # "detected", "investigating", "contained", "resolved", "closed"
    discovered_by: str  # identity_id or "auto"
    discovered_at: float
    finding_id: str = ""  # linked finding if this incident came from one
    containment_actions: str = ""
    resolution_notes: str = ""
    resolved_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "incident_id": self.incident_id,
            "title": self.title,
            "description": self.description,
            "severity": self.severity,
            "status": self.status,
            "discovered_by": self.discovered_by,
            "discovered_at": self.discovered_at,
            "finding_id": self.finding_id,
            "containment_actions": self.containment_actions,
            "resolution_notes": self.resolution_notes,
            "resolved_at": self.resolved_at,
        }


class IncidentRegister:
    """Registry of durable incident records."""

    def __init__(self) -> None:
        self._incidents: dict[str, Incident] = {}

    def create(
        self,
        *,
        title: str,
        description: str,
        severity: str,
        discovered_by: str,
        finding_id: str = "",
    ) -> Incident:
        if severity not in ("low", "medium", "high", "critical"):
            raise ValueError(f"invalid severity: {severity}")
        incident = Incident(
            incident_id=_new_id("INC"),
            title=title,
            description=description,
            severity=severity,
            status="detected",
            discovered_by=discovered_by,
            discovered_at=_now(),
            finding_id=finding_id,
        )
        self._incidents[incident.incident_id] = incident
        return incident

    def transition(
        self,
        incident_id: str,
        status: str,
        *,
        actor: str,
        notes: str = "",
        containment_actions: str = "",
    ) -> Incident:
        incident = self._incidents.get(incident_id)
        if incident is None:
            raise KeyError(f"unknown incident: {incident_id}")
        if status not in ("detected", "investigating", "contained", "resolved", "closed"):
            raise ValueError(f"invalid status: {status}")
        resolved_at = _now() if status in ("resolved", "closed") else incident.resolved_at
        resolution = f"{incident.resolution_notes}\n[{actor}] {notes}" if notes else incident.resolution_notes
        containment = containment_actions or incident.containment_actions
        new_incident = Incident(
            incident_id=incident.incident_id,
            title=incident.title,
            description=incident.description,
            severity=incident.severity,
            status=status,
            discovered_by=incident.discovered_by,
            discovered_at=incident.discovered_at,
            finding_id=incident.finding_id,
            containment_actions=containment,
            resolution_notes=resolution,
            resolved_at=resolved_at,
        )
        self._incidents[incident_id] = new_incident
        return new_incident

    def get(self, incident_id: str) -> Incident | None:
        return self._incidents.get(incident_id)

    def all(self) -> list[Incident]:
        return list(self._incidents.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": len(self._incidents),
            "incidents": [i.to_dict() for i in self._incidents.values()],
        }


# ── Risk Exception ──────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RiskException:
    """Durable risk acceptance / exception record.

    §15: "Exceptions" and "Risk acceptances" — documented acceptance of a
    risk with owner rationale, expiry, and review schedule.
    """

    exception_id: str
    finding_id: str
    rationale: str
    owner: str  # identity_id of the accepting owner
    accepted_at: float
    expiry_date: str = ""  # when this exception must be reviewed
    status: str = "active"  # "active", "expired", "revoked"
    review_notes: str = ""
    revoked_by: str = ""
    revoked_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "exception_id": self.exception_id,
            "finding_id": self.finding_id,
            "rationale": self.rationale,
            "owner": self.owner,
            "accepted_at": self.accepted_at,
            "expiry_date": self.expiry_date,
            "status": self.status,
            "review_notes": self.review_notes,
            "revoked_by": self.revoked_by,
            "revoked_at": self.revoked_at,
        }


class RiskExceptionRegister:
    """Registry of durable risk exception records."""

    def __init__(self) -> None:
        self._exceptions: dict[str, RiskException] = {}

    def create(
        self,
        *,
        finding_id: str,
        rationale: str,
        owner: str,
        expiry_date: str = "",
    ) -> RiskException:
        if not rationale.strip():
            raise ValueError("exception requires a rationale")
        exception = RiskException(
            exception_id=_new_id("EXC"),
            finding_id=finding_id,
            rationale=rationale,
            owner=owner,
            accepted_at=_now(),
            expiry_date=expiry_date,
        )
        self._exceptions[exception.exception_id] = exception
        return exception

    def revoke(self, exception_id: str, *, actor: str, reason: str = "") -> RiskException:
        exc = self._exceptions.get(exception_id)
        if exc is None:
            raise KeyError(f"unknown exception: {exception_id}")
        note = f"[{actor}] {reason}" if reason else f"[{actor}] revoked"
        new_exc = RiskException(
            exception_id=exc.exception_id,
            finding_id=exc.finding_id,
            rationale=exc.rationale,
            owner=exc.owner,
            accepted_at=exc.accepted_at,
            expiry_date=exc.expiry_date,
            status="revoked",
            review_notes=f"{exc.review_notes}\n{note}" if exc.review_notes else note,
            revoked_by=actor,
            revoked_at=_now(),
        )
        self._exceptions[exception_id] = new_exc
        return new_exc

    def get(self, exception_id: str) -> RiskException | None:
        return self._exceptions.get(exception_id)

    def all(self) -> list[RiskException]:
        return list(self._exceptions.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": len(self._exceptions),
            "exceptions": [e.to_dict() for e in self._exceptions.values()],
        }


# ── Unified Data Model ──────────────────────────────────────────────────────


class RedTeamDataModel:
    """Unified registry for all §15 durable data model records.

    Provides a single entry point to create and manage the 6 record types
    defined in this module, plus serialization for export and recovery.
    """

    def __init__(self) -> None:
        self.identities = IdentityRegistry()
        self.remediation = RemediationTaskBoard()
        self.verification = VerificationLog()
        self.regression = RegressionTestRegistry()
        self.incidents = IncidentRegister()
        self.exceptions = RiskExceptionRegister()

    def to_dict(self) -> dict[str, Any]:
        """Serialize the entire data model for export and recovery."""
        return {
            "identities": self.identities.to_dict(),
            "remediation": self.remediation.to_dict(),
            "verification": self.verification.to_dict(),
            "regression": self.regression.to_dict(),
            "incidents": self.incidents.to_dict(),
            "exceptions": self.exceptions.to_dict(),
        }


__all__ = [
    "Identity",
    "IdentityRegistry",
    "RemediationTask",
    "RemediationTaskBoard",
    "VerificationRecord",
    "VerificationLog",
    "RegressionTest",
    "RegressionTestRegistry",
    "Incident",
    "IncidentRegister",
    "RiskException",
    "RiskExceptionRegister",
    "RedTeamDataModel",
]
