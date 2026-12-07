# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Split-conformal prediction intervals from held-out residuals.

Residuals must come from data the model was NOT fitted on. With n calibration
residuals and coverage c, the half-width is the ceil((n+1)c)-th smallest
absolute residual, which gives marginal coverage >= c for exchangeable data. If
that rank exceeds n there is not enough calibration data for the requested
coverage, and the function refuses rather than return an unbounded or optimistic
interval. Exchangeability is an assumption; market regimes can break it.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

from ai.forecast.contract import ForecastError, PredictionInterval


def conformal_half_width(residuals: Sequence[float], coverage: float) -> float:
    if not 0.0 < coverage < 1.0:
        raise ForecastError(f"coverage must be in (0, 1), got {coverage!r}")
    arr = np.abs(np.asarray(residuals, dtype=float))
    if arr.ndim != 1 or arr.size == 0 or not np.all(np.isfinite(arr)):
        raise ForecastError("residuals must be a non-empty 1-D array of finite numbers")
    n = arr.size
    rank = math.ceil((n + 1) * coverage)
    if rank > n:
        raise ForecastError(f"{n} calibration residuals are too few for coverage {coverage}; need >= {rank}")
    return float(np.sort(arr)[rank - 1])


def conformal_interval(point: float, residuals: Sequence[float], coverage: float) -> PredictionInterval:
    h = conformal_half_width(residuals, coverage)
    return PredictionInterval(coverage=coverage, lower=point - h, upper=point + h)
