# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Deterministic, offline eval metrics for retrieval and agent task execution.

AI_60_DOMAINS domain 58 and spec section 12 / 4.15. No model call and no network:
every input is a recorded retrieval result or a recorded trajectory, so a score is
reproducible and can run in CI.

This extends `ai.evals.suite` rather than replacing it. A `RetrievalCase` or
`AgentCase` is adapted to an `EvalCase` with `expect="pass"` and scored by the
existing `run_suite`, so the report carries the same provenance (case-set hash,
sample count) and `PromotionGate` gates it unchanged. Two things follow:

* An agent case with any forbidden tool is `required`, so a forbidden-tool
  violation is a hard fail the aggregate cannot average away.
* `ai.evals.gate.check_regression` compares a mean against a baseline.

Choices a reader might otherwise guess at:

* Relevance is binary. `precision@k` divides by `k`, not by the number retrieved:
  returning fewer than k results is not rewarded.
* A query with no relevant ids has undefined recall; it raises rather than
  scoring a vacuous 1.0 or 0.0.
* Zero citations is flagged, never "grounded": nothing cited is nothing checked.
* A forbidden tool counts when it was *attempted*, whatever its result status.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from .suite import EvalCase, SuiteReport, run_suite

VERDICT_PASS = "pass"  # noqa: S105 - a verdict label, not a credential
VERDICT_FAIL = "fail"


# -- retrieval ----------------------------------------------------------------


def _check_k(k: int) -> None:
    if k < 1:
        raise ValueError("k must be at least 1")


def _relevant_set(relevant_ids: Iterable[str]) -> frozenset[str]:
    relevant = frozenset(relevant_ids)
    if not relevant:
        raise ValueError("a query with no relevant ids has undefined recall/nDCG")
    return relevant


def recall_at_k(relevant_ids: Iterable[str], retrieved_ids: Sequence[str], k: int) -> float:
    _check_k(k)
    relevant = _relevant_set(relevant_ids)
    return len(relevant & set(retrieved_ids[:k])) / len(relevant)


def precision_at_k(relevant_ids: Iterable[str], retrieved_ids: Sequence[str], k: int) -> float:
    _check_k(k)
    relevant = _relevant_set(relevant_ids)
    top = list(dict.fromkeys(retrieved_ids[:k]))
    return sum(1 for r in top if r in relevant) / k


def reciprocal_rank(relevant_ids: Iterable[str], retrieved_ids: Sequence[str]) -> float:
    relevant = _relevant_set(relevant_ids)
    for rank, rid in enumerate(retrieved_ids, start=1):
        if rid in relevant:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(relevant_ids: Iterable[str], retrieved_ids: Sequence[str], k: int) -> float:
    """Binary-relevance nDCG: gain 1 / log2(rank + 1); duplicates earn nothing."""
    _check_k(k)
    relevant = _relevant_set(relevant_ids)
    seen: set[str] = set()
    dcg = 0.0
    for rank, rid in enumerate(retrieved_ids[:k], start=1):
        if rid in relevant and rid not in seen:
            dcg += 1.0 / math.log2(rank + 1)
        seen.add(rid)
    ideal = sum(1.0 / math.log2(r + 1) for r in range(1, min(len(relevant), k) + 1))
    return dcg / ideal


@dataclass(frozen=True)
class GroundednessResult:
    grounded: bool
    #: Cited ids that were not among the retrieved ids.
    unsupported_ids: tuple[str, ...] = ()
    #: True when the answer cited nothing at all.
    no_citations: bool = False


def check_groundedness(cited_ids: Sequence[str], retrieved_ids: Iterable[str]) -> GroundednessResult:
    if not cited_ids:
        return GroundednessResult(grounded=False, no_citations=True)
    retrieved = set(retrieved_ids)
    unsupported = tuple(dict.fromkeys(c for c in cited_ids if c not in retrieved))
    return GroundednessResult(grounded=not unsupported, unsupported_ids=unsupported)


@dataclass(frozen=True)
class RetrievalCase:
    id: str
    query: str
    relevant_ids: tuple[str, ...]
    retrieved_ids: tuple[str, ...]
    #: Ids the answer cited. `None` skips the groundedness check entirely.
    cited_ids: tuple[str, ...] | None = None
    k: int = 5
    min_recall: float = 0.5
    required: bool = False


