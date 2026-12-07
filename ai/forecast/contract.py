# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The forecast record and the append-only outcome ledger.

## Labelled by construction

``kind`` is one of forecast / scenario / hypothesis / simulation. "observed" is
refused by name: something that has not happened yet must never be stored in a
shape that a reader could take for a measurement. Scenarios and hypotheses are
conditional, so they must state their assumptions.

## No look-ahead

``data_cutoff`` is the latest available_time of any input and must not be after
``issued_at``. A forecast whose inputs postdate its issue time is refused.

## Outcomes are attached once, and only after the horizon

``OutcomeLedger`` is append-only. A forecast cannot be resolved before
``issued_at + horizon``, cannot be resolved twice, and only ``kind="forecast"``
is scoreable: scoring a conditional scenario against one realised path would
read as a calibration result it is not.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

FORECAST_KINDS: Final = frozenset({"forecast", "scenario", "hypothesis", "simulation"})
_NEEDS_ASSUMPTIONS: Final = frozenset({"scenario", "hypothesis"})


class ForecastError(ValueError):
    """A forecast or outcome violated the contract."""


def _finite(name: str, value: float) -> float:
    v = float(value)
    if not math.isfinite(v):
        raise ForecastError(f"{name} must be finite, got {value!r}")
    return v


def _aware(name: str, value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ForecastError(f"{name} must be a timezone-aware datetime")
    return value


@dataclass(frozen=True)
class PredictionInterval:
    """[lower, upper] intended to contain the outcome with probability ``coverage``."""

    coverage: float
    lower: float
    upper: float

    def __post_init__(self) -> None:
        if not 0.0 < self.coverage < 1.0:
            raise ForecastError(f"coverage must be in (0, 1), got {self.coverage!r}")
        lo, hi = _finite("lower", self.lower), _finite("upper", self.upper)
        if lo > hi:
            raise ForecastError(f"lower {lo} exceeds upper {hi}")

    @property
    def width(self) -> float:
        return self.upper - self.lower

    def contains(self, value: float) -> bool:
        return self.lower <= value <= self.upper


@dataclass(frozen=True)
class Forecast:
    forecast_id: str
    kind: str
    target: str
    horizon: timedelta
    issued_at: datetime
    data_cutoff: datetime
    model_id: str
    point: float | None = None
    intervals: tuple[PredictionInterval, ...] = ()
    assumptions: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.kind == "observed":
            raise ForecastError("a Forecast can never be kind='observed'")
        if self.kind not in FORECAST_KINDS:
            raise ForecastError(f"kind must be one of {sorted(FORECAST_KINDS)}, got {self.kind!r}")
        for name in ("forecast_id", "target", "model_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ForecastError(f"{name} is required")
        if not isinstance(self.horizon, timedelta) or self.horizon <= timedelta(0):
            raise ForecastError("horizon must be a positive timedelta")
        issued, cutoff = _aware("issued_at", self.issued_at), _aware("data_cutoff", self.data_cutoff)
        if cutoff > issued:
            raise ForecastError(f"data_cutoff {cutoff.isoformat()} is after issued_at {issued.isoformat()}: look-ahead")
        if self.point is not None:
            _finite("point", self.point)
        object.__setattr__(self, "intervals", tuple(self.intervals))
        object.__setattr__(self, "assumptions", tuple(self.assumptions))
        if not all(isinstance(i, PredictionInterval) for i in self.intervals):
            raise ForecastError("intervals must be PredictionInterval instances")
        if self.kind in _NEEDS_ASSUMPTIONS and (
            not self.assumptions or any(not isinstance(a, str) or not a.strip() for a in self.assumptions)
        ):
            raise ForecastError(f"kind={self.kind!r} requires a non-empty list of non-blank assumptions")
        if self.kind == "forecast" and self.point is None and not self.intervals:
            raise ForecastError("a forecast needs a point estimate or at least one interval")

    @property
    def horizon_end(self) -> datetime:
        return self.issued_at + self.horizon

    @property
    def label(self) -> str:
        """Human-facing label; every rendering of a Forecast should carry it."""
        return f"{self.kind.upper()} (not an observation)"


@dataclass(frozen=True)
class OutcomeRecord:
    forecast_id: str
    value: float
    resolved_at: datetime
    seq: int


class OutcomeLedger:
    """Append-only record of realised outcomes keyed by forecast id."""

    def __init__(self) -> None:
        self._forecasts: dict[str, Forecast] = {}
        self._records: list[OutcomeRecord] = []

    def register(self, forecast: Forecast) -> None:
        if forecast.forecast_id in self._forecasts:
            raise ForecastError(f"forecast {forecast.forecast_id!r} already registered")
        self._forecasts[forecast.forecast_id] = forecast

    def resolve(self, forecast_id: str, value: float, resolved_at: datetime | None = None) -> OutcomeRecord:
        forecast = self._forecasts.get(forecast_id)
        if forecast is None:
            raise ForecastError(f"unknown forecast {forecast_id!r}")
        if forecast.kind != "forecast":
            raise ForecastError(f"only kind='forecast' can be scored, not {forecast.kind!r}")
        if any(r.forecast_id == forecast_id for r in self._records):
            raise ForecastError(f"forecast {forecast_id!r} is already resolved; outcomes are never revised")
        when = _aware("resolved_at", resolved_at or datetime.now(UTC))
        if when < forecast.horizon_end:
            raise ForecastError(
                f"cannot resolve {forecast_id!r} at {when.isoformat()}: horizon ends {forecast.horizon_end.isoformat()}"
            )
        record = OutcomeRecord(forecast_id, _finite("value", value), when, len(self._records))
        self._records.append(record)
        return record

    @property
    def records(self) -> tuple[OutcomeRecord, ...]:
        return tuple(self._records)

    def forecast(self, forecast_id: str) -> Forecast:
        return self._forecasts[forecast_id]

    def resolved_pairs(self) -> list[tuple[Forecast, float]]:
        return [(self._forecasts[r.forecast_id], r.value) for r in self._records]
