"""Moving-block bootstrap over dates for a per-row statistic.

Rows that share a date (a pooled panel of symbols) are resampled together, so
cross-sectional dependence on one day is not mistaken for independent
evidence; blocks of consecutive dates keep serial dependence. Künsch (1989),
"The jackknife and the bootstrap for general stationary observations",
Ann. Statist. 17(3). Re-implemented.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd


def date_block_bootstrap(
    values: np.ndarray, dates: np.ndarray, *, block: int, n_boot: int, seed: int
) -> dict[str, float] | None:
    """Mean of ``values`` with a moving-block (over dates) bootstrap CI and one-sided p.

    Rows sharing a date (pooled units) are resampled together. ``None`` when
    there are fewer than two blocks of dates: unmeasured, not a pass.
    """
    df = pd.DataFrame({"v": values, "d": dates}).groupby("d")["v"].agg(["sum", "count"])
    s, c = df["sum"].to_numpy(float), df["count"].to_numpy(float)
    n = len(s)
    if n < 2 * block or not np.all(np.isfinite(s)):
        return None
    rng = np.random.default_rng(seed)
    nb = math.ceil(n / block)
    starts = rng.integers(0, n - block + 1, size=(n_boot, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n_boot, -1)[:, :n]
    means = s[idx].sum(axis=1) / c[idx].sum(axis=1)
    mean = float(s.sum() / c.sum())
    se = float(means.std(ddof=1))
    z = mean / se if se > 0 else math.inf if mean > 0 else -math.inf if mean < 0 else 0.0
    return {
        "mean": mean,
        "ci_low": float(np.quantile(means, 0.025)),
        "ci_high": float(np.quantile(means, 0.975)),
        "se": se,
        "p": float(0.5 * math.erfc(z / math.sqrt(2))),
    }


__all__ = ["date_block_bootstrap"]