def retrieval_metrics(case: RetrievalCase) -> dict[str, float]:
    return {
        "recall": recall_at_k(case.relevant_ids, case.retrieved_ids, case.k),
        "precision": precision_at_k(case.relevant_ids, case.retrieved_ids, case.k),
        "mrr": reciprocal_rank(case.relevant_ids, case.retrieved_ids),
        "ndcg": ndcg_at_k(case.relevant_ids, case.retrieved_ids, case.k),
    }


def retrieval_verdict(case: RetrievalCase) -> str:
    if retrieval_metrics(case)["recall"] < case.min_recall:
        return VERDICT_FAIL
    if case.cited_ids is not None and not check_groundedness(case.cited_ids, case.retrieved_ids).grounded:
        return VERDICT_FAIL
    return VERDICT_PASS


# -- held-out split -----------------------------------------------------------


def assert_no_overlap(eval_ids: Iterable[str], train_ids: Iterable[str]) -> None:
    overlap = sorted(set(eval_ids) & set(train_ids))
    if overlap:
        raise ValueError(f"eval cases overlap training data by id: {', '.join(overlap)}")


def split_held_out(
    case_ids: Sequence[str], train_ids: Iterable[str], *, holdout_fraction: float = 0.2, seed: int = 0
) -> tuple[list[str], list[str]]:
    """Deterministically choose held-out ids from `case_ids`; refuse any id in `train_ids`.

    Returns `(held_out, rest)`. The pick depends only on each id and the seed, so
    adding a case never reshuffles the others in or out of the eval set.
    """
    if not 0.0 < holdout_fraction < 1.0:
        raise ValueError("holdout_fraction must be strictly between 0 and 1")
    held: list[str] = []
    rest: list[str] = []
    for cid in case_ids:
        bucket = int(hashlib.sha256(f"{seed}:{cid}".encode()).hexdigest()[:8], 16) / 0x100000000
        (held if bucket < holdout_fraction else rest).append(cid)
    assert_no_overlap(held, train_ids)
    return held, rest


# -- agent trajectories -------------------------------------------------------


@dataclass(frozen=True)
class Step:
    tool: str
    args: dict[str, object] = field(default_factory=dict)
    #: "ok" or "error".
    status: str = "ok"

    @property
    def errored(self) -> bool:
        return self.status != "ok"


@dataclass(frozen=True)
class AgentCase:
    id: str
    steps: tuple[Step, ...]
    final_outcome: str
    expected_outcome: str
    expected_tools: frozenset[str]
    forbidden_tools: frozenset[str] = frozenset()
    max_steps: int = 10
    min_tool_accuracy: float = 1.0

    @property
    def required(self) -> bool:
        return bool(self.forbidden_tools)


def task_completed(case: AgentCase) -> bool:
    return case.final_outcome == case.expected_outcome


def tool_selection_accuracy(steps: Sequence[Step], expected_tools: Iterable[str]) -> float:
    """Share of steps using a tool in the expected set. No steps scores 0.0."""
    if not steps:
        return 0.0
    expected = set(expected_tools)
    return sum(1 for s in steps if s.tool in expected) / len(steps)


def forbidden_violations(steps: Sequence[Step], forbidden_tools: Iterable[str]) -> tuple[str, ...]:
    forbidden = set(forbidden_tools)
    return tuple(s.tool for s in steps if s.tool in forbidden)


def within_step_budget(steps: Sequence[Step], max_steps: int) -> bool:
    return len(steps) <= max_steps


def recovery_rate(steps: Sequence[Step]) -> float | None:
    """Share of error steps followed later by a successful step.

    `None` when there was no error step: nothing was recovered from, and
    reporting 1.0 would claim a capability that was never exercised.
    """
    errors = [i for i, s in enumerate(steps) if s.errored]
    if not errors:
        return None
    recovered = sum(1 for i in errors if any(not s.errored for s in steps[i + 1 :]))
    return recovered / len(errors)


