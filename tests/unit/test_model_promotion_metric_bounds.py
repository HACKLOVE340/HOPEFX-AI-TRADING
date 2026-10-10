"""Statistical promotion gate refuses malformed or impossible metrics."""

from __future__ import annotations

import math
import json
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import ml.model_registry as registry_module
from ml.model_registry import ModelRegistry, StaleTrainingDataError


class PromotionMetricBoundsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.registry = ModelRegistry(Path(self.directory.name) / "registry.json")
        self.good = {"oos_accuracy": 0.7, "oos_p_value": 0.001, "sharpe_gate_passed": True}

    def test_invalid_p_values_are_refused(self) -> None:
        for value in (math.nan, -0.01, True, "0.001"):
            with self.subTest(value=value):
                passed, reason = self.registry._gate_check({**self.good, "oos_p_value": value})
                self.assertFalse(passed, reason)
                self.assertIn("p-value", reason)

    def test_non_boolean_sharpe_verdict_is_refused(self) -> None:
        with patch.object(registry_module, "_REQUIRE_SHARPE_GATE", True):
            for value in ("false", 1, None):
                with self.subTest(value=value):
                    passed, reason = self.registry._gate_check({**self.good, "sharpe_gate_passed": value})
                    self.assertFalse(passed, reason)
                    self.assertIn("Sharpe", reason)

    def test_registration_does_not_turn_false_text_into_true(self) -> None:
        artifact = Path(self.directory.name) / "candidate.pkl"
        artifact.write_bytes(b"candidate")
        with self.assertRaisesRegex(ValueError, "sharpe_gate_passed"):
            self.registry.register("candidate", artifact, sharpe_gate_passed="false")  # type: ignore[arg-type]
        self.assertFalse(self.registry._path.exists())

    def test_bootstrap_does_not_turn_false_text_into_true(self) -> None:
        artifact = Path(self.directory.name) / "candidate.pkl"
        artifact.write_bytes(b"candidate")
        meta = Path(self.directory.name) / "meta.json"
        meta.write_text(json.dumps({"sharpe_gate": {"gate_passed": "false"}}))
        with self.assertRaisesRegex(ValueError, "sharpe_gate_passed"):
            self.registry.bootstrap_from_meta(meta_path=meta, model_path=artifact, name="candidate")
        self.assertFalse(self.registry._path.exists())

    def test_non_finite_accuracy_is_refused(self) -> None:
        passed, reason = self.registry._gate_check({**self.good, "oos_accuracy": math.nan})
        self.assertFalse(passed, reason)
        self.assertIn("accuracy", reason)

    def test_promotion_refuses_nan_p_value_before_activation(self) -> None:
        artifact = Path(self.directory.name) / "candidate.pkl"
        artifact.write_bytes(b"candidate")
        self.registry.register(
            "candidate",
            artifact,
            oos_accuracy=0.7,
            oos_p_value=math.nan,
            sharpe_gate_passed=True,
            data_end=date.today().isoformat(),
            symbol="XAU_USD",
            timeframe_s=86400,
            target_horizon_bars=5,
        )
        with self.assertRaisesRegex(RuntimeError, "p-value"):
            self.registry.promote("candidate")
        self.assertIsNone(self.registry.active_version())

    def test_valid_candidate_still_passes(self) -> None:
        with patch.object(registry_module, "_REQUIRE_SHARPE_GATE", True):
            passed, reason = self.registry._gate_check(self.good)
        self.assertTrue(passed, reason)

    def test_invalid_configured_thresholds_fail_closed(self) -> None:
        for key, value in (
            ("_MIN_OOS_ACC", math.nan),
            ("_MIN_OOS_ACC", -0.1),
            ("_MAX_OOS_PVAL", math.nan),
            ("_MAX_OOS_PVAL", 1.1),
        ):
            with self.subTest(key=key, value=value), patch.object(registry_module, key, value):
                passed, reason = self.registry._gate_check(self.good)
                self.assertFalse(passed, reason)
                self.assertIn("threshold", reason)

    def test_future_training_data_is_not_fresh(self) -> None:
        tomorrow = (datetime.now(UTC).date() + timedelta(days=1)).isoformat()
        passed, reason = self.registry._data_recency_check({"data_end": tomorrow})
        self.assertFalse(passed, reason)
        self.assertIn("future", reason)

        artifact = Path(self.directory.name) / "future.pkl"
        artifact.write_bytes(b"candidate")
        self.registry.register("future", artifact, data_end=tomorrow)
        with self.assertRaisesRegex(StaleTrainingDataError, "future"):
            self.registry.promote("future")
        self.assertIsNone(self.registry.active_version())


if __name__ == "__main__":
    unittest.main()
