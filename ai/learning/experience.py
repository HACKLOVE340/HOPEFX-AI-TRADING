"""
HOPEFX AI Operating System — Continuous Experience Learning (§VIII)

Turns every mission outcome — success or failure — into structured,
reusable institutional knowledge:

- Outcome recording (what was attempted, what happened)
- Lesson extraction (what should be done differently)
- Playbook accumulation (validated approaches that worked)
- Counter-playbook accumulation (approaches that failed and why)
- Feedback incorporation (operator corrections become training signal)
- Performance tracking over time

Every lesson is traceable to the evidence that produced it. Lessons
do NOT modify behaviour automatically — they are reviewed and promoted
through governed gates.

Extends ai/core/operational_intelligence.py patterns.
"""

from __future__ import annotations

import time
import uuid
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class OutcomeKind(str, Enum):
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILURE = "failure"
    REJECTED = "rejected"  # Correctly refused / blocked by governance


class LessonCategory(str, Enum):
    APPROACH = "approach"          # What method worked or didn't
    DATA = "data"                  # Data quality or availability issues
    TIMING = "timing"              # Sequencing or latency issues
    SAFETY = "safety"              # Risk or governance issues
    TOOLING = "tooling"            # Tool reliability or misuse
    COMMUNICATION = "communication"  # Agent coordination issues
    MODEL = "model"                # Model capability or quality issues


@dataclass
class FeedbackSignal:
    """An operator or verifier correction that becomes learning signal."""

    signal_id: str
    target: str  # What was corrected (agent, output, decision)
    original: str
    correction: str
    reason: str = ""
    weight: float = 1.0
    verified: bool = False
    created_at: float = 0.0

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()

    def to_training_example(self) -> dict[str, str]:
        """Convert feedback into a training example."""
        return {
            "instruction": self.original,
            "response": self.correction,
            "source": f"feedback:{self.signal_id}",
        }


@dataclass
class Lesson:
    """A structured lesson extracted from an outcome."""

    lesson_id: str
    category: LessonCategory
    title: str
    detail: str
    evidence: list[str] = field(default_factory=list)
    confidence: float = 0.5
    occurrences: int = 1
    promoted: bool = False
    created_at: float = 0.0

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()

    def reinforce(self, weight: float = 0.1) -> None:
        """Strengthen a lesson when it recurs."""
        self.occurrences += 1
        self.confidence = min(1.0, self.confidence + weight)

    def to_dict(self) -> dict[str, Any]:
        return {
            "lesson_id": self.lesson_id,
            "category": self.category.value,
            "title": self.title,
            "detail": self.detail,
            "confidence": round(self.confidence, 3),
            "occurrences": self.occurrences,
            "promoted": self.promoted,
            "evidence": self.evidence,
        }


@dataclass
class PlaybookEntry:
    """A validated approach (or counter-approach) for a recurring situation."""

    entry_id: str
    situation: str
    approach: str
    worked: bool
    evidence: list[str] = field(default_factory=list)
    success_count: int = 0
    failure_count: int = 0
    created_at: float = 0.0

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()

    @property
    def reliability(self) -> float:
        """Reliability score based on outcomes."""
        total = self.success_count + self.failure_count
        if total == 0:
            return 0.5
        return self.success_count / total

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "situation": self.situation,
            "approach": self.approach,
            "worked": self.worked,
            "success_count": self.success_count,
            "failure_count": self.failure_count,
            "reliability": round(self.reliability, 3),
        }


@dataclass
class MissionOutcome:
    """The recorded outcome of a mission."""

    outcome_id: str
    mission: str
    objective: str
    kind: OutcomeKind
    agents_involved: list[str] = field(default_factory=list)
    duration_ms: float = 0.0
    findings_count: int = 0
    recommendations_count: int = 0
    approved: bool = False
    detail: str = ""
    lessons: list[Lesson] = field(default_factory=list)
    recorded_at: float = 0.0

    def __post_init__(self) -> None:
        if self.recorded_at == 0.0:
            self.recorded_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "outcome_id": self.outcome_id,
            "mission": self.mission,
            "objective": self.objective,
            "kind": self.kind.value,
            "agents_involved": self.agents_involved,
            "duration_ms": round(self.duration_ms, 1),
            "approved": self.approved,
            "lessons": [l.to_dict() for l in self.lessons],
        }


