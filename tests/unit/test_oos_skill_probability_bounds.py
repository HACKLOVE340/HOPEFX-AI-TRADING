"""Promotion skill metrics must stay within probability bounds."""

from __future__ import annotations

import unittest

from ml.oos_skill import skill_over_base_rate_check


class PromotionProbabilityBoundsTest(unittest.TestCase):
    def test_rejects_accuracy_above_one(self) -> None:
        ok, reason = skill_over_base_rate_check(
            {"oos_accuracy": 1.01, "oos_majority_baseline_accuracy": 0.55, "oos_auc_ci_low": 0.6}
        )
        self.assertFalse(ok, reason)
        self.assertIn("oos_accuracy", reason)

    def test_rejects_auc_lower_bound_above_one(self) -> None:
        ok, reason = skill_over_base_rate_check(
            {"oos_accuracy": 0.7, "oos_majority_baseline_accuracy": 0.55, "oos_auc_ci_low": 1.01}
        )
        self.assertFalse(ok, reason)
        self.assertIn("oos_auc_ci_low", reason)

    def test_valid_skill_still_passes(self) -> None:
        ok, reason = skill_over_base_rate_check(
            {"oos_accuracy": 0.7, "oos_majority_baseline_accuracy": 0.55, "oos_auc_ci_low": 0.6}
        )
        self.assertTrue(ok, reason)


if __name__ == "__main__":
    unittest.main()
