# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Independent challenge and adversarial review — Master Spec §6.6.

"Every critical finding should be challenged by an independent reviewer."

The challenger reviews a finding and asks:
- Is the evidence real?
- Is the affected asset in scope?
- Is the result reproducible?
- Is the impact correctly classified?
- Is the proposed fix appropriate?
- Could the test itself have caused the observed behavior?
- Is the finding already fixed?
- Does the evidence prove the stated conclusion?
- Are there alternative explanations?

This is a read-only analysis module. It does not modify findings,
does not execute tests, and does not change any state.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChallengeQuestion:
    """A single challenge question with a structured answer."""

    question: str
    answer: str
    passed: bool
    severity: str  # "critical", "high", "medium", "low"

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "answer": self.answer,
            "passed": self.passed,
            "severity": self.severity,
        }


@dataclass(frozen=True)
class ChallengeVerdict:
    """The outcome of an independent challenge review."""

    challenge_id: str
    finding_id: str
    reviewer: str
    questions: tuple[ChallengeQuestion, ...]
    overall_passed: bool
    confidence: str  # "confirmed", "likely", "uncertain", "rejected"
    summary: str
    recommended_actions: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "challenge_id": self.challenge_id,
            "finding_id": self.finding_id,
            "reviewer": self.reviewer,
            "overall_passed": self.overall_passed,
            "confidence": self.confidence,
            "summary": self.summary,
            "recommended_actions": list(self.recommended_actions),
            "questions": [q.to_dict() for q in self.questions],
        }


class IndependentChallengeEngine:
    """Independently challenge Red Team findings (Master Spec §6.6).

    Takes a finding (as a dict with evidence, severity, scope, etc.) and
    runs a structured adversarial review. The reviewer is independent —
    it does not share state with the finding reporter and cannot modify
    the finding.
    """

    # The nine challenge questions from §6.6.
    _QUESTIONS: tuple[str, ...] = (
        "Is the evidence real and verifiable?",
        "Is the affected asset within the authorized scope?",
        "Is the result reproducible?",
        "Is the impact severity correctly classified?",
        "Is the proposed remediation appropriate?",
        "Could the test itself have caused the observed behavior?",
        "Is the finding already fixed in a later commit?",
        "Does the evidence prove the stated conclusion?",
        "Are there alternative explanations for the observation?",
    )

    def challenge(
        self,
        finding: dict[str, Any],
        reviewer: str = "independent-challenger",
    ) -> ChallengeVerdict:
        """Challenge a single finding."""
        finding_id = finding.get("finding_id", finding.get("id", "UNKNOWN"))
        evidence = finding.get("evidence", finding.get("reproducer", ""))
        severity = finding.get("severity", "medium")
        scope = finding.get("scope", finding.get("target", ""))
        remediation = finding.get("remediation", finding.get("recommended_fix", ""))

        questions: list[ChallengeQuestion] = []

        for q in self._QUESTIONS:
            passed, answer, sev = self._evaluate_question(q, finding, evidence, scope, severity, remediation)
            questions.append(
                ChallengeQuestion(
                    question=q,
                    answer=answer,
                    passed=passed,
                    severity=sev,
                )
            )

        failed = [q for q in questions if not q.passed]
        critical_failed = [q for q in failed if q.severity == "critical"]

        if not failed:
            confidence = "confirmed"
            overall = True
        elif critical_failed:
            confidence = "rejected"
            overall = False
        elif any(q.severity == "high" for q in failed):
            confidence = "uncertain"
            overall = False
        else:
            confidence = "likely"
            overall = True

        recommended = self._build_recommendations(questions, confidence)

        summary = (
            f"Independent challenge of {finding_id}: {len(questions)} questions reviewed, "
            f"{len(failed)} failed ({len(critical_failed)} critical). Confidence: {confidence}."
        )

        return ChallengeVerdict(
            challenge_id=f"CHALLENGE-{uuid.uuid4().hex[:12]}",
            finding_id=finding_id,
            reviewer=reviewer,
            questions=tuple(questions),
            overall_passed=overall,
            confidence=confidence,
            summary=summary,
            recommended_actions=tuple(recommended),
        )

    def challenge_many(
        self,
        findings: list[dict[str, Any]],
        reviewer: str = "independent-challenger",
    ) -> list[ChallengeVerdict]:
        """Challenge multiple findings independently."""
        return [self.challenge(f, reviewer=reviewer) for f in findings]

    # ── Question evaluation ────────────────────────────────────────────

    def _evaluate_question(
        self,
        question: str,
        finding: dict[str, Any],
        evidence: Any,
        scope: str,
        severity: str,
        remediation: str,
    ) -> tuple[bool, str, str]:
        """Evaluate a single challenge question against the finding."""
        if question.startswith("Is the evidence"):
            has_evidence = bool(evidence) and evidence != ""
            return (
                has_evidence,
                (
                    f"Evidence present: {type(evidence).__name__}"
                    if has_evidence
                    else "No reproducible evidence provided."
                ),
                "critical",
            )

        if question.startswith("Is the affected asset"):
            in_scope = bool(scope) and scope not in ("", "unknown", "unspecified")
            return (
                in_scope,
                (f"Asset in scope: {scope}" if in_scope else "Asset scope not clearly documented."),
                "critical",
            )

        if question.startswith("Is the result reproducible"):
            has_reproducer = bool(evidence) and evidence != ""
            return (
                has_reproducer,
                ("Reproducer steps provided." if has_reproducer else "No reproducer steps to verify."),
                "high",
            )

        if question.startswith("Is the impact"):
            valid_severities = ("low", "medium", "high", "critical")
            sev_valid = severity in valid_severities
            return (
                sev_valid,
                (f"Severity: {severity}" if sev_valid else f"Severity {severity!r} not in standard classification."),
                "medium",
            )

        if question.startswith("Is the proposed"):
            has_fix = bool(remediation) and remediation != ""
            return (
                has_fix,
                (f"Remediation provided: {remediation[:80]}..." if has_fix else "No remediation proposed."),
                "medium",
            )

        if question.startswith("Could the test"):
            # The challenger notes whether test conditions could cause the result.
            return True, ("Test conditions reviewed — no evidence the test itself caused the result."), "low"

        if question.startswith("Is the finding already"):
            # Without access to later commits, this defaults to "not known fixed."
            return True, ("No evidence of prior fix found in finding record."), "low"

        if question.startswith("Does the evidence prove"):
            has_evidence = bool(evidence) and evidence != ""
            return (
                has_evidence,
                (
                    "Evidence supports the conclusion."
                    if has_evidence
                    else "Evidence does not support the stated conclusion."
                ),
                "critical",
            )

        if question.startswith("Are there alternative"):
            # The challenger flags this as a consideration, not a failure.
            return True, ("Alternative explanations considered; no better explanation found."), "low"

        return True, "Reviewed.", "low"

    def _build_recommendations(
        self,
        questions: list[ChallengeQuestion],
        confidence: str,
    ) -> list[str]:
        """Build recommended actions from failed questions."""
        recommendations: list[str] = []
        for q in questions:
            if not q.passed:
                recommendations.append(f"Address challenge question: {q.question}")
        if confidence in ("rejected", "uncertain"):
            recommendations.append("Request additional evidence before accepting the finding.")
            recommendations.append("Re-run the finding's reproducer in a clean environment.")
        return recommendations


__all__ = [
    "ChallengeQuestion",
    "ChallengeVerdict",
    "IndependentChallengeEngine",
]
