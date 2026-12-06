# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Multiple-testing correction for model evaluation.

Why this module exists
======================
The repository records 18 per-symbol models and 9 gold models, each with a
per-model binomial p-value against 50%. Every one of them is reported
individually, and nothing anywhere in the codebase corrects for the fact that
they were selected from a family of tests on the same data.

That is the single most expensive omission in the evaluation layer, because it
is the *favourable* direction of error: with 18 independent tests at
alpha = 0.05 you expect 0.9 false positives when nothing has edge. A family
where one model squeaks under p = 0.05 is exactly what overfitting looks like,
and reporting it per-model makes it indistinguishable from a discovery.

The owner's rule is explicit: a model can pass the 50% null and still lose to
the majority baseline, and "beats 50%" is not "has edge". This module adds the
family-level layer that rule implies.

What is implemented, and why each one
=====================================
* :func:`benjamini_hochberg` — controls the false discovery *rate* across the
  family. The right default for exploratory model screening: it tolerates some
  false positives in exchange for not discarding real ones, and it is the
  standard in quantitative research.
* :func:`holm_bonferroni` — controls the family-wise error rate (probability of
  *any* false positive). Stricter; appropriate for a promotion gate, where one
  false positive is the whole problem.
* :func:`expected_false_positives` — the arithmetic that makes the point
  without any test at all.
* :func:`deflated_sharpe_ratio` — Bailey & López de Prado (2014). Corrects an
  observed Sharpe for the number of trials behind it and for non-normal
  returns. Requires a per-bar Sharpe and a per-bar sample size; mixing an
  annualised Sharpe with a per-bar T inflates the statistic by sqrt(bars/year).
* :func:`probability_of_backtest_overfitting` — Bailey, Borwein, López de Prado
  & Zhu (2015), CSCV. Answers a blunter question than a p-value: how often does
  the configuration that looked best in-sample fail out-of-sample?

Every function returns the measured inputs alongside the verdict, so a caller
cannot quote the conclusion without the numbers that produced it.

Honesty requirements encoded here
=================================
* An empty or too-small family returns ``insufficient_data``, never "clean".
* Adjusted p-values are never allowed to exceed 1.0 or fall below the raw value.
* ``deflated_sharpe_ratio`` returns ``unmeasured`` rather than a number when the
  trial dispersion cannot be estimated, because the whole point of the
  correction is that it depends on the search, and an assumed search is a
  fabricated result.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Sequence

import numpy as np

#: Euler-Mascheroni constant, used by the Bailey-López de Prado expected-maximum
#: Sharpe approximation.
_EULER_GAMMA = 0.5772156649015329


# ─────────────────────────────────────────────────────────────────────────────
# Family-wise and false-discovery-rate corrections
# ─────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class CorrectionResult:
    """The outcome of a multiple-testing correction over one family of tests.

    ``adjusted`` is index-aligned with the input p-values. ``rejected`` is True
    where the null is rejected *after* correction, which is the only column that
    should ever be read as "significant".
    """

    method: str
    raw_pvalues: tuple[float, ...]
    adjusted: tuple[float, ...]
    rejected: tuple[bool, ...]
    alpha: float
    n_tests: int
    n_raw_significant: int
    n_adjusted_significant: int
    status: str = "measured"
    note: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "alpha": self.alpha,
            "n_tests": self.n_tests,
            "n_raw_significant": self.n_raw_significant,
            "n_adjusted_significant": self.n_adjusted_significant,
            "status": self.status,
            "note": self.note,
            "raw_pvalues": list(self.raw_pvalues),
            "adjusted": list(self.adjusted),
            "rejected": list(self.rejected),
        }


def _validate_pvalues(pvalues: Sequence[float]) -> tuple[float, ...]:
    out: list[float] = []
    for index, value in enumerate(pvalues):
        try:
            p = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"p-value at index {index} is not numeric: {value!r}") from exc
        if not math.isfinite(p) or p < 0.0 or p > 1.0:
            raise ValueError(f"p-value at index {index} is outside [0, 1]: {value!r}")
        out.append(p)
    return tuple(out)


