# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Calibration evaluation once outcomes are known."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from ai.forecast.contract import ForecastError, PredictionInterval


def pinball_loss(y: Sequence[float], q_pred: Sequence[float], tau: float) -> float:
    """Mean pinball (quantile) loss of predictions ``q_pred`` at level ``tau``."""
    if not 0.0 < tau < 1.0:
        raise ForecastError(f"tau must be in (0, 1), got {tau!r}")
    yv, qv = np.asarray(y, dtype=float), np.asarray(q_pred, dtype=float)
    if yv.shape != qv.shape or yv.ndim != 1 or yv.size == 0:
        raise ForecastError("y and q_pred must be equal-length non-empty 1-D sequences")
    diff = yv - qv
    return float(np.mean(np.maximum(tau * diff, (tau - 1.0) * diff)))


@dataclass(frozen=True)
class CalibrationReport:
    n: int
    nominal_coverage: float
    empirical_coverage: float
    mean_width: float
    mean_pinball: float  # average over the lower and upper quantile levels


def evaluate_calibration(intervals: Sequence[PredictionInterval], outcomes: Sequence[float]) -> CalibrationReport:
    """Score intervals of a single nominal coverage against realised outcomes."""
    if len(intervals) != len(outcomes) or not intervals:
        raise ForecastError("intervals and outcomes must be equal-length and non-empty")
    levels = {i.coverage for i in intervals}
    if len(levels) != 1:
        raise ForecastError("evaluate one nominal coverage level at a time")
    c = levels.pop()
    y = np.asarray(outcomes, dtype=float)
    lo = np.array([i.lower for i in intervals])
    hi = np.array([i.upper for i in intervals])
    t_lo, t_hi = (1.0 - c) / 2.0, 1.0 - (1.0 - c) / 2.0
    return CalibrationReport(
        n=len(intervals),
        nominal_coverage=c,
        empirical_coverage=float(np.mean((y >= lo) & (y <= hi))),
        mean_width=float(np.mean(hi - lo)),
        mean_pinball=0.5 * (pinball_loss(y, lo, t_lo) + pinball_loss(y, hi, t_hi)),  # type: ignore[arg-type]
    )
