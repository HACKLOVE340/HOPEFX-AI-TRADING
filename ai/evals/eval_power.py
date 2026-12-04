# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""How many eval items a category needs: CI width and minimum detectable effects.

Normal approximations to the binomial, stdlib only. They are optimistic for the
small n and extreme rates seen here, and they assume independent items; items
generated from one template are correlated, so the effective n is lower than the
item count (``design_effect`` lets a caller say by how much).

* ``ci_half_width(n, p)``         -- 95% Wald half-width of a pass rate.
* ``mde_vs_floor(n, p0, ...)``    -- smallest pass rate above a fixed floor ``p0``
  (e.g. the best constant reply) a one-sided test detects with the given power.
* ``mde_paired(n, discordant, ...)`` -- smallest difference between two models on
  the SAME items (McNemar, normal approximation) given the expected fraction of
  items on which they disagree.
* ``holm_alpha(alpha, m)``        -- the strictest Holm threshold over ``m`` tests.
"""

from __future__ import annotations

import math
from statistics import NormalDist

_Z = NormalDist()


def _z(q: float) -> float:
    return _Z.inv_cdf(q)


def ci_half_width(n: int, p: float = 0.5, *, level: float = 0.95) -> float:
    if n <= 0:
        raise ValueError("n must be positive")
    return _z(0.5 + level / 2) * math.sqrt(p * (1 - p) / n)


def holm_alpha(alpha: float, m: int) -> float:
    """The first (strictest) Holm step: alpha / m."""
    if m <= 0:
        raise ValueError("m must be positive")
    return alpha / m


def design_effect(n: int, n_templates: int, icc: float) -> float:
    """Effective n for ``n`` items in ``n_templates`` equal clusters with intra-template correlation ``icc``."""
    if n <= 0 or n_templates <= 0 or not 0 <= icc <= 1:
        raise ValueError("bad design")
    m = n / n_templates
    return n / (1 + (m - 1) * icc)


def _bisect(f, lo: float, hi: float) -> float:
    for _ in range(100):
        mid = (lo + hi) / 2
        if f(mid):
            hi = mid
        else:
            lo = mid
    return hi


def mde_vs_floor(n: float, p0: float, *, alpha: float = 0.05, power: float = 0.8) -> float:
    """Smallest p1 - p0 detectable one-sided against a fixed floor ``p0``. Returns ``inf`` if none <= 1."""
    if n <= 0 or not 0 < p0 < 1:
        raise ValueError("need n > 0 and 0 < p0 < 1")
    za, zb = _z(1 - alpha), _z(power)

    def detects(p1: float) -> bool:
        return math.sqrt(n) * (p1 - p0) >= za * math.sqrt(p0 * (1 - p0)) + zb * math.sqrt(p1 * (1 - p1))

    if not detects(1.0):
        return math.inf
    return _bisect(detects, p0, 1.0) - p0


def mde_paired(n: float, discordant: float, *, alpha: float = 0.05, power: float = 0.8) -> float:
    """Smallest paired difference two models must differ by, two-sided McNemar (normal approx).

    ``discordant`` is the expected fraction of items where exactly one model passes.
    The difference cannot exceed ``discordant``; returns ``inf`` if not detectable.
    """
    if n <= 0 or not 0 < discordant <= 1:
        raise ValueError("need n > 0 and 0 < discordant <= 1")
    za, zb = _z(1 - alpha / 2), _z(power)

    def detects(d: float) -> bool:
        if d >= discordant:
            return True
        return math.sqrt(n) * d >= za * math.sqrt(discordant) + zb * math.sqrt(discordant - d * d)

    hi = discordant
    if not (math.sqrt(n) * hi >= za * math.sqrt(discordant) + zb * math.sqrt(max(discordant - hi * hi, 0.0))):
        return math.inf
    return _bisect(detects, 0.0, hi)


def table(ns=(5, 15, 25, 50), *, p0: float = 0.5, discordant: float = 0.4, m: int = 5) -> list[dict[str, float]]:
    """Per-category planning rows: half-width, MDE vs floor and paired, at alpha 0.05 and Holm alpha/m."""
    a = 0.05
    rows = []
    for n in ns:
        rows.append(
            {
                "n": n,
                "ci_half_width_p50": ci_half_width(n, 0.5),
                "mde_vs_floor": mde_vs_floor(n, p0, alpha=a),
                "mde_vs_floor_holm": mde_vs_floor(n, p0, alpha=holm_alpha(a, m)),
                "mde_paired": mde_paired(n, discordant, alpha=a),
                "mde_paired_holm": mde_paired(n, discordant, alpha=holm_alpha(a, m)),
            }
        )
    return rows


__all__ = ["ci_half_width", "design_effect", "holm_alpha", "mde_paired", "mde_vs_floor", "table"]
