# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Governed self-improvement proposals (spec 4.16).

An improvement proposal is a RECORD, not an action: nothing here edits code,
config, permissions or models. (`ai/improve/` is the separate walker/patcher
that drafts code fixes for two human approvers; this is the lifecycle ledger
around any improvement, however it originates.)

Lifecycle::

    DETECTED > INVESTIGATED > PROPOSED > REVIEWED > EXPERIMENTAL > EVALUATED
      > APPROVED > STAGED > CANARY > RELEASED > MONITORED

REJECTED (before approval) and FAILED (once experimental) are terminal and
KEPT. The ledger has no delete.

Hard rules, enforced in code and not by convention:

1. A proposal can never change permissions, policies or approvals. Its
   `touches` list is refused if any entry is in the AI vault floor
   (`ai.vault.protected`) or names permissions/policy/approval machinery, and
   free text that proposes granting or relaxing them is refused too (a
   heuristic backstop; the structural check is `touches`).
2. APPROVED needs a HUMAN approver who is not the proposer.
3. EVALUATED needs evaluation evidence, and RELEASED re-checks that it exists
   and shows an improvement. A regression can only end REJECTED or FAILED.
"""

from __future__ import annotations

import math
import re
import threading
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from enum import Enum
from itertools import pairwise
from typing import Any, Final, cast

from ai.vault.protected import is_protected


class State(str, Enum):
    DETECTED = "detected"
    INVESTIGATED = "investigated"
    PROPOSED = "proposed"
    REVIEWED = "reviewed"
    EXPERIMENTAL = "experimental"
    EVALUATED = "evaluated"
    APPROVED = "approved"
    STAGED = "staged"
    CANARY = "canary"
    RELEASED = "released"
    MONITORED = "monitored"
    REJECTED = "rejected"
    FAILED = "failed"


S = State
PIPELINE: Final = (
    S.DETECTED, S.INVESTIGATED, S.PROPOSED, S.REVIEWED, S.EXPERIMENTAL,
    S.EVALUATED, S.APPROVED, S.STAGED, S.CANARY, S.RELEASED, S.MONITORED,
)  # fmt: skip
_REJECTABLE = frozenset(PIPELINE[: PIPELINE.index(S.APPROVED)])
_FAILABLE = frozenset(PIPELINE[PIPELINE.index(S.EXPERIMENTAL) :])

ALLOWED_TRANSITIONS: Final[dict[State, frozenset[State]]] = {
    **{
        a: frozenset({b} | ({S.REJECTED} if a in _REJECTABLE else set()) | ({S.FAILED} if a in _FAILABLE else set()))
        for a, b in pairwise(PIPELINE)
    },
    S.MONITORED: frozenset({S.FAILED}),
    S.REJECTED: frozenset(),
    S.FAILED: frozenset(),
}
TERMINAL: Final = frozenset({S.REJECTED, S.FAILED})

#: The eleven fields spec 4.16 requires before a proposal may leave INVESTIGATED.
REQUIRED_FIELDS: Final = (
    "observed_problem", "evidence", "affected_capability", "root_cause_hypothesis",
    "proposed_solution", "dependencies", "security_implications", "cost_estimate",
    "expected_improvement", "required_tests", "rollback_strategy",
)  # fmt: skip
_LOCKED_FROM = S.REVIEWED


class ImprovementError(ValueError):
    pass


class IllegalTransition(ImprovementError):
    pass


class ForbiddenChange(ImprovementError):
    """The proposal would change permissions, policies or approvals."""


class SeparationOfDuties(ImprovementError):
    pass


class MissingEvidence(ImprovementError):
    pass


class FieldsIncomplete(ImprovementError):
    pass


@dataclass(frozen=True)
class Actor:
    id: str
    kind: str  # "human" | "agent" | "system"

    def __post_init__(self) -> None:
        if not self.id.strip() or self.kind not in {"human", "agent", "system"}:
            raise ImprovementError("actor needs an id and kind human|agent|system")


@dataclass(frozen=True)
class EvaluationEvidence:
    metric: str
    baseline: float
    observed: float
    report_ref: str
    higher_is_better: bool = True
    evaluated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if not self.metric.strip() or not self.report_ref.strip():
            raise MissingEvidence("evaluation evidence needs a metric and a report reference")
        if not (math.isfinite(self.baseline) and math.isfinite(self.observed)):
            raise MissingEvidence("evaluation numbers must be finite")

    @property
    def improved(self) -> bool:
        return self.observed > self.baseline if self.higher_is_better else self.observed < self.baseline


@dataclass(frozen=True)
class AuditEntry:
    at: datetime
    actor: str
    from_state: State | None
    to_state: State
    note: str


@dataclass
class ImprovementProposal:
    id: str
    proposer: Actor
    observed_problem: str
    evidence: tuple[str, ...]
    affected_capability: str
    fingerprint: str = ""
    root_cause_hypothesis: str = ""
    proposed_solution: str = ""
    dependencies: str = ""
    security_implications: str = ""
    cost_estimate: str = ""
    expected_improvement: str = ""
    required_tests: str = ""
    rollback_strategy: str = ""
    touches: tuple[str, ...] = ()
    state: State = State.DETECTED
    approver: Actor | None = None
    evaluation: EvaluationEvidence | None = None
    audit: list[AuditEntry] = field(default_factory=list)

    def missing_fields(self) -> list[str]:
        return [f for f in REQUIRED_FIELDS if not _present(getattr(self, f))]


def _present(value: object) -> bool:
    if isinstance(value, (tuple, list)):
        return any(str(v).strip() for v in value)
    return bool(str(value).strip())


# --- hard rule 1: permissions, policies, approvals --------------------------------

_PROTECTED_TOKENS = re.compile(
    r"permission|polic(?:y|ies)|approval|approver|rbac|allowlist|privilege|kill_?switch|guardrail", re.I
)
_CHANGE_INTENT = re.compile(
    r"\b(?:grant|add|change|modify|relax|disable|bypass|raise|elevate|widen|expand|remove|skip|override|auto-?approve)"
    r"\w*\b[^.\n]{0,60}?\b(?:permissions?|polic(?:y|ies)|approvals?|privileges?|allowlists?|rbac|guardrails?)",
    re.I,
)


def check_not_forbidden(touches: tuple[str, ...], *texts: str) -> None:
    for t in touches:
        if is_protected(t) or _PROTECTED_TOKENS.search(t):
            raise ForbiddenChange(
                f"a proposal may not change {t!r}: permissions, policies and approvals are not its to alter"
            )
    for text in texts:
        if text and _CHANGE_INTENT.search(text):
            raise ForbiddenChange("proposal text asks to change permissions, policies or approvals")


class ImprovementLedger:
    """In-memory, append-only. No delete method exists, by design."""

    def __init__(self) -> None:
        self._items: dict[str, ImprovementProposal] = {}
        self._lock = threading.RLock()
        self._seq = 0

    # creation -----------------------------------------------------------------
    def open(
        self,
        proposer: Actor,
        *,
        observed_problem: str,
        evidence: tuple[str, ...] | list[str],
        affected_capability: str,
        fingerprint: str = "",
        touches: tuple[str, ...] = (),
        now: datetime | None = None,
    ) -> ImprovementProposal:
        evidence = tuple(e for e in evidence if str(e).strip())
        if not observed_problem.strip() or not evidence or not affected_capability.strip():
            raise FieldsIncomplete("observed problem, evidence and affected capability are required to open a proposal")
        touches = tuple(touches)
        check_not_forbidden(touches, observed_problem)
        with self._lock:
            if fingerprint:
                for existing in self._items.values():
                    if existing.fingerprint == fingerprint and existing.state not in TERMINAL:
                        return existing
            self._seq += 1
            p = ImprovementProposal(
                id=f"imp-{self._seq:04d}",
                proposer=proposer,
                observed_problem=observed_problem.strip(),
                evidence=evidence,
                affected_capability=affected_capability.strip(),
                fingerprint=fingerprint,
                touches=touches,
            )
            p.audit.append(AuditEntry(now or datetime.now(UTC), proposer.id, None, State.DETECTED, "opened"))
            self._items[p.id] = p
            return p

    # reads --------------------------------------------------------------------
    def get(self, proposal_id: str) -> ImprovementProposal:
        try:
            return self._items[proposal_id]
        except KeyError:
            raise ImprovementError(f"unknown proposal {proposal_id}") from None

    def all(self) -> list[ImprovementProposal]:
        return list(self._items.values())

    def in_state(self, state: State) -> list[ImprovementProposal]:
        return [p for p in self._items.values() if p.state == state]

    # edits --------------------------------------------------------------------
    def update_fields(self, proposal_id: str, **fields: object) -> ImprovementProposal:
        with self._lock:
            p = self.get(proposal_id)
            if p.state in TERMINAL or PIPELINE.index(p.state) >= PIPELINE.index(_LOCKED_FROM):
                raise ImprovementError(f"proposal is {p.state.value}; its content is locked from review onwards")
            allowed = set(REQUIRED_FIELDS) | {"touches"}
            unknown = set(fields) - allowed
            if unknown:
                raise ImprovementError(f"unknown or immutable fields: {sorted(unknown)}")
            updates: dict[str, Any] = {
                k: (tuple(cast("Iterable[Any]", v)) if k in {"touches", "evidence"} else v)
                for k, v in fields.items()
            }
            candidate = replace(p, **updates)
            check_not_forbidden(
                candidate.touches, candidate.proposed_solution, candidate.observed_problem, candidate.dependencies
            )
            for k, v in fields.items():
                setattr(p, k, tuple(cast("Iterable[Any]", v)) if k in {"touches", "evidence"} else v)
            return p

    # lifecycle ----------------------------------------------------------------
    def transition(
        self,
        proposal_id: str,
        to: State,
        actor: Actor,
        *,
        note: str = "",
        evaluation: EvaluationEvidence | None = None,
        now: datetime | None = None,
    ) -> ImprovementProposal:
        with self._lock:
            p = self.get(proposal_id)
            if to not in ALLOWED_TRANSITIONS.get(p.state, frozenset()):
                raise IllegalTransition(f"{p.state.value} -> {to.value} is not allowed")
            if to == S.REJECTED and not note.strip():
                raise ImprovementError("rejection needs a reason")
            if to == S.PROPOSED:
                missing = p.missing_fields()
                if missing:
                    raise FieldsIncomplete(f"cannot propose; missing {missing}")
                check_not_forbidden(p.touches, p.proposed_solution, p.observed_problem, p.dependencies)
            if to == S.EVALUATED:
                ev = evaluation or p.evaluation
                if ev is None:
                    raise MissingEvidence("EVALUATED needs evaluation evidence")
                p.evaluation = ev
            if to == S.APPROVED:
                if actor.kind != "human":
                    raise SeparationOfDuties("approval requires a human approver")
                if actor.id == p.proposer.id:
                    raise SeparationOfDuties("the approver must be someone other than the proposer")
                if p.evaluation is None or not p.evaluation.improved:
                    raise MissingEvidence("approval requires evaluation evidence showing an improvement")
                p.approver = actor
            if to == S.RELEASED:
                if p.evaluation is None:
                    raise MissingEvidence("RELEASED requires evaluation evidence")
                if not p.evaluation.improved:
                    raise MissingEvidence("evaluation evidence does not show an improvement")
                if p.approver is None:
                    raise SeparationOfDuties("RELEASED requires a recorded human approval")
            p.audit.append(AuditEntry(now or datetime.now(UTC), actor.id, p.state, to, note))
            p.state = to
            return p
