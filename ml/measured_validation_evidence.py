# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Measure the evidence :class:`ResearchValidationEvidence` used to assume.

Why this module exists
======================
`ml/research_validation_gate.py` defines a fail-closed gate over five
booleans — replay, walk-forward, leakage, slippage costs, model quality — and
refuses to activate a candidate unless all five hold. The gate is correct.

The problem is upstream of it: nothing in the repository *computes* those
booleans. Every call site passes literal ``True``. The unit tests do the same,
which is how a gate over five hardcoded booleans can have 100% coverage and
still never have prevented anything.

This module turns measured evidence into those booleans, and — more importantly
— refuses to turn *absent* evidence into them. Each check has three outcomes:

    passed    the measurement was made and cleared the bar
    failed    the measurement was made and did not clear the bar
    unmeasured  no measurement was supplied, so nothing can be cleared

``unmeasured`` maps to ``False`` at the gate, because the gate is fail-closed
and "we did not check" must not read as "we checked and it was fine".

The distinction still matters for the report: an operator needs to know whether
a candidate was rejected because it lost money or because nobody measured it.
:func:`assess_candidate` returns both the gate evidence and the reasons.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from ml.multiple_testing import (
    assess_model_family,
    benjamini_hochberg,
    holm_bonferroni,
)
from ml.research_validation_gate import (
    ResearchValidationEvidence,
    evaluate_research_validation,
)

#: Sharpe gate thresholds, matching `ml/train_advanced.py`'s recorded gate.
MIN_TRADES = 600
MAX_SHARPE_SE = 0.10
MIN_NET_EXPECTANCY_BPS = 0.0

CheckOutcome = str  # "passed" | "failed" | "unmeasured"


@dataclass(frozen=True)
class Check:
    """One gate check and the measurement behind it."""

    name: str
    outcome: CheckOutcome
    detail: str
    measured: Mapping[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        """Fail-closed: only an explicit pass counts."""
        return self.outcome == "passed"

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "outcome": self.outcome,
            "detail": self.detail,
            "measured": dict(self.measured),
        }


def _check_from_evidence(
    name: str,
    evidence: Mapping[str, Any] | None,
    *,
    pass_condition,
    description: str,
) -> Check:
    """Build a Check from an optional measurement, never inventing one."""
    if evidence is None:
        return Check(
            name=name,
            outcome="unmeasured",
            detail=f"{description} was not supplied; an unmeasured check cannot clear a fail-closed gate",
        )
    try:
        ok = bool(pass_condition(evidence))
    except Exception as exc:  # noqa: BLE001 - a broken predicate is a failed check
        return Check(
            name=name,
            outcome="failed",
            detail=f"{description} could not be evaluated: {exc}",
            measured=dict(evidence),
        )
    return Check(
        name=name,
        outcome="passed" if ok else "failed",
        detail=description if ok else f"{description} did not clear the bar",
        measured=dict(evidence),
    )


def replay_check(replay: Mapping[str, Any] | None) -> Check:
    """A deterministic replay reproduced the reported result."""
    return _check_from_evidence(
        "replay",
        replay,
        pass_condition=lambda e: bool(e.get("deterministic"))
        and bool(e.get("matches_reported", False)),
        description="deterministic replay matching the reported result",
    )


def walk_forward_check(walk_forward: Mapping[str, Any] | None) -> Check:
    """Walk-forward produced at least one out-of-sample fold that held up."""
    def _passes(evidence: Mapping[str, Any]) -> bool:
        folds = int(evidence.get("n_folds") or 0)
        oos = int(evidence.get("n_oos_folds") or 0)
        return folds >= 2 and oos >= 1 and bool(evidence.get("oos_positive", False))

    return _check_from_evidence(
        "walk_forward",
        walk_forward,
        pass_condition=_passes,
        description="walk-forward with at least one positive out-of-sample fold",
    )


def leakage_check(leakage: Mapping[str, Any] | None) -> Check:
    """No contamination was detected between train and evaluation windows."""
    return _check_from_evidence(
        "leakage_check",
        leakage,
        pass_condition=lambda e: bool(e.get("checked", False))
        and not bool(e.get("contaminated", True)),
        description="no train/evaluation contamination detected",
    )


