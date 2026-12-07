"""Probabilistic and deflated Sharpe ratio, effective sample size, and CSCV PBO.

Sources (methods re-implemented from the papers; no code copied):

* Bailey & Lopez de Prado (2012), "The Sharpe Ratio Efficient Frontier" (PSR).
* Bailey & Lopez de Prado (2014), "The Deflated Sharpe Ratio", JPM 40(5) (DSR,
  expected maximum Sharpe via the Gumbel closed form).
* Bailey, Borwein, Lopez de Prado & Zhu (2017), "The Probability of Backtest
  Overfitting", J. Comp. Finance 20(4) (CSCV, logit rank, PBO).
* Newey & West (1987) Bartlett weights, used for the effective-sample-size
  correction of autocorrelated returns (QUANT_VALIDATION_RESEARCH section 6.4).

Every function returns ``Unmeasured(reason)`` instead of a number when its
input cannot support one. A constant series never yields a Sharpe of 1e15 and a
single trial never yields a "deflated" Sharpe. Sharpe ratios are per period
(not annualised), as the formulas require. Stdlib only.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import NormalDist

_N = NormalDist()
_EULER_GAMMA = 0.5772156649015329
_MIN_OBS = 3
_REL_VAR_TOL = 1e-12


@dataclass(frozen=True)
class Unmeasured:
    reason: str
    value: None = None


@dataclass(frozen=True)
class Moments:
    n: int
    mean: float
    std: float  # population standard deviation
    skew: float
    kurtosis: float  # non-excess (normal = 3)


@dataclass(frozen=True)
class SharpeTest:
    value: float  # probability that the true Sharpe exceeds the benchmark
    sharpe: float
    benchmark: float
    n_obs: int
    n_effective: float
    skew: float
    kurtosis: float


@dataclass(frozen=True)
class PBOResult:
    value: float
    n_combinations: int
    logits: tuple[float, ...]


def _finite(xs: Sequence[float]) -> bool:
    return all(isinstance(x, (int, float)) and math.isfinite(x) for x in xs)


def moments(returns: Sequence[float]) -> Moments:
    xs = [float(x) for x in returns]
    n = len(xs)
    if n == 0:
        raise ValueError("moments of an empty series")
    mean = sum(xs) / n
    m2 = sum((x - mean) ** 2 for x in xs) / n
    if m2 <= 0:
        return Moments(n, mean, 0.0, 0.0, 3.0)
    m3 = sum((x - mean) ** 3 for x in xs) / n
    m4 = sum((x - mean) ** 4 for x in xs) / n
    return Moments(n, mean, math.sqrt(m2), m3 / m2**1.5, m4 / m2**2)


def _degenerate_variance(xs: Sequence[float], m: Moments) -> bool:
    scale = max(abs(m.mean), max((abs(x) for x in xs), default=0.0), 1e-300)
    return m.std <= math.sqrt(_REL_VAR_TOL) * scale


def effective_sample_size(returns: Sequence[float], max_lag: int | None = None) -> float:
    """n / (1 + 2 * sum_k w_k * rho_k), Bartlett weights, never above n.

    Negative autocorrelation would raise the figure above n; it is capped at n
    so the correction can only make a test more conservative.
    """
    xs = [float(x) for x in returns]
    n = len(xs)
    if n < _MIN_OBS:
        return float(n)
    mean = sum(xs) / n
    dev = [x - mean for x in xs]
    c0 = sum(d * d for d in dev) / n
    if c0 <= 0:
        return float(n)
    lags = max_lag if max_lag is not None else int(math.floor(4 * (n / 100) ** (2 / 9)))
    lags = max(1, min(lags, n - 1))
    total = 0.0
    for k in range(1, lags + 1):
        rho = sum(dev[i] * dev[i - k] for i in range(k, n)) / n / c0
        total += (1 - k / (lags + 1)) * rho
    denom = 1 + 2 * total
    if denom <= 0:
        return float(n)
    return min(float(n), n / denom)


def _sharpe_test(m: Moments, sharpe: float, benchmark: float, n_eff: float) -> SharpeTest | Unmeasured:
    if n_eff <= 1:
        return Unmeasured("fewer than two effective observations")
    var_term = 1 - m.skew * sharpe + (m.kurtosis - 1) / 4 * sharpe * sharpe
    if var_term <= 0:
        return Unmeasured("non-positive Sharpe variance term (extreme skew/kurtosis)")
    z = (sharpe - benchmark) * math.sqrt(n_eff - 1) / math.sqrt(var_term)
    return SharpeTest(_N.cdf(z), sharpe, benchmark, m.n, n_eff, m.skew, m.kurtosis)


def probabilistic_sharpe(
    returns: Sequence[float],
    *,
    benchmark: float = 0.0,
    autocorrelation_adjusted: bool = False,
) -> SharpeTest | Unmeasured:
    xs = list(returns)
    if len(xs) < _MIN_OBS:
        return Unmeasured(f"need at least {_MIN_OBS} observations, got {len(xs)}")
    if not _finite(xs):
        return Unmeasured("non-finite return")
    m = moments(xs)
    if _degenerate_variance(xs, m):
        return Unmeasured("zero variance: Sharpe ratio undefined")
    n_eff = effective_sample_size(xs) if autocorrelation_adjusted else float(m.n)
    return _sharpe_test(m, m.mean / m.std, benchmark, n_eff)


def expected_max_sharpe(*, n_trials: int, trial_sharpe_variance: float) -> float | Unmeasured:
    """E[max SR] of n_trials independent zero-skill trials (Gumbel closed form)."""
    if n_trials < 2:
        return Unmeasured("expected maximum needs at least two trials")
    if not math.isfinite(trial_sharpe_variance) or trial_sharpe_variance < 0:
        return Unmeasured("trial Sharpe variance must be finite and non-negative")
    a = _N.inv_cdf(1 - 1 / n_trials)
    b = _N.inv_cdf(1 - 1 / (n_trials * math.e))
    return math.sqrt(trial_sharpe_variance) * ((1 - _EULER_GAMMA) * a + _EULER_GAMMA * b)


def deflated_sharpe(
    returns: Sequence[float],
    *,
    n_trials: int,
    trial_sharpe_variance: float,
    autocorrelation_adjusted: bool = False,
) -> SharpeTest | Unmeasured:
    """PSR against the Sharpe the best of n_trials skill-less trials would show."""
    sr0 = expected_max_sharpe(n_trials=n_trials, trial_sharpe_variance=trial_sharpe_variance)
    if isinstance(sr0, Unmeasured):
        return sr0
    return probabilistic_sharpe(returns, benchmark=sr0, autocorrelation_adjusted=autocorrelation_adjusted)


def deflated_sharpe_from_moments(
    *,
    sharpe: float,
    n_obs: int,
    skew: float,
    kurtosis: float,
    n_trials: int,
    trial_sharpe_variance: float,
) -> SharpeTest | Unmeasured:
    """DSR when only a run's summary moments were recorded (see `trials.py`)."""
    if not _finite([sharpe, skew, kurtosis]) or n_obs < _MIN_OBS:
        return Unmeasured("summary moments missing, non-finite, or too few observations")
    sr0 = expected_max_sharpe(n_trials=n_trials, trial_sharpe_variance=trial_sharpe_variance)
    if isinstance(sr0, Unmeasured):
        return sr0
    m = Moments(int(n_obs), float("nan"), float("nan"), float(skew), float(kurtosis))
    return _sharpe_test(m, float(sharpe), sr0, float(n_obs))


