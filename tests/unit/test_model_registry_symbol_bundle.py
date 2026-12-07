from __future__ import annotations

import json
import hashlib
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from ml.model_registry import ModelRegistry
from ml.model_eligibility import active_model_eligibility

_BEATS_BASE_RATE = {
    "oos_majority_baseline_accuracy": 0.55,
    "oos_auc_ci_low": 0.56,
}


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

    def test_symlink_creation_failure_is_reported_as_refusal(self) -> None:
        artifact = self.directory / "candidate.pkl"
        artifact.write_bytes(b"candidate")

        with patch("pathlib.Path.symlink_to", side_effect=OSError("symlinks unavailable")):
            with self.assertRaisesRegex(RuntimeError, "serving symlink update failed"):
                self.registry._update_symlink(artifact)

    def test_legacy_manifest_exposes_only_its_declared_symbol(self) -> None:
        manifest = self.registry._load()
        manifest.pop("active_models")
        manifest["active_version"] = "eur_candidate"
        self.registry._save(manifest)

        self.assertEqual(self.registry.active_version_for_symbol("EURUSD")["name"], "eur_candidate")
        self.assertIsNone(self.registry.active_version_for_symbol("XAUUSD"))

    def _register_candidate(self, name: str, symbol: str) -> Path:
        candidate_directory = self.directory / name
        candidate_directory.mkdir()
        artifact = candidate_directory / "model.pkl"
        artifact.write_bytes(f"artifact:{name}".encode())
        evidence = candidate_directory / "trade_evidence.json"
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        evidence.write_text(
            json.dumps(
                {
                    "model_sha256": digest,
                    "evidence_kind": "realized_trades",
                    # F268 (8df9957b1): a realised ledger must also say whose fills
                    # these were; `paper_broker` is the honest plane for a fixture.
                    "evidence_plane": "paper_broker",
                    "annualization_factor": 10,
                    "symbols": [
                        {
                            "symbol": symbol,
                            "trades": [
                                {
                                    "id": str(index),
                                    "raw_return": 0.00125 if index % 2 else -0.00075,
                                    "cost_return": 0.0001,
                                    "net_return": 0.00115 if index % 2 else -0.00085,
                                }
                                for index in range(700)
                            ],
                        }
                    ],
                }
            )
        )

        self.registry.register(
            name,
            artifact,
            oos_accuracy=0.70,
            oos_auc=0.70,
            oos_p_value=0.001,
            sharpe_gate_passed=True,
            n_trades=700,
            sharpe=1.5,
            data_end=dt.date.today().isoformat(),
            symbol=symbol,
            timeframe_s=86400,
            target_horizon_bars=5,
            trade_evidence_path=evidence,
            **_BEATS_BASE_RATE,
        )
        return artifact

    def _register_incumbent(self) -> Path:
        incumbent = self.directory / "incumbent.pkl"
        incumbent.write_bytes(b"incumbent")
        manifest = self.registry._load()
        manifest["versions"] = {}
        digest = hashlib.sha256(incumbent.read_bytes()).hexdigest()
        manifest["versions"]["incumbent"] = {
            "name": "incumbent",
            "file": str(incumbent),
            "sha256": digest,
            "symbol": "XAU_USD",
            "state": "active",
        }
        manifest["active_version"] = "incumbent"
        manifest["active_models"] = {"XAUUSD": "incumbent"}
        self.registry._save(manifest)
        self.registry._update_symlink(incumbent)
        return incumbent

    def test_incomplete_bundle_refuses_without_changing_active_registry(self) -> None:
        self._register_incumbent()
        self._register_candidate("eur_candidate", "EUR_USD")
        before = self.registry._load()

        with self.assertRaisesRegex(RuntimeError, "symbol set"):
            self.registry.promote_bundle(
                ["eur_candidate"],
                expected_symbols=["XAUUSD", "EURUSD"],
            )

        self.assertEqual(self.registry._load(), before)
        self.assertEqual((self.directory / "current.pkl").resolve(), (self.directory / "incumbent.pkl"))

    def test_candidate_evidence_refusal_leaves_active_bundle_unchanged(self) -> None:
        self._register_incumbent()
        self._register_candidate("xau_candidate", "XAU_USD")
        self._register_candidate("eur_candidate", "EUR_USD")
        evidence = self.directory / "eur_candidate" / "trade_evidence.json"
        evidence.write_text(evidence.read_text().replace('"symbol": "EUR_USD"', '"symbol": "GBPUSD"'))
        before = self.registry._load()

        with patch.object(self.registry, "_pnl_reconciliation_check", return_value=(True, "fresh")):
            with self.assertRaisesRegex(RuntimeError, "trade evidence"):
                self.registry.promote_bundle(
                    ["xau_candidate", "eur_candidate"],
                    expected_symbols=["XAUUSD", "EURUSD"],
                )

        self.assertEqual(self.registry._load(), before)
        self.assertEqual((self.directory / "current.pkl").resolve(), (self.directory / "incumbent.pkl"))

    def test_bundle_activation_failure_restores_manifest_and_pointer(self) -> None:
        self._register_incumbent()
        self._register_candidate("xau_candidate", "XAU_USD")
        self._register_candidate("eur_candidate", "EUR_USD")
        before = self.registry._load()
        real_update = self.registry._update_symlink

        def update_then_fail(artifact: Path) -> None:
            real_update(artifact)
            raise OSError("simulated failure after pointer replacement")

        with patch.object(self.registry, "_pnl_reconciliation_check", return_value=(True, "fresh")):
            with patch.object(self.registry, "_update_symlink", side_effect=update_then_fail):
                with self.assertRaisesRegex(RuntimeError, "pointer"):
                    self.registry.promote_bundle(
                        ["xau_candidate", "eur_candidate"],
                        expected_symbols=["XAUUSD", "EURUSD"],
                    )

        self.assertEqual(self.registry._load(), before)
        self.assertEqual((self.directory / "current.pkl").resolve(), (self.directory / "incumbent.pkl"))

    def test_complete_bundle_promotes_all_entries_and_xau_compatibility_pointer(self) -> None:
        self._register_incumbent()
        xau_artifact = self._register_candidate("xau_candidate", "XAU_USD")
        self._register_candidate("eur_candidate", "EUR_USD")

        with patch.object(self.registry, "_pnl_reconciliation_check", return_value=(True, "fresh")):
            promoted = self.registry.promote_bundle(
                ["xau_candidate", "eur_candidate"],
                expected_symbols=["XAUUSD", "EURUSD"],
            )

        manifest = self.registry._load()
        self.assertEqual(set(promoted), {"xau_candidate", "eur_candidate"})
        self.assertEqual(manifest["active_models"], {"XAUUSD": "xau_candidate", "EURUSD": "eur_candidate"})
        self.assertEqual(manifest["active_version"], "xau_candidate")
        self.assertEqual(manifest["authoritative_version"], "xau_candidate")
        self.assertEqual(manifest["versions"]["incumbent"]["state"], "retired")
        self.assertTrue(all(entry["state"] == "active" for entry in promoted.values()))
        self.assertEqual((self.directory / "current.pkl").resolve(), xau_artifact.resolve())

    def test_pnl_reconciliation_refusal_keeps_active_bundle_unchanged(self) -> None:
        self._register_incumbent()
        self._register_candidate("xau_candidate", "XAU_USD")
        self._register_candidate("eur_candidate", "EUR_USD")
        before = self.registry._load()

        with patch.object(self.registry, "_pnl_reconciliation_check", return_value=(False, "snapshot stale")):
            with self.assertRaisesRegex(RuntimeError, "snapshot stale"):
                self.registry.promote_bundle(
                    ["xau_candidate", "eur_candidate"],
                    expected_symbols=["XAUUSD", "EURUSD"],
                )

        self.assertEqual(self.registry._load(), before)
        self.assertEqual((self.directory / "current.pkl").resolve(), (self.directory / "incumbent.pkl"))

    def test_single_model_rollback_refuses_to_partially_change_bundle(self) -> None:
        self._register_incumbent()
        self._register_candidate("xau_candidate", "XAU_USD")
        before = self.registry._load()

        with self.assertRaisesRegex(RuntimeError, "complete validated bundle rollback"):
            self.registry.rollback("incumbent")

        self.assertEqual(self.registry._load(), before)

    def test_single_candidate_pointer_failure_restores_legacy_registry(self) -> None:
        incumbent = self._register_incumbent()
        candidate = self._register_candidate("xau_candidate", "XAU_USD")
        manifest = self.registry._load()
        manifest.pop("active_models")
        self.registry._save(manifest)
        before = self.registry._load()
        real_update = self.registry._update_symlink

        def update_then_fail(artifact: Path) -> None:
            real_update(artifact)
            raise OSError("simulated failure after pointer replacement")

        with patch.object(self.registry, "_pnl_reconciliation_check", return_value=(True, "fresh")):
            with patch.object(self.registry, "_update_symlink", side_effect=update_then_fail):
                with self.assertRaisesRegex(RuntimeError, "prior registry and pointer restored"):
                    self.registry.promote("xau_candidate")

        self.assertEqual(self.registry._load(), before)
        self.assertEqual((self.directory / "current.pkl").resolve(), incumbent.resolve())
        self.assertNotEqual((self.directory / "current.pkl").resolve(), candidate.resolve())

    def test_eligibility_uses_the_requested_symbols_active_model(self) -> None:
        entry = {
            "name": "eur_candidate",
            "state": "active",
            "symbol": "EUR_USD",
            "timeframe_s": 86400,
            "target_horizon_bars": 5,
            "sha256": "a" * 64,
        }
        registry = MagicMock()
        registry.active_version_for_symbol.return_value = entry
        registry.verify.return_value = (True, "integrity ok")
        registry._data_recency_check.return_value = (True, "fresh")
        skill = SimpleNamespace(passed=True, weight=0.1, reason="skill proven")

        with patch("ml.model_registry.get_registry", return_value=registry):
            with patch("ml.component_skill.registry_model_weight", return_value=skill):
                result = active_model_eligibility("EUR/USD")

        self.assertTrue(result.allowed)
        self.assertEqual(result.model, "eur_candidate")
        registry.active_version_for_symbol.assert_called_once_with("EUR/USD")
        registry.verify.assert_called_once_with("eur_candidate")

    def test_eligibility_refuses_when_no_model_is_mapped_to_requested_symbol(self) -> None:
        registry = MagicMock()
        registry.active_version_for_symbol.return_value = None

        with patch("ml.model_registry.get_registry", return_value=registry):
            result = active_model_eligibility("GBP/USD")

        self.assertFalse(result.allowed)
        self.assertEqual(result.code, "NO_ACTIVE_MODEL")
        registry.active_version.assert_not_called()


if __name__ == "__main__":
    unittest.main()
