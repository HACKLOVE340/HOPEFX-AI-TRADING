# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Profit factor has no finite value until a loss provides a denominator."""

from __future__ import annotations

import json
import unittest

from strategies.manager import TrendFollowingStrategy


class TestStrategyProfitFactor(unittest.TestCase):
    def test_no_trades_have_no_measured_ratio(self) -> None:
        strategy = TrendFollowingStrategy()
        self.assertIsNone(strategy.performance_metrics["profit_factor"])

    def test_no_losses_report_missing_ratio_and_strict_json(self) -> None:
        strategy = TrendFollowingStrategy()
        strategy.update_performance({"pnl": 5.0})
        strategy.update_performance({"pnl": 10.0})
        self.assertIsNone(strategy.performance_metrics["profit_factor"])
        encoded = json.dumps(strategy.performance_metrics, allow_nan=False)
        self.assertIn('"profit_factor": null', encoded)

    def test_first_loss_makes_ratio_measurable(self) -> None:
        strategy = TrendFollowingStrategy()
        strategy.update_performance({"pnl": 300.0})
        strategy.update_performance({"pnl": -100.0})
        self.assertEqual(strategy.performance_metrics["profit_factor"], 3.0)


if __name__ == "__main__":
    unittest.main()