class ExperienceLearningEngine:
    """
    Continuous experience-learning engine.

    Records outcomes, extracts and reinforces lessons, maintains
    playbooks of validated approaches, and converts operator feedback
    into training signal — all with provenance.

    Nothing here changes agent behaviour automatically. Lessons are
    promoted through governed review; feedback becomes training data
    only through the fine-tuning pipeline's evaluation gates.
    """

    def __init__(self, min_promotion_confidence: float = 0.75) -> None:
        self._outcomes: list[MissionOutcome] = []
        self._lessons: dict[str, Lesson] = {}
        self._playbook: dict[str, PlaybookEntry] = {}
        self._feedback: list[FeedbackSignal] = []
        self._min_promotion_confidence = min_promotion_confidence

    @property
    def outcome_count(self) -> int:
        return len(self._outcomes)

    @property
    def lesson_count(self) -> int:
        return len(self._lessons)

    def record_outcome(
        self,
        mission: str,
        objective: str,
        kind: OutcomeKind,
        agents_involved: list[str] | None = None,
        duration_ms: float = 0.0,
        findings_count: int = 0,
        recommendations_count: int = 0,
        approved: bool = False,
        detail: str = "",
        lessons: list[tuple[LessonCategory, str, str]] | None = None,
    ) -> MissionOutcome:
        """Record a mission outcome and extract lessons from it."""
        outcome = MissionOutcome(
            outcome_id=f"outcome_{uuid.uuid4().hex[:12]}",
            mission=mission,
            objective=objective,
            kind=kind,
            agents_involved=agents_involved or [],
            duration_ms=duration_ms,
            findings_count=findings_count,
            recommendations_count=recommendations_count,
            approved=approved,
            detail=detail,
        )

        for category, title, detail_text in (lessons or []):
            lesson = self._absorb_lesson(
                category=category,
                title=title,
                detail=detail_text,
                evidence=[outcome.outcome_id],
            )
            outcome.lessons.append(lesson)

        self._outcomes.append(outcome)
        logger.info(
            "Recorded outcome %s (%s) with %d lessons",
            outcome.outcome_id, kind.value, len(outcome.lessons),
        )
        return outcome

    def _absorb_lesson(
        self,
        category: LessonCategory,
        title: str,
        detail: str,
        evidence: list[str],
    ) -> Lesson:
        """Add a lesson, or reinforce it if the same lesson already exists."""
        key = f"{category.value}:{title.lower().strip()}"
        existing = self._lessons.get(key)
        if existing is not None:
            existing.reinforce()
            existing.evidence.extend(evidence)
            return existing

        lesson = Lesson(
            lesson_id=f"lesson_{uuid.uuid4().hex[:12]}",
            category=category,
            title=title,
            detail=detail,
            evidence=list(evidence),
        )
        self._lessons[key] = lesson
        return lesson

    def add_playbook_entry(
        self,
        situation: str,
        approach: str,
        worked: bool,
        evidence: list[str] | None = None,
    ) -> PlaybookEntry:
        """Add or update a playbook entry for a situation."""
        key = f"{situation.lower().strip()}|{approach.lower().strip()}"
        existing = self._playbook.get(key)
        if existing is not None:
            if worked:
                existing.success_count += 1
            else:
                existing.failure_count += 1
            existing.evidence.extend(evidence or [])
            return existing

        entry = PlaybookEntry(
            entry_id=f"pb_{uuid.uuid4().hex[:12]}",
            situation=situation,
            approach=approach,
            worked=worked,
            evidence=evidence or [],
            success_count=1 if worked else 0,
            failure_count=0 if worked else 1,
        )
        self._playbook[key] = entry
        return entry

    def record_feedback(
        self,
        target: str,
        original: str,
        correction: str,
        reason: str = "",
        weight: float = 1.0,
        verified: bool = False,
    ) -> FeedbackSignal:
        """Record operator or verifier feedback as learning signal."""
        signal = FeedbackSignal(
            signal_id=f"fb_{uuid.uuid4().hex[:12]}",
            target=target,
            original=original,
            correction=correction,
            reason=reason,
            weight=weight,
            verified=verified,
        )
        self._feedback.append(signal)
        return signal

    def recommended_playbook(self, situation: str, min_reliability: float = 0.6) -> list[PlaybookEntry]:
        """Get playbook entries relevant to a situation, ranked by reliability."""
        situation_lower = situation.lower()
        matches = [
            e for e in self._playbook.values()
            if any(
                word in e.situation.lower()
                for word in situation_lower.split()
                if len(word) > 3
            )
            and e.reliability >= min_reliability
        ]
        matches.sort(key=lambda e: (e.reliability, e.success_count), reverse=True)
        return matches

    def known_failure_modes(self, situation: str) -> list[PlaybookEntry]:
        """Get counter-playbook entries: approaches that failed for a situation."""
        situation_lower = situation.lower()
        return [
            e for e in self._playbook.values()
            if not e.worked
            and any(
                word in e.situation.lower()
                for word in situation_lower.split()
                if len(word) > 3
            )
        ]

    def promotable_lessons(self) -> list[Lesson]:
        """Get lessons confident enough to promote into governing documents."""
        return [
            l for l in self._lessons.values()
            if not l.promoted and l.confidence >= self._min_promotion_confidence
        ]

    def promote_lesson(self, lesson_id: str) -> bool:
        """Promote a lesson (requires it to meet the confidence threshold)."""
        for lesson in self._lessons.values():
            if lesson.lesson_id == lesson_id:
                if lesson.confidence < self._min_promotion_confidence:
                    return False
                lesson.promoted = True
                return True
        return False

    def feedback_training_examples(self, verified_only: bool = True) -> list[dict[str, str]]:
        """Convert verified feedback into training examples."""
        return [
            s.to_training_example()
            for s in self._feedback
            if not verified_only or s.verified
        ]

    def get_lessons(self, category: LessonCategory | None = None) -> list[Lesson]:
        """Get lessons, optionally filtered by category."""
        lessons = list(self._lessons.values())
        if category:
            lessons = [l for l in lessons if l.category == category]
        lessons.sort(key=lambda l: l.confidence, reverse=True)
        return lessons

    def get_stats(self) -> dict[str, Any]:
        """Get experience-learning statistics."""
        kinds: dict[str, int] = {}
        for o in self._outcomes:
            kinds[o.kind.value] = kinds.get(o.kind.value, 0) + 1

        successes = kinds.get("success", 0)
        total = len(self._outcomes)
        success_rate = successes / total if total else 0.0

        return {
            "outcomes": total,
            "outcome_kinds": kinds,
            "success_rate": round(success_rate, 3),
            "lessons": len(self._lessons),
            "promoted_lessons": sum(1 for l in self._lessons.values() if l.promoted),
            "playbook_entries": len(self._playbook),
            "feedback_signals": len(self._feedback),
            "verified_feedback": sum(1 for s in self._feedback if s.verified),
            "avg_lesson_confidence": round(
                sum(l.confidence for l in self._lessons.values()) / len(self._lessons), 3
            ) if self._lessons else 0.0,
        }
