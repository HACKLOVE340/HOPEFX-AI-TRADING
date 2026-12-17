# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Walk-forward regime cutoffs must never be fitted on future observations."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit


def test_future_distribution_cannot_change_an_earlier_fold_regime():
    """Perturb only data after a fold and prove its fitted labels are invariant."""
    from scripts.regime_analysis import Fold, _attach_regimes

    index = pd.date_range("2020-01-01", periods=100, freq="D")
    base_values = np.arange(100, dtype=float)
    regimes = pd.DataFrame(
        {
            "prior_vol": base_values,
            "prior_efficiency": base_values,
            "prior_compression": base_values,
        },
        index=index,
    )
    fold = Fold(index=1, train_end=50, eval_start=50, eval_end=70)
    _attach_regimes([fold], regimes, index)
    baseline = dict(fold.regimes)

    changed = regimes.copy()
    changed.loc[index[70] :, :] = 1_000_000.0
    changed_fold = Fold(index=1, train_end=50, eval_start=50, eval_end=70)
    _attach_regimes([changed_fold], changed, index)

    assert changed_fold.regimes == baseline


def test_fold_thresholds_are_fitted_only_on_training_prefix():
    """An extreme future observation must not move the training quantile cutoffs."""
    from scripts.regime_analysis import _label

    values = pd.Series(np.arange(10, dtype=float))
    reference = values.iloc[:6]
    original = _label(values, q_low=1 / 3, q_high=2 / 3, reference=reference)

    changed = values.copy()
    changed.iloc[6:] = 1_000_000.0
    mutated = _label(changed, q_low=1 / 3, q_high=2 / 3, reference=reference)

    assert original.iloc[:6].equals(mutated.iloc[:6])


# ── Why the tests above were insufficient, and what actually catches the leak ──
#
# The two tests above PASSED against the original leaking implementation. They
# were mutation-checked by reverting `_attach_regimes` to global thresholds: 2
# passed, 2 passed. A regression test that cannot fail on the bug it was written
# for is worse than no test, because it converts an open defect into a closed one.
#
# The reason is arithmetic. With `np.arange(100)` and the last 30 values set to
# 1e6, the sorted series is 0..69 followed by 1e6 x30, so the 33rd and 66th
# percentiles still land at 33 and 66 — inside the untouched base range. The
# quantiles never move, so the leak cannot be observed through them.
#
# Perturbing DOWNWARD moves them immediately: -1e6 x30 then 0..69 puts the 33rd
# percentile at 3 and the 66th at 36. Every evaluation-window bar then labels
# "high" instead of "mid", and the leak becomes visible.
#
# Both directions are now tested, and both mutants die.


def test_a_BIG_future_shift_downward_cannot_change_an_earlier_fold_regime():
    """The test the original pair should have been.

    Perturbing upward left the percentiles untouched and the leak invisible.
    Perturbing downward moves them decisively, so a globally-fitted threshold
    is forced to reveal itself.
    """
    from scripts.regime_analysis import Fold, _attach_regimes

    index = pd.date_range("2020-01-01", periods=100, freq="D")
    base_values = np.arange(100, dtype=float)
    regimes = pd.DataFrame(
        {
            "prior_vol": base_values,
            "prior_efficiency": base_values,
            "prior_compression": base_values,
        },
        index=index,
    )

    fold = Fold(index=1, train_end=50, eval_start=50, eval_end=70)
    _attach_regimes([fold], regimes, index)
    baseline = dict(fold.regimes)
    assert baseline["vol"] != "unknown"

    changed = regimes.copy()
    changed.loc[index[70] :, :] = -1_000_000.0

    changed_fold = Fold(index=1, train_end=50, eval_start=50, eval_end=70)
    _attach_regimes([changed_fold], changed, index)

    assert changed_fold.regimes == baseline, (
        "a downward shift in data AFTER the evaluation window changed that fold's "
        f"regime label ({changed_fold.regimes} != {baseline}) — the tercile "
        "thresholds are being fitted on future observations"
    )


def test_thresholds_are_provably_invariant_to_the_future_even_when_quantiles_move():
    """Direct statement of the property, with a measurable quantile shift.

    A leak is only observable if the perturbation actually moves the statistic
    being leaked. This asserts the quantiles DO move (so the test is not vacuous)
    and that the fold labels nonetheless do not.
    """
    from scripts.regime_analysis import _label

    values = pd.Series(np.arange(100, dtype=float))
    reference = values.iloc[:50]  # what a fold legitimately knows

    changed = values.copy()
    changed.iloc[70:] = -1_000_000.0

    # Prove the perturbation is strong enough to be detectable at all.
    global_before = values.quantile(1 / 3)
    global_after = changed.quantile(1 / 3)
    assert global_before != global_after, (
        "the perturbation did not move the global quantile, so this test could not "
        "detect a global-threshold leak even if one existed"
    )

    before = _label(values, q_low=1 / 3, q_high=2 / 3, reference=reference)
    after = _label(changed, q_low=1 / 3, q_high=2 / 3, reference=reference)

    # Labels strictly before the perturbed region must be identical.
    assert before.iloc[:70].equals(after.iloc[:70])


def test_attach_regimes_uses_a_reference_that_ends_at_train_end():
    """Structural check: the reference series passed must stop at train_end.

    The behavioural tests above can be satisfied by accident; this one fails if
    the reference is ever handed the full series again.
    """
    from scripts.regime_analysis import Fold, _attach_regimes

    index = pd.date_range("2020-01-01", periods=100, freq="D")
    regimes = pd.DataFrame(
        {
            "prior_vol": np.arange(100, dtype=float),
            "prior_efficiency": np.arange(100, dtype=float),
            "prior_compression": np.arange(100, dtype=float),
        },
        index=index,
    )

    captured: list[list[float]] = []
    import scripts.regime_analysis as mod

    original = mod._label

    def spy(series, *, q_low, q_high, reference=None):
        captured.append(list(reference.index) if reference is not None else None)
        return original(series, q_low=q_low, q_high=q_high, reference=reference)

    mod._label = spy
    try:
        fold = Fold(index=1, train_end=50, eval_start=50, eval_end=70)
        _attach_regimes([fold], regimes, index)
    finally:
        mod._label = original

    assert captured, "no labels were fitted"
    for ref_index in captured:
        assert ref_index is not None, "a fold was labelled without a prior reference series"
        assert max(ref_index) < index[50], (
            f"the threshold reference reached past train_end (index[50]); its last entry was {max(ref_index)}"
        )
