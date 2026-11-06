# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Mean Reversion Trading Strategy

This strategy trades when price deviates significantly from its mean,
expecting it to revert back to the average.
"""

from datetime import datetime, timezone

UTC = timezone.utc
from typing import Any

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy, StrategyConfig


class MeanReversionStrategy(BaseStrategy):
    """
    Mean Reversion Strategy using Bollinger Bands.

    Buys when price is below lower band (oversold).
    Sells when price is above upper band (overbought).
    """

    def __init__(
        self,
        name: str,
        symbol: str,
        config: StrategyConfig,
        period: int = 20,
        std_dev: float = 2.0,
    ):
        """
        Initialize mean reversion strategy.

        Args:
            name: Strategy name
            symbol: Trading symbol
            config: Configuration manager
            period: Moving average period
            std_dev: Standard deviation multiplier for bands
        """
        super().__init__(name, symbol, config)
        self.period = period
        self.std_dev = std_dev
        self.position: str | None = None  # tracks current position side: "LONG", "SHORT", or None
        self.logger.info("Mean Reversion Strategy initialized: period=%s, std_dev=%s", period, std_dev)

    def analyze(self, data: Any) -> dict[str, Any]:
        """Return the current band snapshot.

        ``BaseStrategy`` declares ``analyze`` abstract and this class did not
        implement it, so ``MeanReversionStrategy(...)`` raised
        ``TypeError: Can't instantiate abstract class`` — the strategy was
        listed as available and could not be constructed at all.
        """
        frame = data if isinstance(data, pd.DataFrame) else pd.DataFrame(data)
        if frame.empty or "close" not in frame.columns:
            return {"sma": None, "upper_band": None, "lower_band": None, "error": "no close prices"}
        close = frame["close"]
        sma = close.rolling(window=self.period).mean().fillna(close)
        std = close.rolling(window=self.period).std().fillna(0.0)
        price = float(np.nan_to_num(close.iloc[-1], nan=0.0))
        mean = float(np.nan_to_num(sma.iloc[-1], nan=price))
        dev = float(np.nan_to_num(std.iloc[-1], nan=0.0))
        return {
            "price": price,
            "sma": mean,
            "std": dev,
            "upper_band": mean + dev * self.std_dev,
            "lower_band": mean - dev * self.std_dev,
            "zscore": (price - mean) / dev if dev > 0 else 0.0,
        }

    def generate_signal(self, analysis: pd.DataFrame) -> dict[str, Any]:  # type: ignore[override]
        market_data = analysis
        """
        Generate trading signal based on mean reversion.

        Args:
            market_data: DataFrame with OHLCV data

        Returns:
            Dictionary with signal type, confidence, and metadata
        """
        try:
            if len(market_data) < self.period:
                return {
                    "type": "HOLD",
                    "confidence": 0.0,
                    "reason": "Insufficient data",
                    "timestamp": datetime.now(UTC),
                }

            # Calculate Bollinger Bands
            close = market_data["close"]
            sma = close.rolling(window=self.period).mean().fillna(close)
            std = close.rolling(window=self.period).std().fillna(0.0)

            upper_band = sma + (std * self.std_dev)
            lower_band = sma - (std * self.std_dev)

            # Current values
            current_price = float(np.nan_to_num(close.iloc[-1], nan=0.0))
            current_sma = float(np.nan_to_num(sma.iloc[-1], nan=current_price))
            current_upper = float(np.nan_to_num(upper_band.iloc[-1], nan=current_price))
            current_lower = float(np.nan_to_num(lower_band.iloc[-1], nan=current_price))

            # Calculate distance from bands (normalized)
            band_width = current_upper - current_lower
            if abs(band_width) < 1e-8:
                return {"type": "HOLD", "confidence": 0.0, "reason": "Zero band width"}

            # Distance from bands as percentage
            distance_from_lower = (current_price - current_lower) / band_width
            distance_from_upper = (current_upper - current_price) / band_width

            # Generate signals
            signal_type = "HOLD"
            confidence = 0.0
            reason = ""

            # BUY when price touches or goes below lower band (oversold)
            if current_price <= current_lower:
                signal_type = "BUY"
                confidence = min(0.9, 0.5 + abs(distance_from_lower) * 0.4)
                reason = f"Price below lower band (oversold): {current_price:.5f} < {current_lower:.5f}"

            # SELL when price touches or goes above upper band (overbought)
            elif current_price >= current_upper:
                signal_type = "SELL"
                confidence = min(0.9, 0.5 + abs(distance_from_upper) * 0.4)
                reason = f"Price above upper band (overbought): {current_price:.5f} > {current_upper:.5f}"

            # SELL if we're long and price returns to mean
            elif hasattr(self, "position") and self.position == "LONG" and current_price >= current_sma:
                signal_type = "SELL"
                confidence = 0.6
                reason = f"Price reverted to mean: {current_price:.5f} >= {current_sma:.5f}"

            # BUY to close if we're short and price returns to mean
            elif hasattr(self, "position") and self.position == "SHORT" and current_price <= current_sma:
                signal_type = "BUY"
                confidence = 0.6
                reason = f"Price reverted to mean: {current_price:.5f} <= {current_sma:.5f}"

            else:
                reason = f"Price within bands: {current_lower:.5f} < {current_price:.5f} < {current_upper:.5f}"

            return {
                "type": signal_type,
                "confidence": confidence,
                "reason": reason,
                "timestamp": datetime.now(UTC),
                "metadata": {
                    "price": current_price,
                    "sma": current_sma,
                    "upper_band": current_upper,
                    "lower_band": current_lower,
                    "band_width": band_width,
                },
            }

        except Exception as e:
            self.logger.error("Error generating signal: %s", e)

            return {
                "type": "HOLD",
                "confidence": 0.0,
                "reason": f"Error: {e!s}",
                "timestamp": datetime.now(UTC),
            }
