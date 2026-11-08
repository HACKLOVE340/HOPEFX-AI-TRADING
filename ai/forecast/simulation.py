# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Seeded Monte Carlo scenario helper. Output is always kind="simulation".

A simulation is conditional on its sampler: it says what the stated model
implies, not what will happen. Seed and path count are recorded in the
assumptions so a run can be reproduced. Separate from ``risk.advanced_analytics``
whose results are risk metrics, not governed forecast records.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime, timedelta

import numpy as np

from ai.forecast.contract import Forecast, ForecastError, PredictionInterval

Sampler = Callable[[np.random.Generator, int], np.ndarray]


def normal_sampler(mean: float, std: float) -> Sampler:
    if std < 0:
        raise ForecastError("std must be non-negative")
    return lambda rng, n: rng.normal(mean, std, size=n)


def monte_carlo_scenario(
    *,
    forecast_id: str,
    target: str,
    model_id: str,
    sampler: Sampler,
    assumptions: Sequence[str],
    issued_at: datetime,
    data_cutoff: datetime,
    horizon: timedelta,
    seed: int,
    n_paths: int = 10_000,
    coverages: Sequence[float] = (0.9,),
) -> Forecast:
    if n_paths < 1:
        raise ForecastError("n_paths must be >= 1")
    if not assumptions:
        raise ForecastError("a simulation must state its assumptions")
    samples = np.asarray(sampler(np.random.default_rng(seed), n_paths), dtype=float)
    if samples.shape != (n_paths,) or not np.all(np.isfinite(samples)):
        raise ForecastError("sampler must return n_paths finite values")
    intervals = tuple(
        PredictionInterval(c, *(float(q) for q in np.quantile(samples, [(1 - c) / 2, 1 - (1 - c) / 2])))
        for c in coverages
    )
    return Forecast(
        forecast_id=forecast_id,
        kind="simulation",
        target=target,
        horizon=horizon,
        issued_at=issued_at,
        data_cutoff=data_cutoff,
        model_id=model_id,
        point=float(np.median(samples)),
        intervals=intervals,
        assumptions=(*assumptions, f"seed={seed}", f"n_paths={n_paths}"),
    )