def probability_of_backtest_overfitting(
    returns_by_period: Sequence[Sequence[float]], *, n_blocks: int = 16
) -> PBOResult | Unmeasured:
    """CSCV: rows are periods, columns are configurations.

    For every split of the S blocks into halves, pick the configuration with the
    best in-sample Sharpe and record the logit of its out-of-sample relative
    rank. PBO is the share of splits where that logit is <= 0.
    """
    rows = [list(r) for r in returns_by_period]
    t = len(rows)
    if t == 0 or any(len(r) != len(rows[0]) for r in rows):
        return Unmeasured("ragged or empty return matrix")
    n_cfg = len(rows[0])
    if n_cfg < 2:
        return Unmeasured("need at least two configurations")
    if n_blocks < 2 or n_blocks % 2:
        return Unmeasured("n_blocks must be an even number >= 2")
    if t < 2 * n_blocks:
        return Unmeasured(f"need at least {2 * n_blocks} periods for {n_blocks} blocks")
    if not all(_finite(r) for r in rows):
        return Unmeasured("non-finite return")

    size = t // n_blocks
    # per block, per configuration: (count, sum, sum of squares)
    stats = []
    for b in range(n_blocks):
        chunk = rows[b * size : (b + 1) * size]
        stats.append([(len(chunk), sum(r[j] for r in chunk), sum(r[j] * r[j] for r in chunk)) for j in range(n_cfg)])

    def sharpe(blocks: Sequence[int], j: int) -> float:
        n = sum(stats[b][j][0] for b in blocks)
        s = sum(stats[b][j][1] for b in blocks)
        q = sum(stats[b][j][2] for b in blocks)
        mean = s / n
        var = max(q / n - mean * mean, 0.0)
        return mean / math.sqrt(var) if var > 0 else (math.inf if mean > 0 else -math.inf if mean < 0 else 0.0)

    logits: list[float] = []
    all_blocks = range(n_blocks)
    for is_blocks in itertools.combinations(all_blocks, n_blocks // 2):
        oos_blocks = [b for b in all_blocks if b not in is_blocks]
        is_sr = [sharpe(is_blocks, j) for j in range(n_cfg)]
        best = max(range(n_cfg), key=lambda j: is_sr[j])
        oos_sr = [sharpe(oos_blocks, j) for j in range(n_cfg)]
        rank = 1 + sum(1 for j in range(n_cfg) if oos_sr[j] < oos_sr[best])  # 1..N, higher is better
        omega = rank / (n_cfg + 1)
        logits.append(math.log(omega / (1 - omega)))
    pbo = sum(1 for x in logits if x <= 0) / len(logits)
    return PBOResult(pbo, len(logits), tuple(logits))


__all__ = [
    "Moments",
    "PBOResult",
    "SharpeTest",
    "Unmeasured",
    "deflated_sharpe",
    "deflated_sharpe_from_moments",
    "effective_sample_size",
    "expected_max_sharpe",
    "moments",
    "probabilistic_sharpe",
    "probability_of_backtest_overfitting",
]