def cost_check(costs: Mapping[str, Any] | None) -> Check:
    """Net expectancy is positive *after* costs, with enough trades to say so.

    This is the check the old gate assumed. It requires a measured
    ``net_expectancy_bps`` and a trade count; a bar-level accuracy figure cannot
    satisfy it, because accuracy does not know what a round trip costs.
    """
    def _passes(evidence: Mapping[str, Any]) -> bool:
        net = evidence.get("net_expectancy_bps")
        trades = int(evidence.get("n_trades") or 0)
        if net is None or trades < MIN_TRADES:
            return False
        return float(net) > MIN_NET_EXPECTANCY_BPS

    return _check_from_evidence(
        "slippage_costs",
        costs,
        pass_condition=_passes,
        description=(
            f"positive net expectancy after costs over at least {MIN_TRADES} trades"
        ),
    )


def quality_check(quality: Mapping[str, Any] | None) -> Check:
    """Statistical quality: Sharpe with SE, and survival of multiple testing.

    Requires the Sharpe's standard error to be within the recorded bar and at
    least one multiple-testing correction to have been applied across the family.
    A model measured in isolation cannot satisfy the second half, which is the
    point: significance claimed without a family is significance presumed.
    """
    def _passes(evidence: Mapping[str, Any]) -> bool:
        se = evidence.get("sharpe_se")
        if se is None or float(se) > MAX_SHARPE_SE:
            return False
        family = evidence.get("family")
        if not isinstance(family, Mapping):
            return False
        return bool(family.get("surviving_benjamini_hochberg")) or bool(
            family.get("surviving_holm_bonferroni")
        )

    return _check_from_evidence(
        "model_quality",
        quality,
        pass_condition=_passes,
        description=(
            f"Sharpe standard error <= {MAX_SHARPE_SE} and survival of a "
            "multiple-testing correction across the model family"
        ),
    )


@dataclass(frozen=True)
class CandidateAssessment:
    """The measured evidence for one candidate, and what the gate does with it."""

    evidence: ResearchValidationEvidence
    checks: tuple[Check, ...]

    @property
    def passed(self) -> bool:
        return self.evidence.passed

    @property
    def unmeasured(self) -> tuple[str, ...]:
        return tuple(c.name for c in self.checks if c.outcome == "unmeasured")

    @property
    def failed(self) -> tuple[str, ...]:
        return tuple(c.name for c in self.checks if c.outcome == "failed")

    def as_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "checks": [c.as_dict() for c in self.checks],
            "unmeasured_checks": list(self.unmeasured),
            "failed_checks": list(self.failed),
            "reason_codes": list(self.evidence.reason_codes),
            "evidence_hash": self.evidence.evidence_hash,
            "note": (
                "'unmeasured' is not a soft failure: the gate is fail-closed, so an "
                "absent measurement blocks activation exactly as a failed one does. "
                "The two are reported separately so the reason is visible."
            ),
        }


def assess_candidate(
    *,
    replay: Mapping[str, Any] | None = None,
    walk_forward: Mapping[str, Any] | None = None,
    leakage: Mapping[str, Any] | None = None,
    costs: Mapping[str, Any] | None = None,
    quality: Mapping[str, Any] | None = None,
) -> CandidateAssessment:
    """Compute the gate's five booleans from measurements, or refuse to."""
    checks = (
        replay_check(replay),
        walk_forward_check(walk_forward),
        leakage_check(leakage),
        cost_check(costs),
        quality_check(quality),
    )
    evidence = evaluate_research_validation(
        replay_ok=checks[0].passed,
        walk_forward_ok=checks[1].passed,
        leakage_check_ok=checks[2].passed,
        slippage_costs_ok=checks[3].passed,
        model_quality_ok=checks[4].passed,
    )
    return CandidateAssessment(evidence=evidence, checks=checks)


def family_correction_summary(
    pvalues: Sequence[float],
    *,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Convenience: both corrections over one family, side by side.

    Exists so a caller cannot report the more permissive of the two without the
    stricter one also being present in the same object.
    """
    if not pvalues:
        return {
            "status": "insufficient_data",
            "reason": "no p-values supplied; an empty family is not a clean one",
        }
    bh = benjamini_hochberg(pvalues, alpha=alpha)
    holm = holm_bonferroni(pvalues, alpha=alpha)
    return {
        "status": "measured",
        "alpha": alpha,
        "n_tests": len(pvalues),
        "benjamini_hochberg": bh.as_dict(),
        "holm_bonferroni": holm.as_dict(),
        "surviving_benjamini_hochberg": bh.n_adjusted_significant,
        "surviving_holm_bonferroni": holm.n_adjusted_significant,
    }


__all__ = [
    "CandidateAssessment",
    "Check",
    "assess_candidate",
    "assess_model_family",
    "cost_check",
    "family_correction_summary",
    "leakage_check",
    "quality_check",
    "replay_check",
    "walk_forward_check",
]
