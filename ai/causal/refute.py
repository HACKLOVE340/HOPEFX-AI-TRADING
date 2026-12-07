"""Refutation tests and an E-value sensitivity number for causal estimates."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from ai.causal.estimate import Data, Estimator


@dataclass(frozen=True)
class RefutationResult:
    """Result of a refuter. ``stable`` is a heuristic judgement, not proof."""

    refuter: str
    original: float
    refuted: float
    stable: bool
    detail: str
    label: str = "estimate"


def _cols(data: Data, names: Sequence[str]) -> dict[str, np.ndarray]:
    return {c: np.asarray(data[c]) for c in names}


def refute_placebo_treatment(
    data: Data,
    treatment: str,
    outcome: str,
    adjustment: Sequence[str],
    estimator: Estimator,
    *,
    seed: int = 0,
    tolerance: float | None = None,
) -> RefutationResult:
    """Permute treatment; a sound design should then estimate an effect near zero."""
    rng = np.random.default_rng(seed)
    original = estimator(data, treatment, outcome, adjustment)
    d = _cols(data, [treatment, outcome, *adjustment])
    d[treatment] = rng.permutation(d[treatment])
    placebo = estimator(d, treatment, outcome, adjustment)
    tol = tolerance if tolerance is not None else max(0.1 * abs(original), 1e-9)
    return RefutationResult(
        "placebo_treatment",
        original,
        placebo,
        abs(placebo) <= tol,
        f"expected |placebo effect| <= {tol:.4g}",
    )


def refute_random_common_cause(
    data: Data,
    treatment: str,
    outcome: str,
    adjustment: Sequence[str],
    estimator: Estimator,
    *,
    seed: int = 0,
    rel_tolerance: float = 0.1,
) -> RefutationResult:
    """Add an independent random covariate to the adjustment set; estimate should hold."""
    rng = np.random.default_rng(seed)
    original = estimator(data, treatment, outcome, adjustment)
    d = _cols(data, [treatment, outcome, *adjustment])
    name = "__random_common_cause__"
    d[name] = rng.standard_normal(len(d[treatment]))
    new = estimator(d, treatment, outcome, [*adjustment, name])
    tol = rel_tolerance * max(abs(original), 1e-9)
    return RefutationResult(
        "random_common_cause",
        original,
        new,
        abs(new - original) <= tol,
        f"expected |change| <= {tol:.4g}",
    )


def refute_data_subset(
    data: Data,
    treatment: str,
    outcome: str,
    adjustment: Sequence[str],
    estimator: Estimator,
    *,
    fraction: float = 0.8,
    n_repeats: int = 10,
    seed: int = 0,
    rel_tolerance: float = 0.2,
) -> RefutationResult:
    """Re-estimate on random subsets; the mean subset estimate should stay close."""
    if not 0 < fraction < 1:
        raise ValueError("fraction must be in (0, 1)")
    rng = np.random.default_rng(seed)
    original = estimator(data, treatment, outcome, adjustment)
    d = _cols(data, [treatment, outcome, *adjustment])
    n = len(d[treatment])
    k = max(2, int(fraction * n))
    vals = []
    for _ in range(n_repeats):
        idx = rng.choice(n, k, replace=False)
        vals.append(estimator({c: v[idx] for c, v in d.items()}, treatment, outcome, adjustment))
    mean = float(np.mean(vals))
    tol = rel_tolerance * max(abs(original), 1e-9)
    return RefutationResult(
        "data_subset",
        original,
        mean,
        abs(mean - original) <= tol,
        f"mean of {n_repeats} x {fraction:.0%} subsets, sd={np.std(vals):.4g}; expected |change| <= {tol:.4g}",
    )


def e_value(estimate: float, outcome_sd: float | None = None, *, risk_ratio: bool = False) -> float:
    """VanderWeele-Ding E-value: minimum risk-ratio strength an unmeasured confounder
    needs with both treatment and outcome to explain the estimate away entirely.

    For a continuous outcome pass the ATE and the outcome SD; the standardised
    difference d is mapped to an approximate risk ratio RR ~= exp(0.91 * d).
    Returns 1.0 for a null estimate (nothing to explain away).
    """
    if risk_ratio:
        rr = estimate
    else:
        if outcome_sd is None or outcome_sd <= 0:
            raise ValueError("outcome_sd > 0 required for a difference-scale estimate")
        rr = math.exp(0.91 * estimate / outcome_sd)
    if rr <= 0:
        raise ValueError("risk ratio must be positive")
    rr = max(rr, 1 / rr)
    return float(rr + math.sqrt(rr * (rr - 1)))
