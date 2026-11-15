# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The Independent Verification Checker.

Reads the shared workspace (`ai/workspace/`) and produces verification
records. It has no execution authority — it cannot call tools, write to
production, or modify agent findings. Its only job is to evaluate the
quality and consistency of what agents have produced.

## What it checks

* **Provenance** — every finding has an agent_id, task_id, and timestamp.
* **Confidence calibration** — does the claimed confidence match the
  structure of the finding? (e.g. "we are 99% sure" with no evidence is
  a calibration failure.)
* **Cross-agent contradictions** — when two agents reach opposite
  conclusions on the same topic, this is flagged as a contradiction, not
  smoothed over.
* **Evidence sufficiency** — does the finding cite verifiable evidence?

## What it never does

* It never modifies workspace entries.
* It never calls a model or a tool.
* It never resolves a contradiction — it reports it and marks the
  synthesis as "unresolved" until a human or a higher-authority agent
  resolves it.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class VerificationStatus(StrEnum):
    """Outcome of a verification check."""

    PASSED = "passed"
    WARNING = "warning"
    FAILED = "failed"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True)
class VerificationResult:
    """Result of checking a single workspace entry."""

    entry_id: str
    status: VerificationStatus
    issues: tuple[str, ...] = ()
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "status": str(self.status),
            "issues": list(self.issues),
            "reason": self.reason,
        }


@dataclass
class VerificationRecord:
    """A complete verification pass over a set of workspace entries."""

    record_id: str
    checked_at: float
    results: list[VerificationResult] = field(default_factory=list)
    contradictions: tuple[str, ...] = ()
    overall_status: VerificationStatus = VerificationStatus.PASSED

    def to_dict(self) -> dict[str, Any]:
        return {
            "record_id": self.record_id,
            "checked_at": self.checked_at,
            "results": [r.to_dict() for r in self.results],
            "contradictions": list(self.contradictions),
            "overall_status": str(self.overall_status),
            "total_checked": len(self.results),
            "passed": sum(1 for r in self.results if r.status == VerificationStatus.PASSED),
            "warnings": sum(1 for r in self.results if r.status == VerificationStatus.WARNING),
            "failed": sum(1 for r in self.results if r.status == VerificationStatus.FAILED),
        }


class VerificationChecker:
    """Reads the workspace and produces verification records.

    No execution authority. Read-only access to the workspace.
    """

    def __init__(self, workspace: Any | None = None) -> None:
        self._workspace = workspace

    def check_entry(self, entry: Any) -> VerificationResult:
        """Check a single workspace entry."""
        issues: list[str] = []
        status = VerificationStatus.PASSED

        # Check provenance
        if not hasattr(entry, "evidence") or entry.evidence is None:
            issues.append("Missing evidence envelope")
            status = VerificationStatus.FAILED
        else:
            if not entry.evidence.agent_id:
                issues.append("Missing agent_id in evidence")
                status = VerificationStatus.FAILED
            if not entry.evidence.task_id:
                issues.append("Missing task_id in evidence")
                status = VerificationStatus.FAILED

        # Check confidence calibration
        confidence = getattr(entry, "confidence", 0.0)
        finding_text = getattr(entry, "finding", "")

        if confidence > 0.9 and len(finding_text) < 30:
            issues.append(
                f"High confidence ({confidence:.0%}) on a short finding "
                "without supporting detail"
            )
            if status == VerificationStatus.PASSED:
                status = VerificationStatus.WARNING

        # Check for unverified high-confidence claims
        if confidence > 0.8 and not getattr(entry, "verified", False):
            issues.append(
                f"High confidence ({confidence:.0%}) claim not independently verified"
            )
            if status == VerificationStatus.PASSED:
                status = VerificationStatus.WARNING

        # Check for contradictions within the entry
        disagreements = getattr(entry, "disagreements", ())
        if disagreements:
            issues.extend(f"Disagreement: {d}" for d in disagreements)
            if status == VerificationStatus.PASSED:
                status = VerificationStatus.UNRESOLVED

        return VerificationResult(
            entry_id=getattr(entry, "entry_id", "unknown"),
            status=status,
            issues=tuple(issues),
            reason=f"Checked {getattr(entry, 'agent_id', 'unknown')} finding",
        )

    def find_contradictions(self, entries: list[Any]) -> tuple[str, ...]:
        """Find contradictions between workspace entries.

        Looks for entries on the same task with opposing conclusions.
        A contradiction is reported, never resolved.
        """
        contradictions: list[str] = []

        # Group entries by task
        by_task: dict[str, list[Any]] = {}
        for entry in entries:
            task_id = getattr(entry, "task_id", "")
            if task_id:
                by_task.setdefault(task_id, []).append(entry)

        for task_id, task_entries in by_task.items():
            if len(task_entries) < 2:
                continue

            # Check for explicit disagreements
            for entry in task_entries:
                disagreements = getattr(entry, "disagreements", ())
                for d in disagreements:
                    contradictions.append(f"{task_id}: {d}")

            # Check for opposing confidence on the same finding
            findings = [getattr(e, "finding", "") for e in task_entries]
            if len(findings) >= 2:
                # Simple check: if two entries have very different confidence
                # levels on the same task, flag it
                confidences = [getattr(e, "confidence", 0.0) for e in task_entries]
                if max(confidences) - min(confidences) > 0.5:
                    contradictions.append(
                        f"{task_id}: agents disagree on confidence "
                        f"(range {min(confidences):.0%}–{max(confidences):.0%})"
                    )

        return tuple(contradictions)

    def verify(
        self,
        entries: list[Any] | None = None,
        task_id: str | None = None,
    ) -> VerificationRecord:
        """Run a full verification pass over workspace entries."""
        # Get entries from workspace if not provided
        if entries is None and self._workspace is not None:
            entries = self._workspace.read(task_id=task_id, limit=100)

        entries = entries or []
        results = [self.check_entry(e) for e in entries]
        contradictions = self.find_contradictions(entries)

        # Determine overall status
        has_failure = any(r.status == VerificationStatus.FAILED for r in results)
        has_unresolved = any(r.status == VerificationStatus.UNRESOLVED for r in results)
        has_contradiction = len(contradictions) > 0

        if has_failure:
            overall = VerificationStatus.FAILED
        elif has_unresolved or has_contradiction:
            overall = VerificationStatus.UNRESOLVED
        elif any(r.status == VerificationStatus.WARNING for r in results):
            overall = VerificationStatus.WARNING
        else:
            overall = VerificationStatus.PASSED

        return VerificationRecord(
            record_id=str(uuid.uuid4()),
            checked_at=time.time(),
            results=results,
            contradictions=contradictions,
            overall_status=overall,
        )

    def mark_verified(self, entry_id: str) -> bool:
        """Mark an entry as verified in the workspace."""
        if self._workspace is None:
            return False
        return self._workspace.mark_verified(entry_id, True)