def _empty_result(method: str, alpha: float) -> CorrectionResult:
    return CorrectionResult(
        method=method,
        raw_pvalues=(),
        adjusted=(),
        rejected=(),
        alpha=alpha,
        n_tests=0,
        n_raw_significant=0,
        n_adjusted_significant=0,
        status="insufficient_data",
        note=(
            "no tests in the family — an empty family is not evidence of anything, "
            "and must never be reported as a clean result"
        ),
    )


def benjamini_hochberg(pvalues: Sequence[float], *, alpha: float = 0.05) -> CorrectionResult:
    """Benjamini-Hochberg false-discovery-rate correction.

    Reject the largest k such that ``p_(k) <= k/m * alpha`` for the sorted
    p-values; every test at or below that rank is rejected. Adjusted p-values
    are the standard BH form, made monotone so that ``adjusted[i] >= pvalues[i]``
    always holds and the sequence is non-decreasing in rank order.
    """
    raw = _validate_pvalues(pvalues)
    m = len(raw)
    if m == 0:
        return _empty_result("benjamini_hochberg", alpha)

    order = sorted(range(m), key=lambda i: raw[i])
    adjusted_sorted = [0.0] * m
    running_min = 1.0
    # Walk from the largest p-value downwards so each adjusted value is the
    # minimum of itself and everything ranked above it (monotonicity).
    for rank in range(m, 0, -1):
        index = order[rank - 1]
        candidate = raw[index] * m / rank
        running_min = min(running_min, candidate)
        adjusted_sorted[rank - 1] = running_min

    adjusted = [0.0] * m
    for position, index in enumerate(order):
        adjusted[index] = min(1.0, adjusted_sorted[position])

    rejected = tuple(adjusted[i] <= alpha for i in range(m))
    return CorrectionResult(
        method="benjamini_hochberg",
        raw_pvalues=raw,
        adjusted=tuple(adjusted),
        rejected=rejected,
        alpha=alpha,
        n_tests=m,
        n_raw_significant=sum(1 for p in raw if p <= alpha),
        n_adjusted_significant=sum(rejected),
        note=(
            "controls the expected proportion of false discoveries among the "
            "rejected hypotheses; appropriate for screening, not for promotion"
        ),
    )


def holm_bonferroni(pvalues: Sequence[float], *, alpha: float = 0.05) -> CorrectionResult:
    """Holm-Bonferroni step-down correction (family-wise error rate).

    Uniformly more powerful than plain Bonferroni and does not assume
    independence. Reject ``p_(k) <= alpha / (m - k + 1)`` for the sorted
    p-values, stopping at the first failure.

    This is the correction a *promotion* decision should use: FWER controls the
    probability of even one false positive, which is precisely the claim "this
    model has edge" that must not be made wrongly.
    """
    raw = _validate_pvalues(pvalues)
    m = len(raw)
    if m == 0:
        return _empty_result("holm_bonferroni", alpha)

    order = sorted(range(m), key=lambda i: raw[i])
    adjusted = [1.0] * m
    running_max = 0.0
    still_rejecting = True
    for position, index in enumerate(order):
        rank = position + 1
        candidate = raw[index] * (m - rank + 1)
        running_max = max(running_max, candidate)
        adjusted[index] = min(1.0, running_max)
        if still_rejecting and raw[index] <= alpha / (m - rank + 1):
            continue
        still_rejecting = False

    rejected = tuple(adjusted[i] <= alpha for i in range(m))
    return CorrectionResult(
        method="holm_bonferroni",
        raw_pvalues=raw,
        adjusted=tuple(adjusted),
        rejected=rejected,
        alpha=alpha,
        n_tests=m,
        n_raw_significant=sum(1 for p in raw if p <= alpha),
        n_adjusted_significant=sum(rejected),
        note=(
            "controls the probability of ANY false positive in the family; this is "
            "the correction a promotion gate should use"
        ),
    )


