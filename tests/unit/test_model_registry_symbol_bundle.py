from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ml.model_registry import ModelRegistry


class TestSymbolBundleLookup(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory()
        self.directory = Path(self._temporary_directory.name)
        self.registry_path = self.directory / "registry.json"
        self.registry = ModelRegistry(registry_path=self.registry_path)
        self.registry_path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "active_version": "xau_candidate",
                    "active_models": {
                        "XAUUSD": "xau_candidate",
                        "EURUSD": "eur_candidate",
                    },
                    "versions": {
                        "xau_candidate": {
                            "name": "xau_candidate",
                            "state": "active",
                            "symbol": "XAU_USD",
                        },
                        "eur_candidate": {
                            "name": "eur_candidate",
                            "state": "active",
                            "symbol": "EUR_USD",
                        },
                        "gbp_candidate": {
                            "name": "gbp_candidate",
                            "state": "active",
                            "symbol": "GBP_USD",
                        },
                    },
                }
            )
        )

    def tearDown(self) -> None:
        self._temporary_directory.cleanup()

    def test_lookup_returns_only_the_candidate_mapped_to_requested_symbol(self) -> None:
        self.assertEqual(self.registry.active_version_for_symbol("EUR/USD")["name"], "eur_candidate")
        self.assertEqual(self.registry.active_version_for_symbol("XAUUSD")["name"], "xau_candidate")
        self.assertIsNone(self.registry.active_version_for_symbol("GBPUSD"))

    def test_lookup_refuses_a_mapping_whose_entry_does_not_claim_symbol(self) -> None:
        manifest = self.registry._load()
        manifest["active_models"]["EURUSD"] = "gbp_candidate"
        self.registry._save(manifest)

        self.assertIsNone(self.registry.active_version_for_symbol("EURUSD"))

    def test_legacy_manifest_exposes_only_its_declared_symbol(self) -> None:
        manifest = self.registry._load()
        manifest.pop("active_models")
        manifest["active_version"] = "eur_candidate"
        self.registry._save(manifest)

        self.assertEqual(self.registry.active_version_for_symbol("EURUSD")["name"], "eur_candidate")
        self.assertIsNone(self.registry.active_version_for_symbol("XAUUSD"))


if __name__ == "__main__":
    unittest.main()
