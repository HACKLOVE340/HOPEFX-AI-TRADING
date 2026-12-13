# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Unit Tests for Backtesting Engine
"""

import unittest

import numpy as np
import pandas as pd

from backtesting.backtest_engine import BacktestEngine


class TestBacktestEngine(unittest.TestCase):
    """Test cases for backtest engine"""

    def setUp(self):
        """Set up test fixtures"""
        self.engine = BacktestEngine(initial_balance=10000)

        # Create sample data
        dates = pd.date_range("2023-01-01", periods=252)
        rng = np.random.default_rng(42)
        self.data = pd.DataFrame(
            {
                "open": 100 + rng.standard_normal(252).cumsum(),
                "high": 102 + rng.standard_normal(252).cumsum(),
                "low": 98 + rng.standard_normal(252).cumsum(),
                "close": 100 + rng.standard_normal(252).cumsum(),
                "volume": rng.integers(1000000, 5000000, 252),
            },
            index=dates,
        )

        # Create deterministic simple signals
        self.signals = pd.Series(rng.choice([-1, 0, 1], 252), index=dates)

    def test_initialization(self):
        """Test engine initialization"""
        self.assertEqual(self.engine.initial_balance, 10000)
        self.assertEqual(self.engine.balance, 10000)
        self.assertEqual(len(self.engine.trades), 0)

    def test_backtest_execution(self):
        """Test backtest execution"""
        results = self.engine.run_backtest(self.data, self.signals)

        assert results is not None
        assert len(self.engine.equity_curve) >= 252

    def test_return_calculation(self):
        """Test return calculation"""
        results = self.engine.run_backtest(self.data, self.signals)

        # Return should be between -1 and 10 (reasonable range)
        assert -1 < results.total_return < 10

    def test_sharpe_ratio(self):
        """Test Sharpe ratio calculation"""
        results = self.engine.run_backtest(self.data, self.signals)

        # Sharpe ratio should be finite
        assert np.isfinite(results.sharpe_ratio)

    def test_max_drawdown(self):
        """Test maximum drawdown calculation"""
        results = self.engine.run_backtest(self.data, self.signals)

        # Max drawdown should be between 0 and -1
        assert -1 <= results.max_drawdown <= 0

    def test_win_rate(self):
        """Test win rate calculation"""
        results = self.engine.run_backtest(self.data, self.signals)

        if results.total_trades > 0:
            # Win rate should be between 0 and 1
            assert 0 <= results.win_rate <= 1
        else:
            assert results.win_rate == 0

    def test_monte_carlo_analysis(self):
        """Test Monte Carlo analysis"""
        self.engine.run_backtest(self.data, self.signals)
        mc_results = self.engine.monte_carlo_analysis()

        assert self.engine.trades
        assert {"mean_return", "std_return", "percentile_5", "percentile_95"} <= mc_results.keys()


class TestTradeExecution(unittest.TestCase):
    """Test trade execution"""

    def setUp(self):
        self.engine = BacktestEngine(initial_balance=10000)

    def test_position_opening(self):
        """A long signal opens a positive position at the next bar's close."""
        dates = pd.date_range("2024-01-01", periods=3, freq="D")
        data = pd.DataFrame(
            {
                "open": [100.0, 101.0, 102.0],
                "high": [100.0, 101.0, 102.0],
                "low": [100.0, 101.0, 102.0],
                "close": [100.0, 101.0, 102.0],
                "volume": [1000, 1000, 1000],
            },
            index=dates,
        )
        signals = pd.Series([1, 0, 0], index=dates)

        result = self.engine.run_backtest(data, signals)

        assert result.total_trades == 1
        assert result.trades[0]["size"] > 0.0
        assert result.trades[0]["entry_price"] == 101.0

    def test_position_closing(self):
        """A flat signal closes an open long at that bar's close."""
        dates = pd.date_range("2024-01-01", periods=3, freq="D")
        data = pd.DataFrame(
            {
                "open": [100.0, 101.0, 102.0],
                "high": [100.0, 101.0, 102.0],
                "low": [100.0, 101.0, 102.0],
                "close": [100.0, 101.0, 102.0],
                "volume": [1000, 1000, 1000],
            },
            index=dates,
        )
        signals = pd.Series([1, 0, 0], index=dates)

        result = self.engine.run_backtest(data, signals)

        self.assertEqual(result.total_trades, 1)
        self.assertEqual(result.trades[0]["entry_price"], 101.0)
        self.assertEqual(result.trades[0]["exit_price"], 102.0)
        self.assertGreater(result.trades[0]["pnl"], 0.0)


if __name__ == "__main__":
    unittest.main()