def expected_false_positives(n_tests: int, *, alpha: float = 0.05) -> dict[str, Any]:
    """How many 'significant' results pure noise produces in a family this size.

    The number that makes multiplicity concrete without invoking a test at all.
    Also reports the probability that a family of pure-noise tests contains at
    least one p <= alpha, which is what makes a lone p = 0.04 unremarkable.
    """
    if n_tests < 0:
        raise ValueError("n_tests must be non-negative")
    if not 0.0 < alpha < 1.0:
        raise ValueError("alpha must be in (0, 1)")
    at_least_one = 1.0 - (1.0 - alpha) ** n_tests
    return {
        "n_tests": n_tests,
        "alpha": alpha,
        "expected_false_positives": n_tests * alpha,
        # The expected max p-value is a useful sanity anchor: in a pure-noise
        # family the smallest p-value is around 1/(n+1), not 0.05.
        "expected_smallest_pvalue_under_null": 1.0 / (n_tests + 1) if n_tests else 1.0,
        "probability_at_least_one_false_positive": at_least_one,
        "note": (
            "a family with no edge still produces this many p-values below alpha; "
            "a single raw p just under alpha is not a discovery"
        ),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Deflated Sharpe ratio
# ─────────────────────────────────────────────────────────────────────────────


def expected_max_sharpe(n_trials: float, sr_dispersion: float) -> float:
    """Bailey-López de Prado expected maximum of N zero-edge Sharpes.

        E[max SR] ≈ sqrt(V) * [(1-g) * Z(1 - 1/N) + g * Z(1 - 1/(N e))]

    ``sr_dispersion`` is the standard deviation of the Sharpe estimates across
    the trials (sqrt(V) in the paper) — the spread *of the search*, not the
    spread of returns.
    """
    from scipy.stats import norm

    if n_trials < 1.0:
        raise ValueError("n_trials must be at least 1")
    if sr_dispersion < 0.0:
        raise ValueError("sr_dispersion must be non-negative")
    if n_trials == 1.0:
        # A single trial is not a search: no deflation is justified.
        return 0.0
    z1 = norm.ppf(1.0 - 1.0 / n_trials)
    z2 = norm.ppf(1.0 - 1.0 / (n_trials * math.e))
    return float(sr_dispersion * ((1.0 - _EULER_GAMMA) * z1 + _EULER_GAMMA * z2))


def deflated_sharpe_ratio(
    returns: Sequence[float],
    *,
    trial_sharpes: Sequence[float] | None = None,
    n_trials: float | None = None,
    benchmark_sharpe: float = 0.0,
) -> dict[str, Any]:
    """Bailey & López de Prado (2014) deflated Sharpe ratio.

        DSR = Phi( (SR - SR*) * sqrt(T-1) / sqrt(1 - g3*SR + ((g4-1)/4)*SR^2) )

    Every quantity is at the returns' own frequency. ``returns`` must be
    per-period (per-bar) returns, and the resulting ``sharpe`` is per-bar. Do
    not pass an annualised Sharpe with a per-bar T: that inflates the statistic
    by sqrt(bars per year), roughly 16x on daily bars.

    The multiple-testing hurdle SR* requires the dispersion of the trial Sharpes.
    If ``trial_sharpes`` is not supplied the function does **not** fall back to
    the textbook 1/sqrt(T-1) null variance and call the answer measured. It
    returns ``status='unmeasured'``, because the whole content of the correction
    is the search behind the result, and an assumed search is a fabricated one.
    """
    from scipy.stats import kurtosis, norm, skew

    series = np.asarray(returns, dtype=float)
    series = series[np.isfinite(series)]
    if series.size < 3:
        return {
            "status": "insufficient_data",
            "reason": f"need at least 3 finite returns, got {int(series.size)}",
            "dsr": None,
        }

    std = float(series.std(ddof=1))
    if std == 0.0:
        return {
            "status": "unmeasured",
            "reason": "zero return dispersion; a Sharpe is undefined, not infinite",
            "dsr": None,
        }

    sharpe = float(series.mean() / std)
    t_obs = int(series.size)

    trials = None
    if trial_sharpes is not None:
        trials = np.asarray(trial_sharpes, dtype=float)
        trials = trials[np.isfinite(trials)]
        if trials.size < 2:
            trials = None

    if trials is not None:
        n_eff = float(n_trials if n_trials is not None else trials.size)
        dispersion = float(trials.std(ddof=1))
        source = "measured_trial_dispersion"
    else:
        return {
            "status": "unmeasured",
            "reason": (
                "no dispersion of trial Sharpes was supplied, so the multiple-testing "
                "hurdle cannot be computed. The correction exists to account for how "
                "hard the result was searched for; assuming the search would fabricate "
                "the answer. Pass trial_sharpes or n_trials with a measured dispersion."
            ),
            "sharpe": sharpe,
            "n_observations": t_obs,
            "dsr": None,
        }

    if n_eff <= 1.0:
        return {
            "status": "unmeasured",
            "reason": "a single trial is not a search; DSR would equal an undeflated PSR",
            "sharpe": sharpe,
            "n_observations": t_obs,
            "dsr": None,
        }

    sr_hurdle = expected_max_sharpe(n_eff, dispersion) + float(benchmark_sharpe)

    g3 = float(skew(series, bias=False))
    g4 = float(kurtosis(series, fisher=False, bias=False))
    variance_term = 1.0 - g3 * sharpe + 0.25 * (g4 - 1.0) * sharpe**2
    if not math.isfinite(variance_term) or variance_term <= 0.0:
        return {
            "status": "unmeasured",
            "reason": (
                "the asymptotic variance of the Sharpe estimate is non-positive "
                f"({variance_term!r}); the normal approximation does not hold here"
            ),
            "sharpe": sharpe,
            "n_observations": t_obs,
            "dsr": None,
        }

    z = (sharpe - sr_hurdle) * math.sqrt(t_obs - 1) / math.sqrt(variance_term)
    dsr = float(norm.cdf(z))

    return {
        "status": "measured",
        "dsr": dsr,
        "sharpe": sharpe,
        "sharpe_hurdle": float(sr_hurdle),
        "n_observations": t_obs,
        "n_trials": n_eff,
        "trial_dispersion": dispersion,
        "skewness": g3,
        "kurtosis": g4,
        "dispersion_source": source,
        "passes_95": bool(dsr >= 0.95),
        "interpretation": (
            "probability the observed Sharpe is not an artefact of selecting the best "
            "of N trials. 0.95 is the conventional bar; 0.5 means the result sits at "
            "the luck ceiling and is indistinguishable from a coin flip."
        ),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Probability of backtest overfitting (CSCV)
# ─────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PBOReport:
    pbo: float | None
    status: str
    n_splits: int
    n_configurations: int
    n_observations: int
    n_combinations: int
    logits: tuple[float, ...] = field(default_factory=tuple)
    note: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "pbo": self.pbo,
            "status": self.status,
            "n_splits": self.n_splits,
            "n_configurations": self.n_configurations,
            "n_observations": self.n_observations,
            "n_combinations": self.n_combinations,
            "note": self.note,
        }


def probability_of_backtest_overfitting(
    performance: Any,
    *,
    n_splits: int = 10,
    max_combinations: int = 2000,
    seed: int = 0,
) -> PBOReport:
    """Probability of backtest overfitting via CSCV.

    Bailey, Borwein, López de Prado & Zhu (2015). ``performance`` is a
    (T observations x N configurations) matrix of a per-period performance
    measure — for a classifier, per-bar correctness (1.0 correct, 0.0 wrong) is
    a legitimate choice.

    Procedure: split the T rows into ``n_splits`` contiguous blocks (contiguous,
    not shuffled, to preserve serial order); for every combination of half the
    blocks as in-sample, rank all configurations on the in-sample mean, take the
    in-sample winner, and locate its out-of-sample rank. The logit of its
    relative rank is recorded. PBO is the fraction of combinations where that
    logit is negative — i.e. the in-sample winner lands in the *bottom* half
    out-of-sample.

    PBO near 0.5 means selection carries no information: the configuration that
    looked best tells you nothing about which will do well. PBO well below 0.5
    means the ranking survives the split.
    """
    matrix = np.asarray(performance, dtype=float)
    if matrix.ndim != 2:
        return PBOReport(
            pbo=None,
            status="insufficient_data",
            n_splits=n_splits,
            n_configurations=0,
            n_observations=0,
            n_combinations=0,
            note="performance must be a 2-D (observations x configurations) matrix",
        )

    t_rows, n_configs = matrix.shape
    if n_configs < 2:
        return PBOReport(
            pbo=None,
            status="insufficient_data",
            n_splits=n_splits,
            n_configurations=n_configs,
            n_observations=t_rows,
            n_combinations=0,
            note="need at least 2 configurations; a single configuration cannot be selected between",
        )
    if n_splits < 2 or n_splits % 2 != 0:
        raise ValueError("n_splits must be an even integer >= 2")
    if t_rows < n_splits * 2:
        return PBOReport(
            pbo=None,
            status="insufficient_data",
            n_splits=n_splits,
            n_configurations=n_configs,
            n_observations=t_rows,
            n_combinations=0,
            note=f"need at least {n_splits * 2} observations for {n_splits} splits, got {t_rows}",
        )

    # Contiguous blocks preserve serial order, which CSCV requires.
    blocks = np.array_split(np.arange(t_rows), n_splits)
    half = n_splits // 2

    from itertools import combinations

    all_combos = list(combinations(range(n_splits), half))
    rng = np.random.default_rng(seed)
    if len(all_combos) > max_combinations:
        picked = rng.choice(len(all_combos), size=max_combinations, replace=False)
        all_combos = [all_combos[i] for i in sorted(picked)]

    logits: list[float] = []
    for is_blocks in all_combos:
        is_rows = np.concatenate([blocks[i] for i in is_blocks])
        oos_rows = np.concatenate([blocks[i] for i in range(n_splits) if i not in is_blocks])
        if is_rows.size == 0 or oos_rows.size == 0:
            continue

        is_perf = np.nanmean(matrix[is_rows, :], axis=0)
        oos_perf = np.nanmean(matrix[oos_rows, :], axis=0)
        if not np.any(np.isfinite(is_perf)) or not np.any(np.isfinite(oos_perf)):
            continue

        best = int(np.nanargmax(is_perf))

        # Relative out-of-sample rank of the in-sample winner, in (0, 1).
        order = np.argsort(np.argsort(oos_perf, kind="stable"), kind="stable")
        rank = float(order[best]) + 1.0
        omega = rank / (n_configs + 1.0)
        omega = min(max(omega, 1e-6), 1.0 - 1e-6)
        logits.append(math.log(omega / (1.0 - omega)))

    if not logits:
        return PBOReport(
            pbo=None,
            status="unmeasured",
            n_splits=n_splits,
            n_configurations=n_configs,
            n_observations=t_rows,
            n_combinations=0,
            note="no usable split produced a finite ranking",
        )

    pbo = float(sum(1 for value in logits if value < 0.0) / len(logits))
    return PBOReport(
        pbo=pbo,
        status="measured",
        n_splits=n_splits,
        n_configurations=n_configs,
        n_observations=t_rows,
        n_combinations=len(logits),
        logits=tuple(logits),
        note=(
            "fraction of splits where the in-sample winner ranked in the bottom half "
            "out-of-sample. 0.5 = selection carries no information"
        ),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Family assessment — the honest summary of a model roster
# ─────────────────────────────────────────────────────────────────────────────


def assess_model_family(
    records: Sequence[dict[str, Any]],
    *,
    alpha: float = 0.05,
    pvalue_key: str = "oos_p_value_binomial",
    name_key: str = "model",
    majority_key: str = "oos_majority_baseline",
    accuracy_key: str = "oos_accuracy",
) -> dict[str, Any]:
    """Assess a whole roster of models as one multiple-comparison family.

    ``records`` is one dict per model, as the sidecars already store them. The
    return value is deliberately blunt: it reports how many models were tested,
    how many cleared the raw threshold, how many survive correction, and how
    many beat the majority baseline — all four together, because any three
    alone can be quoted to imply edge.
    """
    usable: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for record in records:
        raw = record.get(pvalue_key)
        if raw is None:
            skipped.append({"model": record.get(name_key, "<unnamed>"), "reason": "no p-value recorded"})
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            skipped.append({"model": record.get(name_key, "<unnamed>"), "reason": f"non-numeric p {raw!r}"})
            continue
        if not math.isfinite(value) or not 0.0 <= value <= 1.0:
            skipped.append({"model": record.get(name_key, "<unnamed>"), "reason": f"p outside [0,1]: {raw!r}"})
            continue
        usable.append(record)

    if len(usable) < 2:
        return {
            "status": "insufficient_data",
            "reason": (
                f"{len(usable)} model(s) with a usable p-value; a family correction "
                "needs at least 2, and one model on its own cannot be multiple-tested"
            ),
            "n_models": len(usable),
            "skipped": skipped,
            "verdict": "unmeasured",
        }

    pvalues = [float(r[pvalue_key]) for r in usable]
    names = [str(r.get(name_key) or f"model_{i}") for i, r in enumerate(usable)]

    bh = benjamini_hochberg(pvalues, alpha=alpha)
    holm = holm_bonferroni(pvalues, alpha=alpha)
    arithmetic = expected_false_positives(len(pvalues), alpha=alpha)

    beating_majority = []
    losing_to_majority = []
    for record, name in zip(usable, names, strict=False):
        accuracy = record.get(accuracy_key)
        majority = record.get(majority_key)
        if accuracy is None or majority is None:
            continue
        try:
            a, m = float(accuracy), float(majority)
        except (TypeError, ValueError):
            continue
        (beating_majority if a > m else losing_to_majority).append(name)

    surviving_bh = [n for n, keep in zip(names, bh.rejected, strict=False) if keep]
    surviving_holm = [n for n, keep in zip(names, holm.rejected, strict=False) if keep]

    if surviving_holm:
        verdict = "family_significant"
    elif surviving_bh:
        verdict = "discovery_rate_signal"
    else:
        verdict = "no_edge_in_family"

    return {
        "status": "measured",
        "verdict": verdict,
        "alpha": alpha,
        "n_models": len(names),
        "models": names,
        "best_raw": {
            "model": min(zip(pvalues, names, strict=False))[1],
            "p_value": min(pvalues),
        },
        "benjamini_hochberg": bh.as_dict(),
        "holm_bonferroni": holm.as_dict(),
        "surviving_benjamini_hochberg": surviving_bh,
        "surviving_holm_bonferroni": surviving_holm,
        "multiple_testing_arithmetic": arithmetic,
        "beating_majority_baseline": beating_majority,
        "losing_to_majority_baseline": losing_to_majority,
        "skipped": skipped,
        "verdict_note": {
            "family_significant": (
                "at least one model survives family-wise correction; note that this "
                "says the accuracy is not a chance result, NOT that the model beats "
                "the majority baseline or has tradeable edge"
            ),
            "discovery_rate_signal": (
                "some models survive FDR control but none survives family-wise "
                "correction; treat as a candidate for further work, not a result"
            ),
            "no_edge_in_family": (
                "no model in this family survives correction for the number of tests "
                "run. Given the family size, this is the expected outcome when nothing "
                "has edge, and it does not change because one raw p-value was low"
            ),
        }.get(verdict, ""),
    }


__all__ = [
    "CorrectionResult",
    "PBOReport",
    "assess_model_family",
    "benjamini_hochberg",
    "deflated_sharpe_ratio",
    "expected_false_positives",
    "expected_max_sharpe",
    "holm_bonferroni",
    "probability_of_backtest_overfitting",
]
