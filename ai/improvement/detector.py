# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Open DETECTED proposals from the 60-domain register and eval baselines.

Read-only on its inputs: it reads the register and the baselines it is handed,
and writes only to the `ImprovementLedger` it is given. It never advances a
proposal past DETECTED, never runs an evaluation, never edits the register.

Regression test is `ai.evals.gate.check_regression` (reused, so "regressed" has
one definition). A proposal the ledger refuses (e.g. its text asks to change
permissions) is reported in `refused`, not dropped silently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ai.evals.gate import PromotionRefused, check_regression
from ai.improvement.domains import load_domains
from ai.improvement.proposal import Actor, ForbiddenChange, ImprovementLedger, ImprovementProposal

DETECTOR = Actor("improvement-detector", "system")
DEFAULT_GAP_STATUSES = frozenset({"NOT_IMPLEMENTED", "PLANNED", "BLOCKED"})


@dataclass(frozen=True)
class EvalBaseline:
    metric: str
    capability: str
    baseline: float
    current: float
    max_drop: float = 0.0
    source: str = ""  # where the numbers came from (report path / run id)


@dataclass
class DetectionResult:
    opened: list[ImprovementProposal] = field(default_factory=list)
    refused: list[tuple[str, str]] = field(default_factory=list)
    already_open: int = 0


def detect(
    ledger: ImprovementLedger,
    *,
    register_path: str | Path | None = None,
    baselines: list[EvalBaseline] | None = None,
    gap_statuses: frozenset[str] = DEFAULT_GAP_STATUSES,
    include_partial: bool = False,
) -> DetectionResult:
    result = DetectionResult()
    statuses = set(gap_statuses) | ({"PARTIALLY_IMPLEMENTED"} if include_partial else set())

    def _open(fingerprint: str, problem: str, evidence: list[str], capability: str) -> None:
        before = len(ledger.all())
        try:
            p = ledger.open(
                DETECTOR, observed_problem=problem, evidence=evidence, affected_capability=capability,
                fingerprint=fingerprint,
            )  # fmt: skip
        except ForbiddenChange as exc:
            result.refused.append((fingerprint, str(exc)))
            return
        if len(ledger.all()) > before:
            result.opened.append(p)
        else:
            result.already_open += 1

    for entry in load_domains(register_path):
        if entry.status in statuses:
            _open(
                f"gap:{entry.id}",
                f"Domain {entry.id} '{entry.title}' is {entry.status}: {entry.gap or 'no gap recorded'}",
                [f"docs/ai/specs/AI_60_DOMAINS.toml#{entry.id}", *entry.evidence],
                entry.title,
            )

    for b in baselines or []:
        try:
            check_regression(b.current, b.baseline, max_drop=b.max_drop, metric=b.metric)
        except PromotionRefused as exc:
            _open(
                f"regression:{b.metric}",
                f"Metric {b.metric} regressed: {exc}",
                [b.source or f"baseline={b.baseline} current={b.current}"],
                b.capability,
            )
    return result
