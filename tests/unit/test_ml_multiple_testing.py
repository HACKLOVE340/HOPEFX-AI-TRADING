"""Holm step-down adjustment (Holm 1979) and the date-block bootstrap."""

from __future__ import annotations

import numpy as np
import pytest

from ml.validation.block_bootstrap import date_block_bootstrap
from ml.validation.multiple_testing import holm_adjust


def test_holm_matches_a_hand_computed_family() -> None:
    # sorted: .005*4=.02, .01*3=.03, .03*2=.06, .04*1=.04 -> monotone .06
    assert holm_adjust([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])


def test_holm_caps_at_one_and_counts_an_unmeasured_trial_as_p_one() -> None:
    assert holm_adjust([0.5, None, 0.001]) == pytest.approx([1.0, 1.0, 0.003])


def test_a_larger_family_never_lowers_an_adjusted_p() -> None:
    small = holm_adjust([0.01, 0.2])[0]
    big = holm_adjust([0.01, 0.2, 0.9, 0.9, 0.9])[0]
    assert big >= small and big == pytest.approx(0.05)


@pytest.mark.parametrize("bad", [-0.1, 1.5, float("nan")])
def test_an_invalid_p_value_is_refused(bad: float) -> None:
    with pytest.raises(ValueError):
        holm_adjust([0.1, bad])


def test_an_empty_family_is_empty() -> None:
    assert holm_adjust([]) == []


def test_bootstrap_is_unmeasured_below_two_blocks_and_resamples_whole_dates() -> None:
    dates = np.repeat(np.arange(30), 3)
    vals = np.ones(len(dates))
    assert date_block_bootstrap(vals[:9], dates[:9], block=5, n_boot=50, seed=0) is None
    out = date_block_bootstrap(vals, dates, block=5, n_boot=50, seed=0)
    assert out is not None and out["mean"] == 1.0 and out["ci_low"] == 1.0 and out["p"] == 0.0


def test_bootstrap_p_is_large_for_a_zero_mean_differential() -> None:
    rng = np.random.default_rng(0)
    out = date_block_bootstrap(rng.standard_normal(500), np.arange(500), block=20, n_boot=500, seed=1)
    assert out is not None and out["ci_low"] < 0 < out["ci_high"] and out["p"] > 0.05
