# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""What voting and verification can gain at most, computed exactly (stdlib only).

These are models, not measurements. They say what a technique could do under
stated assumptions, so a measured HCB result can be read against them.

**Majority vote, binary, independent samples, per-item accuracy p.**
P(majority right) = sum over k > N/2 of C(N,k) p^k (1-p)^(N-k), ties split
evenly. It rises with N only when p > 1/2: at p=0.7, N=1,5,11,21 give 0.70,
0.84, 0.92, 0.97; at p=0.45 it FALLS: 0.45, 0.41, 0.37, 0.32.

**Plurality with dispersed errors.** If the wrong answers spread over m
values (each (1-p)/m), a correct share below 1/2 can still win the plurality:
p=0.35, m=5 gives 0.35, 0.647, 0.804 at N=1, 11, 21 (ties broken at random).
The compound-intelligence blueprint rounds the N=21 figure to 0.81; the exact
value is 0.804.

**Correlation caps the gain.** Real items are not equally hard. Draw each
item's p from Beta(mean m, concentration k); two samples on one item are then
correlated with rho = 1/(k+1). The vote's accuracy is a beta-binomial sum, and
as N grows it tends to P(p > 1/2), not to 1. With m=0.6: k=2 (rho 0.33) caps
it at 0.637 and N=11 already reaches 0.629, a 3-point gain; k=50 (rho 0.02)
caps it at 0.924 (the blueprint writes 0.93) and N=11 gives 0.734. Samples of
one model share its systematic errors, which is the high-rho regime; and at
temperature 0 every sample is the same (rho = 1, no gain at all).

**Verifier precision caps best-of-N.** Each candidate is right with
probability p; the verifier accepts a right one with TPR and a wrong one with
FPR, so a candidate is accepted with a = p*TPR + (1-p)*FPR. Picking among the
accepted (else one candidate at random):

    P(N) = (1 - (1-a)^N) * p*TPR/a  +  (1-a)^(N-1) * p*(1-TPR)

which tends to p*TPR / (p*TPR + (1-p)*FPR), the verifier's precision. An
oracle verifier at p=0.3 gives 0.76, 0.94, 1.00 at N=4, 8, 16 (the
1-(1-p)^N bound); TPR 0.9 / FPR 0.1 gives 0.65, 0.77 and tends to 0.79;
TPR 0.8 / FPR 0.3 tends to 0.53; TPR 0.7 / FPR 0.5 at p=0.6 tends to 0.68,
barely above the 0.60 of one sample at N times the cost.
"""

from __future__ import annotations

import math
from functools import cache


def majority_vote_accuracy(p: float, n: int) -> float:
    """Independent binary samples; a tie (even N) is right half the time."""
    _check(p, n)
    total = 0.0
    for k in range(n + 1):
        weight = math.comb(n, k) * p**k * (1 - p) ** (n - k)
        if 2 * k > n:
            total += weight
        elif 2 * k == n:
            total += weight / 2
    return total


def plurality_vote_accuracy(p: float, n: int, *, wrong_values: int) -> float:
    """Right answer p; wrong answers spread evenly over `wrong_values` values; random tie-break."""
    _check(p, n)
    if wrong_values < 1:
        raise ValueError("need at least one wrong value")
    q = (1 - p) / wrong_values
    total = 0.0
    for c in range(n + 1):
        ways = _wrong_spreads(n - c, wrong_values, c)
        base = math.factorial(n) / math.factorial(c) * p**c * q ** (n - c)
        total += base * sum(weight / (ties + 1) for ties, weight in ways.items())
    return total


def _wrong_spreads(rest: int, values: int, cap: int) -> dict[int, float]:
    """For counts w_1..w_m summing to `rest`, each <= `cap`: {ties with cap: sum 1/prod(w!)}."""

    @cache
    def go(i: int, r: int) -> tuple[tuple[int, float], ...]:
        if i == values:
            return ((0, 1.0),) if r == 0 else ()
        out: dict[int, float] = {}
        for w in range(min(r, cap) + 1):
            for ties, weight in go(i + 1, r - w):
                key = ties + (1 if w == cap else 0)
                out[key] = out.get(key, 0.0) + weight / math.factorial(w)
        return tuple(out.items())

    return dict(go(0, rest))


def sample_correlation(kappa: float) -> float:
    """Within-item correlation of two samples when p ~ Beta with concentration kappa."""
    if kappa <= 0:
        raise ValueError("kappa must be positive")
    return 1.0 / (kappa + 1.0)


def heterogeneous_majority_accuracy(mean: float, kappa: float, n: int) -> float:
    """Majority-vote accuracy when each item's p ~ Beta(mean*kappa, (1-mean)*kappa)."""
    a, b = _beta_params(mean, kappa)
    total = 0.0
    for k in range(n + 1):
        log_pk = (
            math.lgamma(n + 1)
            - math.lgamma(k + 1)
            - math.lgamma(n - k + 1)
            + _log_beta(a + k, b + n - k)
            - _log_beta(a, b)
        )
        weight = math.exp(log_pk)
        if 2 * k > n:
            total += weight
        elif 2 * k == n:
            total += weight / 2
    return total