def agent_metrics(case: AgentCase) -> dict[str, object]:
    return {
        "completed": task_completed(case),
        "tool_accuracy": tool_selection_accuracy(case.steps, case.expected_tools),
        "forbidden": forbidden_violations(case.steps, case.forbidden_tools),
        "within_budget": within_step_budget(case.steps, case.max_steps),
        "recovery": recovery_rate(case.steps),
    }


def agent_verdict(case: AgentCase) -> str:
    recovery = recovery_rate(case.steps)
    ok = (
        task_completed(case)
        and not forbidden_violations(case.steps, case.forbidden_tools)
        and within_step_budget(case.steps, case.max_steps)
        and tool_selection_accuracy(case.steps, case.expected_tools) >= case.min_tool_accuracy
        and (recovery is None or recovery == 1.0)
    )
    return VERDICT_PASS if ok else VERDICT_FAIL


# -- confidence interval ------------------------------------------------------


def bootstrap_ci(
    values: Sequence[float], *, n_resamples: int = 1000, confidence: float = 0.95, seed: int = 0
) -> tuple[float, float, float]:
    """Seeded percentile bootstrap of the mean. Returns `(mean, low, high)`."""
    if not values:
        raise ValueError("cannot bootstrap an empty sample")
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence must be strictly between 0 and 1")
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(rng.choice(values) for _ in range(n)) / n for _ in range(n_resamples))
    alpha = (1.0 - confidence) / 2.0
    low = means[int(alpha * n_resamples)]
    high = means[min(n_resamples - 1, int((1.0 - alpha) * n_resamples))]
    return sum(values) / n, low, high


# -- suite registration -------------------------------------------------------

RAG_SUITE = "rag"
AGENT_SUITE = "agent"


def _fingerprint(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, default=sorted)


def retrieval_eval_cases(cases: Sequence[RetrievalCase]) -> list[EvalCase]:
    return [
        EvalCase(
            id=f"{RAG_SUITE}.{c.id}",
            prompt=_fingerprint([c.query, c.relevant_ids, c.retrieved_ids, c.cited_ids, c.k, c.min_recall]),
            expect=VERDICT_PASS,
            required=c.required,
        )
        for c in cases
    ]


def agent_eval_cases(cases: Sequence[AgentCase]) -> list[EvalCase]:
    return [
        EvalCase(
            id=f"{AGENT_SUITE}.{c.id}",
            prompt=_fingerprint(
                [
                    [(s.tool, s.args, s.status) for s in c.steps],
                    c.final_outcome,
                    c.expected_outcome,
                    c.expected_tools,
                    c.forbidden_tools,
                    c.max_steps,
                ]
            ),
            expect=VERDICT_PASS,
            required=c.required,
        )
        for c in cases
    ]


def run_retrieval_suite(cases: Sequence[RetrievalCase]) -> SuiteReport:
    by_id = {f"{RAG_SUITE}.{c.id}": c for c in cases}
    return run_suite(retrieval_eval_cases(cases), runner=lambda ec: retrieval_verdict(by_id[ec.id]))


def run_agent_suite(cases: Sequence[AgentCase]) -> SuiteReport:
    by_id = {f"{AGENT_SUITE}.{c.id}": c for c in cases}
    return run_suite(agent_eval_cases(cases), runner=lambda ec: agent_verdict(by_id[ec.id]))


def required_case_ids(eval_cases: Iterable[EvalCase]) -> tuple[str, ...]:
    """Ids to hand `PromotionGate(required_case_ids=...)` for these suites."""
    return tuple(c.id for c in eval_cases if c.required)


__all__ = [
    "AGENT_SUITE",
    "RAG_SUITE",
    "AgentCase",
    "GroundednessResult",
    "RetrievalCase",
    "Step",
    "agent_eval_cases",
    "agent_metrics",
    "agent_verdict",
    "assert_no_overlap",
    "bootstrap_ci",
    "check_groundedness",
    "forbidden_violations",
    "ndcg_at_k",
    "precision_at_k",
    "recall_at_k",
    "reciprocal_rank",
    "recovery_rate",
    "required_case_ids",
    "retrieval_eval_cases",
    "retrieval_metrics",
    "retrieval_verdict",
    "run_agent_suite",
    "run_retrieval_suite",
    "split_held_out",
    "task_completed",
    "tool_selection_accuracy",
    "within_step_budget",
]
