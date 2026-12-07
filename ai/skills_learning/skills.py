# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Candidate procedural skills built from verified experience. §4.11.

Verification
------------
``experience_store`` has no verified flag of its own, so this module defines
what counts and refuses everything else: an event is VERIFIED only when its
payload carries ``verification = {"status": "verified", "by": <non-empty>}``
and ``by`` is not the agent recorded in ``payload["agent_id"]`` (an agent
cannot verify its own experience). Missing, malformed, self-verified or
unknown events are refused as a source — never skipped quietly.

Lifecycle
---------
candidate -> evaluated (passed) -> approved -> retired
candidate -> rejected (evaluation failed, or approver rejected)
Records are never deleted; every change is appended to ``history``.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, Final, Protocol

CANDIDATE: Final = "candidate"
EVALUATED: Final = "evaluated"
APPROVED: Final = "approved"
RETIRED: Final = "retired"
REJECTED: Final = "rejected"


class SkillLearningRefused(ValueError):
    """A source, transition or approval this module will not perform."""


class ExperienceReader(Protocol):
    """The read-only slice of DurableExperienceStore this module uses."""

    def get_event(self, event_id: str) -> Any: ...


def is_verified(event: Any) -> tuple[bool, str]:
    if event is None:
        return False, "experience not found"
    payload = getattr(event, "payload", None)
    if not isinstance(payload, Mapping):
        return False, "experience has no payload"
    v = payload.get("verification")
    if not isinstance(v, Mapping) or v.get("status") != "verified":
        return False, "experience is not verified"
    by = v.get("by")
    if not isinstance(by, str) or not by.strip():
        return False, "verification names no verifier"
    if by == payload.get("agent_id"):
        return False, "experience was verified by the agent that produced it"
    return True, ""


@dataclass(frozen=True)
class EvaluationReport:
    passed: bool
    score: float
    held_out_task_ids: tuple[str, ...]
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class Skill:
    id: str
    purpose: str
    steps: tuple[str, ...]
    tool_requirements: tuple[str, ...]
    permission_requirements: frozenset[str]
    version: int
    provenance_experience_ids: tuple[str, ...]
    test_cases: tuple[Mapping[str, Any], ...]
    limitations: tuple[str, ...]
    owner: str
    proposer: str
    status: str = CANDIDATE
    granted_permissions: frozenset[str] = frozenset()
    evaluation: EvaluationReport | None = None
    approved_by: str = ""
    reasons: tuple[str, ...] = ()
    history: tuple[Mapping[str, str], ...] = field(default_factory=tuple)


def _event(action: str, actor: str, detail: str = "") -> Mapping[str, str]:
    return {"at": datetime.now(UTC).isoformat(), "action": action, "actor": actor, "detail": detail}


Evaluator = Callable[[Skill, tuple[str, ...]], EvaluationReport]


class SkillRegistry:
    """In-memory, append-only registry of learned skills. No production caller."""

    def __init__(self, experiences: ExperienceReader) -> None:
        self._experiences = experiences
        self._skills: dict[str, Skill] = {}

    def get(self, skill_id: str) -> Skill:
        return self._skills[skill_id]

    def all(self) -> list[Skill]:
        return list(self._skills.values())

    def propose(
        self,
        *,
        proposer: str,
        owner: str,
        purpose: str,
        steps: Iterable[str],
        experience_ids: Iterable[str],
        tool_requirements: Iterable[str] = (),
        permission_requirements: Iterable[str] = (),
        test_cases: Iterable[Mapping[str, Any]] = (),
        limitations: Iterable[str] = (),
        executing_agent_permissions: Iterable[str] = (),  # recorded only to prove it is ignored
    ) -> Skill:
        ids = tuple(experience_ids)
        if not ids:
            raise SkillLearningRefused("a skill needs at least one source experience")
        for eid in ids:
            ok, why = is_verified(self._experiences.get_event(eid))
            if not ok:
                raise SkillLearningRefused(f"experience {eid!r} refused as a source: {why}")
        if not proposer or not owner or not purpose.strip():
            raise SkillLearningRefused("proposer, owner and purpose are required")
        steps_t = tuple(steps)
        if not steps_t:
            raise SkillLearningRefused("a procedural skill needs steps")
        del executing_agent_permissions  # never copied: permissions are declared, then granted
        skill = Skill(
            id=uuid.uuid4().hex,
            purpose=purpose,
            steps=steps_t,
            tool_requirements=tuple(tool_requirements),
            permission_requirements=frozenset(permission_requirements),
            version=1,
            provenance_experience_ids=ids,
            test_cases=tuple(test_cases),
            limitations=tuple(limitations),
            owner=owner,
            proposer=proposer,
            history=(_event("proposed", proposer),),
        )
        self._skills[skill.id] = skill
        return skill

    def _put(self, skill: Skill, action: str, actor: str, detail: str = "", **changes: Any) -> Skill:
        new = replace(skill, history=skill.history + (_event(action, actor, detail),), **changes)
        self._skills[skill.id] = new
        return new

    def evaluate(self, skill_id: str, evaluator: Evaluator, held_out_task_ids: Iterable[str]) -> Skill:
        skill = self._skills[skill_id]
        if skill.status != CANDIDATE:
            raise SkillLearningRefused(f"only a candidate can be evaluated (status {skill.status})")
        held = tuple(held_out_task_ids)
        if not held:
            raise SkillLearningRefused("evaluation needs held-out tasks")
        overlap = set(held) & set(skill.provenance_experience_ids)
        if overlap:
            raise SkillLearningRefused(f"held-out tasks overlap the training experience: {sorted(overlap)}")
        report = evaluator(skill, held)
        if report.passed:
            return self._put(
                skill, "evaluated", "evaluator", f"score={report.score}", status=EVALUATED, evaluation=report
            )
        reasons = report.reasons or ("evaluation failed",)
        return self._put(
            skill,
            "evaluation_failed",
            "evaluator",
            "; ".join(reasons),
            status=REJECTED,
            evaluation=report,
            reasons=reasons,
        )

    def approve(self, skill_id: str, *, approver: str, grant: Iterable[str]) -> Skill:
        skill = self._skills[skill_id]
        if skill.status != EVALUATED:
            raise SkillLearningRefused(f"only an evaluated skill can be approved (status {skill.status})")
        if not approver or approver == skill.proposer:
            raise SkillLearningRefused("approval requires someone other than the proposer")
        granted = frozenset(grant)
        missing = skill.permission_requirements - granted
        if missing:
            raise SkillLearningRefused(f"approver did not grant required permissions: {sorted(missing)}")
        # Only what the skill declared AND the approver granted — never more.
        effective = skill.permission_requirements & granted
        return self._put(
            skill, "approved", approver, status=APPROVED, approved_by=approver, granted_permissions=effective
        )

    def reject(self, skill_id: str, *, reviewer: str, reason: str) -> Skill:
        skill = self._skills[skill_id]
        if skill.status in (APPROVED, RETIRED, REJECTED):
            raise SkillLearningRefused(f"cannot reject a skill in status {skill.status}")
        if not reason.strip():
            raise SkillLearningRefused("a rejection needs a reason")
        return self._put(skill, "rejected", reviewer, reason, status=REJECTED, reasons=skill.reasons + (reason,))

    def retire(self, skill_id: str, *, by: str, reason: str) -> Skill:
        skill = self._skills[skill_id]
        if skill.status != APPROVED:
            raise SkillLearningRefused("only an approved skill can be retired")
        return self._put(skill, "retired", by, reason, status=RETIRED, granted_permissions=frozenset())
