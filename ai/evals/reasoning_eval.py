# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Reasoning evaluation (crosswalk 3.9.04).

Scores a worked solution on two axes, separately: is the FINAL answer right,
and is every checkable STEP right. A step of the form ``<expr> = <number>`` is
recomputed exactly by ``ai.reasoning.arithmetic``; other steps are counted as
unchecked rather than assumed valid. A right answer reached through a wrong
step is reported as such ("lucky"), because outcome-only scoring rewards it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

from ai.reasoning.arithmetic import ArithmeticError_, check_claim


@dataclass(frozen=True)
class SolutionScore:
    final_correct: bool
    steps_checked: int
    steps_wrong: int
    steps_unchecked: int
    first_wrong_step: int | None

    @property
    def lucky(self) -> bool:
        return self.final_correct and self.steps_wrong > 0


def score_solution(
    steps: Sequence[str], final_answer: str, expected: str | Fraction, *, abs_tolerance: str = "0"
) -> SolutionScore:
    checked = wrong = unchecked = 0
    first: int | None = None
    for i, step in enumerate(steps):
        try:
            res = check_claim(step, abs_tolerance=Fraction(abs_tolerance))
        except (ArithmeticError_, ZeroDivisionError, ValueError):
            unchecked += 1
            continue
        checked += 1
        if not res.correct:
            wrong += 1
            first = i if first is None else first
    try:
        final_ok = abs(Fraction(str(final_answer).strip()) - Fraction(str(expected))) <= Fraction(abs_tolerance)
    except (ValueError, ZeroDivisionError):
        final_ok = str(final_answer).strip() == str(expected).strip()
    return SolutionScore(final_ok, checked, wrong, unchecked, first)


def aggregate(scores: Sequence[SolutionScore]) -> dict[str, float]:
    if not scores:
        raise ValueError("no scores")
    n = len(scores)
    return {
        "final_accuracy": sum(s.final_correct for s in scores) / n,
        "fully_valid": sum(s.final_correct and s.steps_wrong == 0 for s in scores) / n,
        "lucky_rate": sum(s.lucky for s in scores) / n,
        "n": float(n),
    }
