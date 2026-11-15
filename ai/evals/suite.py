# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A scored eval suite: test inputs, a response, an evaluation, a score.

Spec §3 concept 6 asks for exactly that chain, and §12 makes the resulting score
a promotion gate. This module produces the score; `ai.evals.gate` decides what
it permits.
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EvalCase:
    """One test input and what a correct answer looks like."""

    id: str
    prompt: str
    expect: str
    #: When True, this case must pass for promotion regardless of the aggregate.
    required: bool = False

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("an eval case needs an id")


@dataclass(frozen=True)
class EvalProvenance:
    """What a score is a score *of*.

    The report carried `score/total/passed/failed_case_ids/ran_at` and nothing
    else, so a fresh 0.95 was interchangeable with any other fresh 0.95: a run
    against vendor A authorised promoting vendor B, and a run over six cases was
    indistinguishable from a run over one. `case_set_hash` and `samples` are
    computed here, not declared by the caller — they are facts about the run.
    The rest is filled in by whoever knows it, and stays `None` when nobody does.

    Absent is not default. `candidate=None` means "this report does not name a
    candidate", which is exactly what a bound gate has to refuse rather than
    treat as a wildcard.
    """

    #: SHA-256 over the ordered case ids and their expected answers.
    case_set_hash: str
    #: Cases actually executed. Zero is possible and is not a passing sample.
    samples: int
    #: The model that served the answers, when the gateway reports one.
    served_model: str | None = None
    #: Every provider leg attempted, in order — the chain, not just the winner.
    provider_chain: tuple[str, ...] = ()
    #: The candidate this report is evidence about, when the caller names one.
    candidate: str | None = None
    #: Artifact/version identity of that candidate, when the caller has it.
    artifact_digest: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "case_set_hash": self.case_set_hash,
            "samples": self.samples,
            "served_model": self.served_model,
            "provider_chain": list(self.provider_chain),
            "candidate": self.candidate,
            "artifact_digest": self.artifact_digest,
        }

    @property
    def is_bound(self) -> bool:
        """Whether this report names the candidate it is evidence about."""
        return bool(self.candidate)


def case_set_hash(cases: list[EvalCase]) -> str:
    """A stable digest of the suite that produced a score."""
    digest = hashlib.sha256()
    for case in cases:
        digest.update(f"{case.id}\x1f{case.expect}\x1f{int(case.required)}\x1e".encode())
    return digest.hexdigest()


@dataclass(frozen=True)
class SuiteReport:
    score: float
    total: int
    passed: int
    failed_case_ids: tuple[str, ...] = field(default_factory=tuple)
    ran_at: float = field(default_factory=time.time)
    #: What was scored. `None` on a report built by hand in a test or by an
    #: older stored payload — a bound gate refuses that rather than guessing.
    provenance: EvalProvenance | None = None

    def with_provenance(self, provenance: EvalProvenance | None) -> SuiteReport:
        return replace(self, provenance=provenance)


def run_suite(cases: list[EvalCase], *, runner: Callable[[EvalCase], str]) -> SuiteReport:
    """Run every case and score the result.

    A runner that raises marks its case FAILED rather than aborting the suite: a
    model being unavailable is a result about that model, and a suite that dies
    on the first error produces no score at all -- which the gate would then
    have to treat as "no evidence", losing the information that the other cases
    passed.

    An empty suite scores 0.0, not 1.0. Nothing having failed is not the same as
    everything having passed, and a vacuous 1.0 would let an unpopulated suite
    authorise a promotion.
    """
    if not cases:
        logger.warning("ai.evals: suite is empty; scoring 0.0 rather than a vacuous 1.0")
        return SuiteReport(
            score=0.0,
            total=0,
            passed=0,
            provenance=EvalProvenance(case_set_hash=case_set_hash([]), samples=0),
        )

    failed: list[str] = []
    for case in cases:
        try:
            answer = runner(case)
        except Exception as exc:  # a dead model is a result, not a crash
            logger.warning("ai.evals: case %s raised: %s", case.id, exc)
            failed.append(case.id)
            continue
        if str(answer).strip() != case.expect.strip():
            failed.append(case.id)

    passed = len(cases) - len(failed)
    return SuiteReport(
        score=passed / len(cases),
        total=len(cases),
        passed=passed,
        failed_case_ids=tuple(failed),
        provenance=EvalProvenance(case_set_hash=case_set_hash(cases), samples=len(cases)),
    )


__all__ = ["EvalCase", "EvalProvenance", "SuiteReport", "case_set_hash", "run_suite"]
