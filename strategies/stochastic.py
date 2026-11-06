# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Stochastic Oscillator Trading Strategy

This strategy uses the Stochastic Oscillator to identify overbought/oversold conditions.
"""

from datetime import datetime, timezone

UTC = timezone.utc
from typing import Any

import pandas as pd

from strategies.base import BaseStrategy, StrategyConfig


class StochasticStrategy(BaseStrategy):
    """
    Stochastic Oscillator trading strategy.

    Uses %K and %D lines to identify momentum and reversals.
    """

    def __init__(
        self,
        name: str,
        symbol: str,
        config: StrategyConfig,
        k_period: int = 14,
        d_period: int = 3,
        oversold: float = 20,
        overbought: float = 80,
    ):
        """
        Initialize Stochastic strategy.

        Args:
            name: Strategy name
            symbol: Trading symbol
            config: Configuration manager
            k_period: %K period
            d_period: %D smoothing period
            oversold: Oversold threshold
            overbought: Overbought threshold
        """
        super().__init__(name, symbol, config)
        self.k_period = k_period
        self.d_period = d_period
        self.oversold = oversold
        self.overbought = overbought
        self.logger.info(
            "Stochastic Strategy initialized: k=%s, d=%s, oversold=%s, overbought=%s",
            k_period,
            d_period,
            oversold,
            overbought,
        )

    def calculate_stochastic(self, market_data: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
        """
        Calculate Stochastic Oscillator.

        Args:
            market_data: DataFrame with OHLCV data

        Returns:
            Tuple of (%K, %D)
        """
        high = market_data["high"]
        low = market_data["low"]
        close = market_data["close"]

        # Calculate %K
        lowest_low = low.rolling(window=self.k_period).min()
        highest_high = high.rolling(window=self.k_period).max()

        denom = (highest_high - lowest_low).replace(0, float("nan"))
        k_percent = (100 * ((close - lowest_low) / denom)).fillna(50.0)

        # Calculate %D (SMA of %K)
        d_percent = k_percent.rolling(window=self.d_period).mean().fillna(k_percent)

        return k_percent, d_percent

    def analyze(self, data: Any) -> dict[str, Any]:
        """Return the current %K/%D snapshot.

        ``BaseStrategy`` declares ``analyze`` abstract, and this class did not
        implement it — so ``StochasticStrategy(...)`` raised
        ``TypeError: Can't instantiate abstract class`` and the strategy could
        never be constructed, let alone backtested. It was still listed in
        ``strategies/__init__.py`` as one of the thirteen available strategies.

        The backtest path calls ``generate_signal(DataFrame)`` directly and does
        not need this, but the ABC does, and callers that follow the documented
        ``analyze() → generate_signal()`` contract deserve a real answer rather
        than a stub.
        """
        frame = data if isinstance(data, pd.DataFrame) else pd.DataFrame(data)
        if frame.empty or not {"high", "low", "close"} <= set(frame.columns):
            return {"k": None, "d": None, "error": "insufficient OHLC data"}
        k, d = self.calculate_stochastic(frame)
        return {
            "k": float(k.iloc[-1]),
            "d": float(d.iloc[-1]),
            "price": float(frame["close"].iloc[-1]),
            "oversold": self.oversold,
            "overbought": self.overbought,
        }

    def generate_signal(self, analysis: pd.DataFrame) -> dict[str, Any]:  # type: ignore[override]
        market_data = analysis
        """
        Generate trading signal based on Stochastic Oscillator.

        Args:
            market_data: DataFrame with OHLCV data

        Returns:
            Dictionary with signal type, confidence, and metadata
        """
        try:
            min_length = self.k_period + self.d_period
            if len(market_data) < min_length:
                return {
                    "type": "HOLD",
                    "confidence": 0.0,
                    "reason": f"Insufficient data (need {min_length} periods)",
                    "timestamp": datetime.now(UTC),
                }

            # Calculate Stochastic
            k_percent, d_percent = self.calculate_stochastic(market_data)

            # Current values
            current_k = k_percent.iloc[-1]
            current_d = d_percent.iloc[-1]
            current_price = market_data["close"].iloc[-1]

            # Previous values
            prev_k = k_percent.iloc[-2]
            prev_d = d_percent.iloc[-2]

            # Check for NaN
            if pd.isna(current_k) or pd.isna(current_d):
                return {
                    "type": "HOLD",
                    "confidence": 0.0,
                    "reason": "Stochastic calculation resulted in NaN",
                    "timestamp": datetime.now(UTC),
                }

            signal_type = "HOLD"
            confidence = 0.0
            reason = ""

            # BUY signals
            # 1. Bullish crossover in oversold region
            if current_k < self.oversold and prev_k <= prev_d and current_k > current_d:
                signal_type = "BUY"
                confidence = 0.85
                reason = f"Bullish crossover in oversold: %K={current_k:.1f} crossed above %D={current_d:.1f}"

            # 2. Rising from oversold
            elif current_k < self.oversold and current_k > prev_k:
                signal_type = "BUY"
                confidence = 0.70
                reason = f"Rising from oversold: %K={current_k:.1f}"

            # 3. Exiting oversold zone
            elif prev_k < self.oversold and current_k > self.oversold:
                signal_type = "BUY"
                confidence = 0.75
                reason = f"Exiting oversold zone: %K={current_k:.1f}"

            # SELL signals
            # 1. Bearish crossover in overbought region
            elif current_k > self.overbought and prev_k >= prev_d and current_k < current_d:
                signal_type = "SELL"
                confidence = 0.85
                reason = f"Bearish crossover in overbought: %K={current_k:.1f} crossed below %D={current_d:.1f}"

            # 2. Falling from overbought
            elif current_k > self.overbought and current_k < prev_k:
                signal_type = "SELL"
                confidence = 0.70
                reason = f"Falling from overbought: %K={current_k:.1f}"

            # 3. Exiting overbought zone
            elif prev_k > self.overbought and current_k < self.overbought:
                signal_type = "SELL"
                confidence = 0.75
                reason = f"Exiting overbought zone: %K={current_k:.1f}"

            # Divergence signals (weaker)
            elif current_k > 50:
                # In bullish territory
                if prev_k > prev_d and current_k < current_d:
                    # Bearish crossover above 50
                    signal_type = "SELL"
                    confidence = 0.55
                    reason = f"Bearish crossover: %K={current_k:.1f} < %D={current_d:.1f}"

            elif current_k < 50:
                # In bearish territory
                if prev_k < prev_d and current_k > current_d:
                    # Bullish crossover below 50
                    signal_type = "BUY"
                    confidence = 0.55
                    reason = f"Bullish crossover: %K={current_k:.1f} > %D={current_d:.1f}"

            if signal_type == "HOLD":
                reason = f"Stochastic neutral: %K={current_k:.1f}, %D={current_d:.1f}"

            return {
                "type": signal_type,
                "confidence": confidence,
                "reason": reason,
                "timestamp": datetime.now(UTC),
                "metadata": {
                    "k_percent": current_k,
                    "d_percent": current_d,
                    "previous_k": prev_k,
                    "previous_d": prev_d,
                    "price": current_price,
                    "oversold_level": self.oversold,
                    "overbought_level": self.overbought,
                },
            }

        except Exception as e:
            self.logger.error("Error generating Stochastic signal: %s", e)

            return {
                "type": "HOLD",
                "confidence": 0.0,
                "reason": f"Error: {e!s}",
                "timestamp": datetime.now(UTC),
            }
