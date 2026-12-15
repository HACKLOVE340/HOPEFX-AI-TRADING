# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""HAR volatility shadow monitor (Phase 6.1 / ADR 0072).

Records HAR volatility forecasts alongside subsequent realized volatility in
shadow mode without modifying order sizing. ``RISK_VOL_TARGETING_ENABLED``
remains ``false`` by default until validated on a fresh live feed.
"""

from __future__ import annotations

import math
import os
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


def vol_targeting_enabled() -> bool:
    """Return True only when ``RISK_VOL_TARGETING_ENABLED`` is explicitly enabled."""
    return os.getenv("RISK_VOL_TARGETING_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class HARShadowRecord:
    symbol: str
    horizon: str
    forecast_vol: float
    realized_vol: float | None
    recorded_at: str


class HARShadowMonitor:
    """Bounded in-memory shadow monitor comparing HAR forecasts to realized volatility."""

    def __init__(self, *, max_records: int = 500) -> None:
        self._records: deque[HARShadowRecord] = deque(maxlen=max(1, int(max_records)))

    def record(
        self,
        symbol: str,
        *,
        forecast_vol: float,
        realized_vol: float | None = None,
        horizon: str = "1d",
        recorded_at: str | None = None,
    ) -> HARShadowRecord:
        if not math.isfinite(forecast_vol) or forecast_vol < 0:
            raise ValueError("forecast_vol must be a finite non-negative float")
        if realized_vol is not None and (not math.isfinite(realized_vol) or realized_vol < 0):
            raise ValueError("realized_vol must be a finite non-negative float or None")
        rec = HARShadowRecord(
            symbol=str(symbol).upper(),
            horizon=str(horizon),
            forecast_vol=float(forecast_vol),
            realized_vol=float(realized_vol) if realized_vol is not None else None,
            recorded_at=recorded_at or datetime.now(UTC).isoformat(),
        )
        self._records.append(rec)
        return rec

    def summary(self, *, symbol: str | None = None) -> dict[str, Any]:
        rows = [r for r in self._records if symbol is None or r.symbol == str(symbol).upper()]
        paired = [r for r in rows if r.realized_vol is not None]
        if not paired:
            return {
                "vol_targeting_enabled": vol_targeting_enabled(),
                "total_records": len(rows),
                "paired_records": 0,
                "mae": None,
                "rmse": None,
                "measured": False,
            }
        errors = [r.forecast_vol - float(r.realized_vol) for r in paired]
        mae = sum(abs(e) for e in errors) / len(errors)
        rmse = math.sqrt(sum(e * e for e in errors) / len(errors))
        return {
            "vol_targeting_enabled": vol_targeting_enabled(),
            "total_records": len(rows),
            "paired_records": len(paired),
            "mae": round(mae, 6),
            "rmse": round(rmse, 6),
            "measured": True,
        }


__all__ = ["HARShadowMonitor", "HARShadowRecord", "vol_targeting_enabled"]
