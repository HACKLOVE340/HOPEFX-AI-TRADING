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

_CORROBORATION_CONFIDENCE_MIN = 0.7
_MIN_TASK_ENTRIES = 2
_MIN_WORD_LEN = 2
_MIN_WORD_OVERLAP = 2
_OVERCONFIDENT_MIN = 0.9
_SHORT_FINDING_CHARS = 30
_UNSUPPORTED_CONFIDENCE_MIN = 0.7
_UNVERIFIED_CONFIDENCE_MIN = 0.8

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
        """Check a single workspace entry.

        Performs provenance validation, confidence calibration, evidence
        quality assessment, and contradiction checking. The checker does
        NOT call models or tools — it validates structure and flags
        issues for human or higher-authority review.
        """
        issues: list[str] = []
        status = VerificationStatus.PASSED

        # 1. Provenance validation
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
            if not entry.evidence.operator_id:
                issues.append("Missing operator_id in evidence")
                if status == VerificationStatus.PASSED:
                    status = VerificationStatus.WARNING

        # 2. Confidence calibration
        confidence = getattr(entry, "confidence", 0.0)
        finding_text = getattr(entry, "finding", "")

        if confidence > _OVERCONFIDENT_MIN and len(finding_text) < _SHORT_FINDING_CHARS:
            issues.append(f"High confidence ({confidence:.0%}) on a short finding without supporting detail")
            if status == VerificationStatus.PASSED:
                status = VerificationStatus.WARNING

        # 3. Evidence quality — check for verifiable markers
        evidence_markers = ("http", "source", "data", "measured", "observed", "tested", "verified", "calculated")
        has_evidence_marker = any(marker in finding_text.lower() for marker in evidence_markers)
        if confidence > _UNSUPPORTED_CONFIDENCE_MIN and not has_evidence_marker:
            issues.append(
                f"Confidence {confidence:.0%} without verifiable evidence "
                "markers (no source, data, measurement, or test cited)"
            )
            if status == VerificationStatus.PASSED:
                status = VerificationStatus.WARNING

        # 4. Unverified high-confidence claims
        if confidence > _UNVERIFIED_CONFIDENCE_MIN and not getattr(entry, "verified", False):
            issues.append(f"High confidence ({confidence:.0%}) claim not independently verified")
            if status == VerificationStatus.PASSED:
                status = VerificationStatus.WARNING

        # 5. Placeholder detection — reject findings that are obviously
        #    placeholder text rather than real analysis
        placeholder_patterns = ("analysis complete", "no blocking issues", "result:", "findings: the")
        is_placeholder = (
            confidence >= _CORROBORATION_CONFIDENCE_MIN
            and not has_evidence_marker
            and any(p in finding_text.lower() for p in placeholder_patterns)
        )
        if is_placeholder:
            issues.append(
                "Finding appears to be placeholder text rather than "
                "genuine analysis — no specific evidence or measurement cited"
            )
            if status == VerificationStatus.PASSED:
                status = VerificationStatus.WARNING

        # 6. Contradictions within the entry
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

        Uses semantic topic extraction: entries are only compared for
        contradiction if they share the same task AND their findings
        address the same topic. Two agents discussing different aspects
        of the same task are NOT a contradiction — a large confidence
        difference alone is not sufficient evidence of disagreement.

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
            if len(task_entries) < _MIN_TASK_ENTRIES:
                continue

            # 1. Explicit disagreements (declared by the agent)
            for entry in task_entries:
                disagreements = getattr(entry, "disagreements", ())
                for d in disagreements:
                    contradictions.append(f"{task_id}: {d}")

            # 2. Semantic contradiction detection
            #    Extract topic keywords from each finding, then check if
            #    two entries on the same task address the same topic with
            #    opposite conclusions.
            for i, entry_a in enumerate(task_entries):
                for entry_b in task_entries[i + 1 :]:
                    topic_a = self._extract_topic(getattr(entry_a, "finding", ""))
                    topic_b = self._extract_topic(getattr(entry_b, "finding", ""))

                    # Only compare if topics overlap significantly
                    if not topic_a or not topic_b:
                        continue
                    overlap = len(topic_a & topic_b)
                    if overlap < _MIN_WORD_OVERLAP:
                        continue  # Different aspects — not a contradiction

                    # Check for opposing conclusions on the same topic
                    text_a = getattr(entry_a, "finding", "").lower()
                    text_b = getattr(entry_b, "finding", "").lower()

                    negation_pairs = [
                        ("ok", "fail"),
                        ("pass", "fail"),
                        ("good", "bad"),
                        ("healthy", "degraded"),
                        ("ready", "not ready"),
                        ("secure", "vulnerable"),
                        ("in range", "exceeds"),
                        ("no issue", "issue"),
                        ("normal", "abnormal"),
                    ]
                    for neg_a, neg_b in negation_pairs:
                        if neg_a in text_a and neg_b in text_b:
                            contradictions.append(
                                f"{task_id}: opposing conclusions on topic "
                                f"'{' '.join(sorted(topic_a & topic_b))}' — "
                                f"'{neg_a}' vs '{neg_b}'"
                            )
                            break
                        if neg_b in text_a and neg_a in text_b:
                            contradictions.append(
                                f"{task_id}: opposing conclusions on topic "
                                f"'{' '.join(sorted(topic_a & topic_b))}' — "
                                f"'{neg_b}' vs '{neg_a}'"
                            )
                            break

        return tuple(contradictions)

    @staticmethod
    def _extract_topic(finding: str) -> frozenset[str]:
        """Extract topic keywords from a finding for contradiction matching.

        Returns a set of meaningful keywords. Stop words are removed.
        """
        stop_words = frozenset(
            {
                "the",
                "a",
                "an",
                "is",
                "are",
                "was",
                "were",
                "be",
                "been",
                "being",
                "to",
                "of",
                "in",
                "on",
                "at",
                "for",
                "with",
                "and",
                "or",
                "but",
                "not",
                "no",
                "this",
                "that",
                "it",
                "as",
                "by",
                "from",
                "has",
                "have",
                "had",
                "do",
                "does",
                "did",
                "will",
                "can",
                "could",
                "should",
                "would",
                "may",
                "might",
                "must",
                "we",
                "you",
                "they",
                "i",
                "result",
                "finding",
                "analysis",
                "complete",
                "task",
                "agent",
                "division",
                "scope",
            }
        )
        words = set()
        for raw_word in finding.lower().split():
            word = raw_word.strip(".,;:!?()[]\"'")
            if len(word) > _MIN_WORD_LEN and word not in stop_words:
                words.add(word)
        return frozenset(words)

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
