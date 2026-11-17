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
    changed.loc[index[70]:, :] = 1_000_000.0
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
