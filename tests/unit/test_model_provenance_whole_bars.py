"""Serving provenance must preserve exact whole bar durations and horizons."""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

from ml.model_registry import ModelRegistry


class ServingProvenanceWholeNumbersTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.registry = ModelRegistry(Path(self.directory.name) / "registry.json")
        self.artifact = Path(self.directory.name) / "candidate.pkl"
        self.artifact.write_bytes(b"candidate")

    def test_registration_refuses_fractional_or_boolean_provenance(self) -> None:
        for index, (key, value) in enumerate(
            (
                ("timeframe_s", 1.5),
                ("target_horizon_bars", 5.5),
                ("timeframe_s", True),
                ("target_horizon_bars", True),
            )
        ):
            with self.subTest(key=key, value=value):
                name = f"candidate_{index}"
                with self.assertRaisesRegex(ValueError, key):
                    self.registry.register(name, self.artifact, **{key: value})
                self.assertNotIn(name, self.registry.list_versions())

    def test_manifest_check_refuses_fractional_or_nonfinite_timeframe(self) -> None:
        for value in (1.5, math.nan, math.inf):
            with self.subTest(value=value):
                ok, reason = self.registry._serving_provenance_check(
                    {"symbol": "XAU_USD", "timeframe_s": value, "target_horizon_bars": 5}
                )
                self.assertFalse(ok, reason)
                self.assertIn("timeframe", reason)

    def test_whole_provenance_still_registers_and_passes(self) -> None:
        entry = self.registry.register(
            "candidate", self.artifact, symbol="XAU_USD", timeframe_s=86400, target_horizon_bars=5
        )
        self.assertEqual(entry["timeframe_s"], 86400)
        self.assertEqual(entry["target_horizon_bars"], 5)
        ok, reason = self.registry._serving_provenance_check(entry)
        self.assertTrue(ok, reason)


if __name__ == "__main__":
    unittest.main()
