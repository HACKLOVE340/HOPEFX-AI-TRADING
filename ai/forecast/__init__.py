# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Governed forecast / scenario contract (spec §4.1 and §7.3).

Nothing here is wired to trading. A ``Forecast`` is labelled by construction and
can never claim to be an observation; see ``contract.py``.
"""

from ai.forecast.calibration import CalibrationReport, evaluate_calibration, pinball_loss
from ai.forecast.conformal import conformal_half_width, conformal_interval
from ai.forecast.contract import (
    FORECAST_KINDS,
    Forecast,
    ForecastError,
    OutcomeLedger,
    OutcomeRecord,
    PredictionInterval,
)
from ai.forecast.simulation import monte_carlo_scenario, normal_sampler

__all__ = [
    "FORECAST_KINDS",
    "CalibrationReport",
    "Forecast",
    "ForecastError",
    "OutcomeLedger",
    "OutcomeRecord",
    "PredictionInterval",
    "conformal_half_width",
    "conformal_interval",
    "evaluate_calibration",
    "monte_carlo_scenario",
    "normal_sampler",
    "pinball_loss",
]
