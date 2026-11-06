# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Feature Engineering for Trading ML Models

Comprehensive feature engineering pipeline for creating
technical indicators and derived features from OHLCV data.
"""

import logging

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class TechnicalFeatureEngineer:
    """
    Feature engineering for trading strategies.

    Creates technical indicators and derived features from OHLCV data:
    - Trend indicators (MA, EMA, MACD)
    - Momentum indicators (RSI, Stochastic, ROC)
    - Volatility indicators (Bollinger Bands, ATR)
    - Volume indicators
    - Price patterns
    - Statistical features
    """

    def __init__(self, config: dict | None = None):
        """
        Initialize feature engineer.

        Args:
            config: Configuration with feature settings
        """
        self.config = config or {}
        self.feature_names: list[str] = []
        self.logger = logging.getLogger(__name__)

    def create_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Create all technical features.

        Args:
            df: DataFrame with OHLCV columns

        Returns:
            DataFrame with added features
        """
        df = df.copy()

        # Ensure required columns exist
        required = ["open", "high", "low", "close", "volume"]
        if not all(col in df.columns for col in required):
            raise ValueError(f"DataFrame must contain columns: {required}")

        # Create features
        df = self._add_trend_features(df)
        df = self._add_momentum_features(df)
        df = self._add_volatility_features(df)
        df = self._add_volume_features(df)
        df = self._add_price_patterns(df)
        df = self._add_statistical_features(df)

        # Remove NaN values from feature creation
        df = df.dropna()

        # Store feature names (excluding OHLCV)
        self.feature_names = [col for col in df.columns if col not in required]

        self.logger.info("Created %s features", len(self.feature_names))

        return df

    def _add_trend_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add trend-following indicators."""
        close = df["close"]

        # Simple Moving Averages - min_periods=1 allows computation with fewer rows
        # than the window size, which prevents all rows from being NaN-dropped on
        # small datasets (e.g. sma_200 with n<200).
        for period in [5, 10, 20, 50, 100, 200]:
            df[f"sma_{period}"] = close.rolling(window=period, min_periods=1).mean().fillna(close)

        # Exponential Moving Averages (including 12 and 26 for MACD crossover)
        for period in [5, 10, 12, 20, 26, 50, 100]:
            df[f"ema_{period}"] = close.ewm(span=period, adjust=False, min_periods=1).mean().fillna(close)

        # MACD
        exp1 = close.ewm(span=12, adjust=False, min_periods=1).mean().fillna(close)
        exp2 = close.ewm(span=26, adjust=False, min_periods=1).mean().fillna(close)
        df["macd"] = exp1 - exp2
        df["macd_signal"] = df["macd"].ewm(span=9, adjust=False, min_periods=1).mean().fillna(0.0)
        df["macd_hist"] = df["macd"] - df["macd_signal"]

        # Price relative to MAs
        for period in [20, 50, 200]:
            df[f"close_to_sma_{period}"] = (close - df[f"sma_{period}"]) / df[f"sma_{period}"]

        # MA crossovers (1 if short > long, -1 if short < long)
        df["sma_10_20_cross"] = np.where(df["sma_10"] > df["sma_20"], 1, -1)
        df["sma_20_50_cross"] = np.where(df["sma_20"] > df["sma_50"], 1, -1)
        df["ema_12_26_cross"] = np.where(df["ema_12"] > df["ema_26"], 1, -1)

        return df

    def _add_momentum_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add momentum indicators."""
        close = df["close"]
        high = df["high"]
        low = df["low"]

        # RSI
        for period in [7, 14, 21]:
            delta = close.diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
            rs = gain / loss.replace(0, np.nan)
            rsi = 100 - (100 / (1 + rs))
            # gain=0 & loss=0 (e.g. constant price) → neutral; loss=0 & gain>0 → overbought
            df[f"rsi_{period}"] = np.where(
                loss == 0,
                np.where(gain == 0, 50.0, 100.0),
                rsi,
            )

        # Stochastic Oscillator
        for period in [14, 21]:
            low_min = low.rolling(window=period).min()
            high_max = high.rolling(window=period).max()
            df[f"stoch_k_{period}"] = 100 * (close - low_min) / (high_max - low_min)
            df[f"stoch_d_{period}"] = (
                df[f"stoch_k_{period}"].rolling(window=3, min_periods=1).mean().fillna(df[f"stoch_k_{period}"])
            )

        # Rate of Change (ROC)
        for period in [5, 10, 20]:
            df[f"roc_{period}"] = ((close - close.shift(period)) / close.shift(period)) * 100

        # Momentum
        for period in [5, 10, 20]:
            df[f"momentum_{period}"] = close - close.shift(period)

        # Williams %R
        for period in [14, 21]:
            high_max = high.rolling(window=period).max()
            low_min = low.rolling(window=period).min()
            df[f"williams_r_{period}"] = -100 * (high_max - close) / (high_max - low_min)

        return df

    def _add_volatility_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add volatility indicators."""
        close = df["close"]
        high = df["high"]
        low = df["low"]

        # Bollinger Bands
        for period in [20, 50]:
            sma = close.rolling(window=period, min_periods=1).mean()
            std = close.rolling(window=period, min_periods=2).std().fillna(0.0)
            df[f"bb_upper_{period}"] = sma + (std * 2)
            df[f"bb_lower_{period}"] = sma - (std * 2)
            df[f"bb_width_{period}"] = (df[f"bb_upper_{period}"] - df[f"bb_lower_{period}"]) / sma
            bb_range = df[f"bb_upper_{period}"] - df[f"bb_lower_{period}"]
            df[f"bb_position_{period}"] = np.where(
                bb_range == 0,
                0.5,
                (close - df[f"bb_lower_{period}"]) / bb_range.replace(0, np.nan),
            )

        # Average True Range (ATR)
        for period in [7, 14, 21]:
            high_low = high - low
            high_close = (high - close.shift()).abs()
            low_close = (low - close.shift()).abs()
            true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1).fillna(0.0)
            df[f"atr_{period}"] = true_range.rolling(window=period, min_periods=1).mean().fillna(0.0)

        # Historical Volatility
        close_safe = close.clip(lower=1e-10)
        for period in [10, 20, 30]:
            returns = close_safe.div(close_safe.shift()).map(np.log).fillna(0.0)
            df[f"volatility_{period}"] = returns.rolling(window=period, min_periods=2).std().fillna(0.0) * np.sqrt(252)

        return df

    def _add_volume_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add volume-based indicators."""
        volume = df["volume"]
        close = df["close"]

        # Volume Moving Averages
        for period in [5, 10, 20]:
            df[f"volume_sma_{period}"] = volume.rolling(window=period).mean()
            df[f"volume_ratio_{period}"] = volume / df[f"volume_sma_{period}"]

        # On-Balance Volume (OBV)
        df["obv"] = (np.sign(close.diff()) * volume).fillna(0).cumsum()

        # Volume Price Trend (VPT)
        df["vpt"] = (volume * ((close - close.shift()) / close.shift())).fillna(0).cumsum()

        # Money Flow Index (MFI)
        typical_price = (df["high"] + df["low"] + close) / 3
        money_flow = typical_price * volume

        for period in [14, 21]:
            positive_flow = money_flow.where(typical_price > typical_price.shift(), 0).rolling(window=period).sum()
            negative_flow = money_flow.where(typical_price < typical_price.shift(), 0).rolling(window=period).sum()
            mfi_ratio = positive_flow / negative_flow.replace(0, np.nan)
            mfi = 100 - (100 / (1 + mfi_ratio))
            # negative=0 & positive=0 → neutral; negative=0 & positive>0 → max buying pressure
            df[f"mfi_{period}"] = np.where(
                negative_flow == 0,
                np.where(positive_flow == 0, 50.0, 100.0),
                mfi,
            )

        return df

    def _add_price_patterns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add price pattern features."""
        open_price = df["open"]
        high = df["high"]
        low = df["low"]
        close = df["close"]

        # Candle body and shadow
        df["body"] = close - open_price
        df["body_pct"] = (close - open_price) / open_price
        df["upper_shadow"] = high - np.maximum(open_price, close)
        df["lower_shadow"] = np.minimum(open_price, close) - low
        df["total_range"] = high - low

        # Candle patterns (simplified)
        df["is_bullish"] = (close > open_price).astype(int)
        df["is_bearish"] = (close < open_price).astype(int)
        df["is_doji"] = (np.abs(close - open_price) / (high - low) < 0.1).astype(int)

        # Price gaps
        df["gap"] = open_price - close.shift()
        df["gap_pct"] = df["gap"] / close.shift()

        # Higher highs, lower lows
        df["higher_high"] = (high > high.shift()).astype(int)
        df["lower_low"] = (low < low.shift()).astype(int)
        df["higher_low"] = (low > low.shift()).astype(int)
        df["lower_high"] = (high < high.shift()).astype(int)

        return df

    def _add_statistical_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add statistical features."""
        close = df["close"]

        # Returns
        df["returns_1"] = close.pct_change(fill_method=None)
        df["returns_5"] = close.pct_change(5)
        df["returns_10"] = close.pct_change(10)
        df["returns_20"] = close.pct_change(20)

        # Log returns — guard against zero/negative prices
        close_safe = close.clip(lower=1e-10)
        df["log_returns_1"] = close_safe.div(close_safe.shift()).map(np.log).fillna(0.0)
        df["log_returns_5"] = close_safe.div(close_safe.shift(5)).map(np.log).fillna(0.0)

        # Rolling statistics
        for period in [10, 20]:
            df[f"mean_{period}"] = close.rolling(window=period, min_periods=1).mean()
            df[f"std_{period}"] = close.rolling(window=period, min_periods=2).std().fillna(0.0)
            df[f"skew_{period}"] = close.rolling(window=period).skew()
            df[f"kurt_{period}"] = close.rolling(window=period).kurt()

        # Z-score
        for period in [20, 50]:
            mean = close.rolling(window=period).mean()
            std = close.rolling(window=period).std()
            df[f"zscore_{period}"] = np.where(
                std == 0,
                0.0,
                (close - mean) / std.replace(0, np.nan),
            )

        # Percentile rank
        for period in [20, 50]:
            df[f"percentile_{period}"] = close.rolling(window=period).apply(
                lambda x: pd.Series(x).rank(pct=True).iloc[-1],
            )

        return df

    def create_labels(
        self,
        df: pd.DataFrame,
        method: str = "forward_return",
        **kwargs,
    ) -> pd.Series:
        """
        Create labels for supervised learning.

        Args:
            df: DataFrame with price data
            method: Labeling method ('forward_return', 'trend', 'breakout')
            **kwargs: Method-specific parameters

        Returns:
            Series of labels
        """
        close = df["close"]

        if method == "forward_return":
            # Label based on forward return
            periods = kwargs.get("periods", 5)
            threshold = kwargs.get("threshold", 0.01)  # 1%

            forward_return = (
                close.shift(-periods) / close - 1
            )  # intentional lookahead — label creation only, never used as a feature

            labels = pd.Series(1, index=df.index)  # HOLD
            labels[forward_return > threshold] = 2  # BUY
            labels[forward_return < -threshold] = 0  # SELL

        elif method == "trend":
            # Label based on trend direction
            periods = kwargs.get("periods", 10)

            future_ma = (
                close.shift(-periods).rolling(window=periods, min_periods=1).mean().fillna(close)
            )  # intentional lookahead — label creation only
            current_price = close

            labels = pd.Series(1, index=df.index)  # HOLD
            labels[future_ma > current_price] = 2  # BUY
            labels[future_ma < current_price] = 0  # SELL

        elif method == "breakout":
            # Label based on breakout from range
            lookback = kwargs.get("lookback", 20)
            threshold = kwargs.get("threshold", 0.02)  # 2%

            high_max = df["high"].rolling(window=lookback).max()
            low_min = df["low"].rolling(window=lookback).min()

            future_high = df["high"].shift(-1)  # lookahead-ok — label creation only, never an input feature
            future_low = df["low"].shift(-1)  # lookahead-ok — label creation only, never an input feature

            labels = pd.Series(1, index=df.index)  # HOLD
            labels[future_high > high_max * (1 + threshold)] = 2  # BUY (breakout up)
            labels[future_low < low_min * (1 - threshold)] = 0  # SELL (breakout down)

        else:
            raise ValueError(f"Unknown labeling method: {method}")

        return labels

    def get_feature_groups(self) -> dict[str, list[str]]:
        """
        Get features grouped by type.

        Returns:
            Dict mapping group names to feature lists
        """
        groups = {
            "trend": [f for f in self.feature_names if any(x in f for x in ["sma", "ema", "macd"])],
            "momentum": [
                f for f in self.feature_names if any(x in f for x in ["rsi", "stoch", "roc", "momentum", "williams"])
            ],
            "volatility": [f for f in self.feature_names if any(x in f for x in ["bb", "atr", "volatility"])],
            "volume": [f for f in self.feature_names if any(x in f for x in ["volume", "obv", "vpt", "mfi"])],
            "pattern": [
                f
                for f in self.feature_names
                if any(
                    x in f
                    for x in [
                        "body",
                        "shadow",
                        "bullish",
                        "bearish",
                        "doji",
                        "gap",
                        "higher",
                        "lower",
                    ]
                )
            ],
            "statistical": [
                f
                for f in self.feature_names
                if any(
                    x in f
                    for x in [
                        "returns",
                        "mean",
                        "std",
                        "skew",
                        "kurt",
                        "zscore",
                        "percentile",
                    ]
                )
            ],
        }
        return groups