def heterogeneous_ceiling(mean: float, kappa: float) -> float:
    """The vote's limit as N grows: P(p > 1/2) under the Beta."""
    a, b = _beta_params(mean, kappa)
    return 1.0 - _regularized_incomplete_beta(0.5, a, b)


def best_of_n_accuracy(p: float, tpr: float, fpr: float, n: int) -> float:
    """Best-of-N with a verifier: pick among accepted, else one candidate at random."""
    _check(p, n)
    for rate in (tpr, fpr):
        if not 0 <= rate <= 1:
            raise ValueError("rates must be in [0, 1]")
    a = p * tpr + (1 - p) * fpr
    if a == 0:
        return p
    return (1 - (1 - a) ** n) * (p * tpr / a) + (1 - a) ** (n - 1) * p * (1 - tpr)


def best_of_n_asymptote(p: float, tpr: float, fpr: float) -> float:
    """The limit as N grows: the verifier's precision at base rate p."""
    accepted = p * tpr + (1 - p) * fpr
    return p if accepted == 0 else p * tpr / accepted


def _check(p: float, n: int) -> None:
    if not 0 <= p <= 1:
        raise ValueError("p must be in [0, 1]")
    if n < 1:
        raise ValueError("n must be at least 1")


def _beta_params(mean: float, kappa: float) -> tuple[float, float]:
    if not 0 < mean < 1 or kappa <= 0:
        raise ValueError("need 0 < mean < 1 and kappa > 0")
    return mean * kappa, (1 - mean) * kappa


def _log_beta(a: float, b: float) -> float:
    return math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)


def _regularized_incomplete_beta(x: float, a: float, b: float) -> float:
    """I_x(a, b) by Lentz's continued fraction (Numerical Recipes 6.4)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(a * math.log(x) + b * math.log1p(-x) - _log_beta(a, b))
    if x > (a + 1) / (a + b + 2):
        return 1.0 - _regularized_incomplete_beta(1 - x, b, a)
    tiny, eps = 1e-300, 1e-15
    c, d = 1.0, 1.0 - (a + b) * x / (a + 1)
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 500):
        for numerator in (
            m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
            -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1)),
        ):
            d = 1.0 + numerator * d
            d = 1.0 / (d if abs(d) > tiny else tiny)
            c = 1.0 + numerator / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1.0) < eps:
            break
    return front * h / a


__all__ = [
    "best_of_n_accuracy",
    "best_of_n_asymptote",
    "heterogeneous_ceiling",
    "heterogeneous_majority_accuracy",
    "majority_vote_accuracy",
    "plurality_vote_accuracy",
    "sample_correlation",
]
