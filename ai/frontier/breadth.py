# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Breadth-evaluation harness across HOPEFX AI modules.

This is the only thing the platform has under the heading "AGI research", and it
is NOT AGI and does not measure general intelligence. It runs fixed, narrow
checks from several existing modules and reports how many pass, per domain. A
perfect score means those narrow checks passed, nothing more; ``is_agi`` is
always False and there is no code path that sets it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np

NOT_AGI_STATEMENT = (
    "Breadth harness over narrow HOPEFX modules. It does not measure or demonstrate "
    "general intelligence, and no AGI exists in this platform."
)


@dataclass(frozen=True)
class BreadthTask:
    name: str
    domain: str
    run: Callable[[], bool]


@dataclass(frozen=True)
class TaskOutcome:
    name: str
    domain: str
    status: str  # "pass" | "fail" | "error"
    detail: str = ""


@dataclass(frozen=True)
class BreadthReport:
    outcomes: tuple[TaskOutcome, ...]
    per_domain: dict[str, float]
    domains_covered: int
    pass_rate: float
    statement: str = NOT_AGI_STATEMENT
    is_agi: bool = field(default=False, init=False)


def evaluate(tasks: list[BreadthTask]) -> BreadthReport:
    """Run every task; an exception is recorded as ``error``, never as a pass."""
    outcomes: list[TaskOutcome] = []
    for t in tasks:
        try:
            ok = t.run()
            outcomes.append(TaskOutcome(t.name, t.domain, "pass" if ok is True else "fail"))
        except Exception as exc:  # a task's failure is data for the report
            outcomes.append(TaskOutcome(t.name, t.domain, "error", f"{type(exc).__name__}: {exc}"))
    domains: dict[str, list[bool]] = {}
    for o in outcomes:
        domains.setdefault(o.domain, []).append(o.status == "pass")
    per_domain = {d: sum(v) / len(v) for d, v in domains.items()}
    rate = sum(o.status == "pass" for o in outcomes) / len(outcomes) if outcomes else 0.0
    return BreadthReport(tuple(outcomes), per_domain, len(domains), rate)


def _arithmetic() -> bool:
    from ai.reasoning.arithmetic import check_claim

    return check_claim("(2 + 3) * 4 = 20").correct and not check_claim("7 * 6 = 41").correct


def _language() -> bool:
    from ai.nlp.extract import extract

    res = extract(
        "The Federal Reserve raised rates by 25 bps.", reference_time=datetime(2026, 1, 1, tzinfo=timezone.utc)
    )
    return len(res.entities) > 0 and len(res.quantities) > 0


def _optimisation() -> bool:
    from ai.swarm import particle_swarm

    r = particle_swarm(lambda x: float(np.sum((x - 1.0) ** 2)), [(-5, 5), (-5, 5)], seed=1)
    return r.best_value < 1e-4  # noqa: PLR2004  (convergence tolerance)


def _pattern() -> bool:
    from ai.frontier.alife import life_step

    blinker = np.zeros((5, 5), dtype=np.uint8)
    blinker[2, 1:4] = 1
    return bool(np.array_equal(life_step(life_step(blinker)), blinker))


def _perception_quantum() -> bool:
    from ai.frontier.quantum import H, Statevector

    sv = Statevector(2).apply(H, 0).cnot(0, 1)
    p = sv.probabilities()
    return bool(np.allclose(p, [0.5, 0, 0, 0.5]))


def default_suite() -> list[BreadthTask]:
    return [
        BreadthTask("arithmetic_claims", "reasoning", _arithmetic),
        BreadthTask("news_extraction", "language", _language),
        BreadthTask("swarm_minimum", "optimisation", _optimisation),
        BreadthTask("life_blinker_period", "pattern", _pattern),
        BreadthTask("bell_state", "simulation", _perception_quantum),
    ]
