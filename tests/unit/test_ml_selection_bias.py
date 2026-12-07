"""Selection-bias statistics: PSR, expected max Sharpe, DSR, ESS, CSCV PBO.

References (no code copied): Bailey & Lopez de Prado (2012, 2014) for PSR and
DSR; Bailey, Borwein, Lopez de Prado & Zhu (2017) for CSCV/PBO; Newey & West
(1987) for the Bartlett weights used in the effective-sample-size correction.
"""

from __future__ import annotations

import math
import random

import pytest

from ml.validation.selection_bias import (
    Unmeasured,
    deflated_sharpe,
    effective_sample_size,
    expected_max_sharpe,
    moments,
    probabilistic_sharpe,
    probability_of_backtest_overfitting,
)


def _gauss(n: int, mu: float, sd: float, seed: int) -> list[float]:
    rng = random.Random(seed)
    return [rng.gauss(mu, sd) for _ in range(n)]


def test_moments_of_a_known_series() -> None:
    m = moments([1.0, 2.0, 3.0, 4.0])
    assert m.n == 4
    assert m.mean == pytest.approx(2.5)
    assert m.skew == pytest.approx(0.0, abs=1e-12)
    # population kurtosis of a 4-point uniform grid: 1.64
    assert m.kurtosis == pytest.approx(1.64, rel=1e-6)


def test_constant_series_is_unmeasured_not_a_huge_sharpe() -> None:
    out = probabilistic_sharpe([0.001] * 300, benchmark=0.0)
    assert isinstance(out, Unmeasured)
    assert "variance" in out.reason


def test_too_few_observations_is_unmeasured() -> None:
    assert isinstance(probabilistic_sharpe([0.01, -0.02], benchmark=0.0), Unmeasured)


def test_psr_matches_closed_form_for_normal_returns() -> None:
    r = _gauss(500, 0.001, 0.01, seed=1)
    m = moments(r)
    sr = m.mean / m.std
    denom = math.sqrt(1 - m.skew * sr + (m.kurtosis - 1) / 4 * sr * sr)
    from statistics import NormalDist

    expect = NormalDist().cdf(sr * math.sqrt(m.n - 1) / denom)
    assert probabilistic_sharpe(r, benchmark=0.0).value == pytest.approx(expect, rel=1e-12)


def test_expected_max_sharpe_grows_with_trials_and_needs_two() -> None:
    assert isinstance(expected_max_sharpe(n_trials=1, trial_sharpe_variance=0.01), Unmeasured)
    e10 = expected_max_sharpe(n_trials=10, trial_sharpe_variance=1.0)
    e100 = expected_max_sharpe(n_trials=100, trial_sharpe_variance=1.0)
    # published Gumbel closed form: ~1.575 for N=10 (unit variance)
    assert e10 == pytest.approx(1.5745, abs=2e-3)
    assert e100 > e10


def test_dsr_is_never_above_psr_against_zero() -> None:
    r = _gauss(750, 0.0008, 0.01, seed=2)
    psr = probabilistic_sharpe(r, benchmark=0.0).value
    dsr = deflated_sharpe(r, n_trials=50, trial_sharpe_variance=0.002).value
    assert dsr < psr


def test_noise_selected_from_many_trials_does_not_deflate_to_significance() -> None:
    trials = [_gauss(500, 0.0, 0.01, seed=s) for s in range(40)]
    srs = [moments(t).mean / moments(t).std for t in trials]
    best = trials[max(range(40), key=lambda i: srs[i])]
    var = sum((s - sum(srs) / 40) ** 2 for s in srs) / 39
    dsr = deflated_sharpe(best, n_trials=40, trial_sharpe_variance=var).value
    assert dsr < 0.95  # the best of 40 noise strategies is not significant


def test_ess_equals_n_for_independent_noise_and_shrinks_for_autocorrelation() -> None:
    iid = _gauss(2000, 0.0, 1.0, seed=3)
    assert effective_sample_size(iid) == pytest.approx(2000, rel=0.15)
    rng = random.Random(4)
    ar = [0.0]
    for _ in range(1999):
        ar.append(0.8 * ar[-1] + rng.gauss(0, 1))
    assert effective_sample_size(ar) < 600


def test_ess_never_inflates_beyond_n() -> None:
    alt = [(-1.0) ** i for i in range(400)]  # strongly negative lag-1
    assert effective_sample_size(alt) <= 400


def test_psr_with_autocorrelation_correction_is_less_confident() -> None:
    rng = random.Random(5)
    x = [0.0]
    for _ in range(999):
        x.append(0.7 * x[-1] + rng.gauss(0.0004, 0.01))
    plain = probabilistic_sharpe(x, benchmark=0.0).value
    corrected = probabilistic_sharpe(x, benchmark=0.0, autocorrelation_adjusted=True)
    assert corrected.n_effective < 1000
    assert abs(corrected.value - 0.5) <= abs(plain - 0.5)


def test_pbo_near_half_on_pure_noise() -> None:
    rng = random.Random(6)
    rows = [[rng.gauss(0, 0.01) for _ in range(20)] for _ in range(800)]
    out = probability_of_backtest_overfitting(rows, n_blocks=10)
    assert 0.3 < out.value < 0.75
    assert out.n_combinations == math.comb(10, 5)


def test_pbo_low_when_one_configuration_has_a_real_edge() -> None:
    rng = random.Random(7)
    rows = [[rng.gauss(0.002 if j == 0 else 0.0, 0.01) for j in range(15)] for _ in range(800)]
    assert probability_of_backtest_overfitting(rows, n_blocks=8).value < 0.1


def test_pbo_refuses_bad_shapes() -> None:
    assert isinstance(probability_of_backtest_overfitting([[0.1]] * 100, n_blocks=8), Unmeasured)
    assert isinstance(probability_of_backtest_overfitting([[0.1, 0.2]] * 100, n_blocks=7), Unmeasured)
    assert isinstance(probability_of_backtest_overfitting([[0.1, 0.2]] * 10, n_blocks=8), Unmeasured)
    assert isinstance(probability_of_backtest_overfitting([[0.1, float("nan")]] * 100, n_blocks=8), Unmeasured)
