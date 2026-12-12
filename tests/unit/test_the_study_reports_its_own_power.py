# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A null result is only meaningful if the study could have found something.

This repository spent several passes producing negative regime results from an
8-fold design. Measured afterwards, that design had **17% power** to detect the
effect it was looking for — so its null result was close to uninformative, and
nobody knew because power was never computed.

These tests keep the power calculation in the pipeline and keep it honest:
* the eight-fold design must be reported as underpowered, not as a clean null;
* a twenty-fold design over the same bars must be reported as adequate;
* the sampled permutation path must agree with exact enumeration where both run,
  because that is the only thing checking the approximation.
"""

from __future__ import annotations

import numpy as np
import pytest

pytestmark = pytest.mark.unit

N_EVAL_BARS = 3753  # the real evaluation span from the frozen dataset


def test_the_eight_fold_design_is_reported_as_underpowered():
    """The design behind the published null result could not do its job.

    At 8 folds and 469 bars/fold the simulated power to detect an 0.08 gap is
    about 0.17. Reporting "no regime effect found" from that without saying so
    would overstate the result in the pessimistic direction, which is still
    overstating it.
    """
    from scripts.regime_analysis import minimum_detectable_effect

    pw = minimum_detectable_effect(8, N_EVAL_BARS)
    assert pw["folds"] == 8
    assert pw["bars_per_fold"] == 469
    assert pw["power_by_true_gap"]["0.08"] < 0.40, (
        f"the 8-fold design is being credited with more power than it has: {pw['power_by_true_gap']}"
    )
    assert pw["minimum_detectable_gap_at_80pct"] is None, (
        f"8 folds cannot reach 80% power on any gap up to 0.10; reporting a detectable effect here would be false: {pw}"
    )


def test_the_twenty_fold_design_is_reported_as_adequate():
    """Power must be capable of saying yes, or the report is just pessimism."""
    from scripts.regime_analysis import minimum_detectable_effect

    pw = minimum_detectable_effect(20, N_EVAL_BARS)
    assert pw["bars_per_fold"] == 187
    assert pw["power_by_true_gap"]["0.08"] >= 0.85, pw["power_by_true_gap"]
    assert pw["minimum_detectable_gap_at_80pct"] == pytest.approx(0.08)


def test_more_folds_trades_per_fold_noise_for_a_finer_grid():
    """The tension inside "use more folds", recorded so it is not rediscovered.

    The evaluation span is fixed, so bars per fold FALL as folds rise. Every
    per-fold estimate gets noisier. What improves is the permutation grid. Power
    still rises overall, but not because the individual numbers got better.
    """
    from scripts.regime_analysis import minimum_detectable_effect

    eight = minimum_detectable_effect(8, N_EVAL_BARS)
    twenty = minimum_detectable_effect(20, N_EVAL_BARS)
    assert twenty["bars_per_fold"] < eight["bars_per_fold"]
    assert twenty["power_by_true_gap"]["0.08"] > eight["power_by_true_gap"]["0.08"]


def test_power_is_labelled_as_an_upper_bound():
    """The simulation assumes independent folds, which real folds are not.

    Adjacent walk-forward folds share training data and drift, so real power is
    below the simulated figure. Shipping the number unlabelled would make the
    design look stronger than it is.
    """
    from scripts.regime_analysis import minimum_detectable_effect

    pw = minimum_detectable_effect(20, N_EVAL_BARS)
    assert "upper bound" in pw["assumes"]


# ── the exact/sampled switch ───────────────────────────────────────────────────


class _F:
    def __init__(self, acc, regime):
        self.selective_accuracy = acc
        self.regimes = {"trend": regime}


def test_small_designs_are_still_enumerated_exactly():
    from scripts.regime_analysis import _separation

    folds = [
        _F(a, r)
        for a, r in zip(
            [0.6, 0.65, 0.7, 0.45, 0.5, 0.55, 0.4],
            ["high", "high", "high", "mid", "mid", "mid", "mid"],
            strict=True,
        )
    ]
    sig = _separation(folds, "trend")["significance"]
    assert sig["method"] == "exact enumeration"
    assert sig["splits_enumerated"] == 35


def test_large_designs_switch_to_sampling_and_say_so():
    """C(20,10) is 184,756; enumerating it per dimension would be wasteful.

    The switch must be visible in the output. A reader who cannot tell an exact
    p-value from a sampled one cannot judge it.
    """
    from scripts.regime_analysis import _separation

    rng = np.random.default_rng(0)
    folds = []
    for i in range(20):
        regime = "high" if i % 2 == 0 else "mid"
        folds.append(_F(float(0.5 + rng.normal(0, 0.08)), regime))
    sig = _separation(folds, "trend")["significance"]

    assert "monte carlo" in sig["method"]
    assert sig["splits_enumerated"] is None
    assert sig["resamples"] == 20_000


def test_sampled_p_agrees_with_exact_p_where_both_are_computable():
    """The approximation must be checked, not presumed correct."""
    from scripts.regime_analysis import _permutation_p

    rng = np.random.default_rng(3)
    # 12 folds -> C(12,6) = 924, exact. Force the sampled path by monkeypatching
    # the limit, then confirm the two agree within sampling error.
    folds = []
    for i in range(12):
        regime = "high" if i % 2 == 0 else "mid"
        folds.append(_F(float(0.5 + rng.normal(0, 0.1)), regime))

    exact = _permutation_p(folds, "trend", ["high", "mid"])

    import scripts.regime_analysis as mod

    original = mod._EXACT_SPLIT_LIMIT
    try:
        mod._EXACT_SPLIT_LIMIT = 1  # force monte carlo
        sampled = mod._permutation_p(folds, "trend", ["high", "mid"])
    finally:
        mod._EXACT_SPLIT_LIMIT = original

    assert exact["method"] == "exact enumeration"
    assert "monte carlo" in sampled["method"]
    # 20,000 draws put the standard error around 0.003 at p near 0.5.
    assert abs(exact["p_value"] - sampled["p_value"]) < 0.05, (
        f"sampled p {sampled['p_value']} disagrees with exact {exact['p_value']}"
    )
