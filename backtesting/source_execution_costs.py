"""Source-specific, auditable execution costs for paper simulations.

The checked-in JSON is deliberately separate from broker credentials and live
account settings. It models market-order/taker execution against OHLCV data,
which has no executable ask stream. Every profile carries an assumption status
and source URLs so reports can distinguish observed data from assumptions.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_DEFAULT_PATH = Path(__file__).resolve().parents[1] / "config" / "execution_costs.json"


def canonical_symbol(symbol: str) -> str:
    return "".join(ch for ch in str(symbol).upper() if ch.isalnum())


@dataclass(frozen=True)
class SourceCost:
    source: str
    symbol: str
    half_spread_bps: float
    fee_bps_per_side: float
    slippage_bps_per_side: float
    lot_size_units: float
    financing_long_usd_per_lot_night: float
    financing_short_usd_per_lot_night: float
    source_urls: tuple[str, ...]
    provenance_status: str
    spread_note: str
    fee_note: str
    financing_note: str

    def adverse_fill_fraction(self, cost_multiplier: float = 1.0) -> float:
        """Per-side adverse price movement from spread plus slippage."""
        if cost_multiplier <= 0:
            raise ValueError("cost_multiplier must be positive")
        return (self.half_spread_bps + self.slippage_bps_per_side) / 10_000.0 * cost_multiplier

    def fee_fraction(self, cost_multiplier: float = 1.0) -> float:
        """Per-side explicit trading fee as a fraction of notional."""
        if cost_multiplier <= 0:
            raise ValueError("cost_multiplier must be positive")
        return self.fee_bps_per_side / 10_000.0 * cost_multiplier

    def financing_charge_usd(
        self, lots: float, side: str, weekday: int | None = None, cost_multiplier: float = 1.0
    ) -> float:
        """Signed financing charge: positive is a cost, negative is a credit."""
        if lots < 0 or cost_multiplier <= 0:
            raise ValueError("lots must be non-negative and cost_multiplier positive")
        rate = (
            self.financing_long_usd_per_lot_night
            if side.lower() in {"long", "buy"}
            else self.financing_short_usd_per_lot_night
        )
        multiplier = 3.0 if weekday == 2 else 1.0
        return rate * lots * multiplier * cost_multiplier

    def summary(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "symbol": self.symbol,
            "half_spread_bps": self.half_spread_bps,
            "fee_bps_per_side": self.fee_bps_per_side,
            "slippage_bps_per_side": self.slippage_bps_per_side,
            "lot_size_units": self.lot_size_units,
            "financing_long_usd_per_lot_night": self.financing_long_usd_per_lot_night,
            "financing_short_usd_per_lot_night": self.financing_short_usd_per_lot_night,
            "source_urls": list(self.source_urls),
            "provenance_status": self.provenance_status,
            "spread_note": self.spread_note,
            "fee_note": self.fee_note,
            "financing_note": self.financing_note,
        }


class SourceExecutionCostBook:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path or _DEFAULT_PATH)
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        if payload.get("schema_version") != 1:
            raise ValueError("unsupported execution-cost profile schema")
        self.payload = payload
        self._profiles: dict[tuple[str, str], SourceCost] = {}
        for source, source_data in payload.get("sources", {}).items():
            common = {
                "source_urls": tuple(source_data.get("source_urls", [])),
                "provenance_status": str(source_data.get("provenance_status", "unverified")),
                "spread_note": str(source_data.get("spread_note", "")),
                "fee_note": str(source_data.get("fee_note", "")),
                "financing_note": str(source_data.get("financing_note", "")),
            }
            for symbol, values in source_data.get("symbols", {}).items():
                financing = values.get("financing_usd_per_lot_night", {})
                profile = SourceCost(
                    source=source,
                    symbol=canonical_symbol(symbol),
                    half_spread_bps=float(values["half_spread_bps"]),
                    fee_bps_per_side=float(values["fee_bps_per_side"]),
                    slippage_bps_per_side=float(values["slippage_bps_per_side"]),
                    lot_size_units=float(values["lot_size_units"]),
                    financing_long_usd_per_lot_night=float(financing.get("long", 0.0)),
                    financing_short_usd_per_lot_night=float(financing.get("short", 0.0)),
                    **common,  # type: ignore[arg-type]
                )
                self._profiles[(source, profile.symbol)] = profile

    def get(self, source: str, symbol: str) -> SourceCost:
        key = (source, canonical_symbol(symbol))
        try:
            return self._profiles[key]
        except KeyError as exc:
            raise KeyError(
                f"no source-specific execution-cost profile for source={source!r} symbol={symbol!r}"
            ) from exc

    def summaries(self) -> list[dict[str, Any]]:
        return [profile.summary() for profile in self._profiles.values()]
