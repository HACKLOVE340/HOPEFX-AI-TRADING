#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
import zipfile
from datetime import date, timedelta
from pathlib import Path

from scripts.ci.model_bundle import INITIAL_SYMBOLS
from scripts.ci.package_model_bundle import build_bundle_archive


class TestPackageModelBundle(unittest.TestCase):
    def _create_candidate(self, bundle_dir: Path, symbol: str, source_sha256: str) -> None:
        candidate_dir = bundle_dir / symbol.replace("/", "-")
        candidate_dir.mkdir(parents=True)
        artifact = candidate_dir / "advanced_oos.pkl"
        artifact.write_bytes(f"model:{symbol}".encode())
        metadata = {
            "symbol": symbol,
            "source_sha256": source_sha256,
            "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
        }
        (candidate_dir / "advanced_oos_meta.json").write_text(json.dumps(metadata))
        (candidate_dir / "horizon5_meta.json").write_text('{"horizon": 5}')
        (candidate_dir / "horizon5_training_report.json").write_text('{"horizon": 5}')

    def _create_bundle(self, root: Path) -> tuple[Path, Path]:
        bundle_dir = root / "candidates"
        bundle_dir.mkdir()
        approved_dir = root / "data" / "approved_sources"
        approved_dir.mkdir(parents=True)
        first = date.today() - timedelta(days=6 * 365)
        last = date.today()
        exports = []
        source_hashes = {}
        for symbol in INITIAL_SYMBOLS:
            source_file = approved_dir / f"{symbol.replace('/', '-')}.csv"
            source_file.write_text(
                "timestamp_utc,symbol,open,high,low,close,volume\n"
                f"{first.isoformat()}T00:00:00+00:00,{symbol},1,2,0.5,1.5,10\n"
                f"{last.isoformat()}T00:00:00+00:00,{symbol},1,2,0.5,1.5,10\n"
            )
            source_digest = hashlib.sha256(source_file.read_bytes()).hexdigest()
            source_hashes[symbol] = source_digest
            exports.append(
                {
                    "source_kind": "source",
                    "timeframe": "D1",
                    "canonical_symbol": symbol,
                    "source": "fixture-provider",
                    "source_symbol": symbol,
                    "path": str(source_file.relative_to(root)),
                    "sha256": source_digest,
                    "validation": {
                        "valid": True,
                        "rows": 2,
                        "first_timestamp_utc": f"{first.isoformat()}T00:00:00+00:00",
                        "last_timestamp_utc": f"{last.isoformat()}T00:00:00+00:00",
                    },
                }
            )
        source_manifest = approved_dir / "manifest.json"
        source_manifest.write_text(
            json.dumps(
                {
                    "approved_sources": {"fixture-provider": list(INITIAL_SYMBOLS)},
                    "exports": exports,
                }
            )
        )
        for symbol in INITIAL_SYMBOLS:
            self._create_candidate(bundle_dir, symbol, source_hashes[symbol])
        return bundle_dir, source_manifest

    def test_archive_is_deterministic_and_marks_bundle_candidate_only(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle_dir, source_manifest = self._create_bundle(root)
            first = root / "first.zip"
            second = root / "second.zip"

            first_manifest = build_bundle_archive(
                bundle_dir,
                first,
                run_id="123456789",
                source_commit="a" * 40,
                source_manifest=source_manifest,
            )
            build_bundle_archive(
                bundle_dir,
                second,
                run_id="123456789",
                source_commit="a" * 40,
                source_manifest=source_manifest,
            )

            self.assertEqual(first.read_bytes(), second.read_bytes())
            self.assertFalse(first_manifest["activation_eligible"])
            self.assertEqual(first_manifest["status"], "candidate_only")
            with zipfile.ZipFile(first) as archive:
                packaged = json.loads(archive.read("bundle-manifest.json"))
                self.assertEqual(tuple(packaged["symbols"]), INITIAL_SYMBOLS)
                self.assertIn("approved_sources/manifest.json", archive.namelist())
                self.assertTrue(any(name.endswith("/advanced_oos.pkl") for name in archive.namelist()))

    def test_archive_refuses_tampered_model_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle_dir, source_manifest = self._create_bundle(root)
            (bundle_dir / "XAUUSD" / "advanced_oos.pkl").write_bytes(b"tampered")

            with self.assertRaisesRegex(ValueError, "artifact SHA-256 mismatch"):
                build_bundle_archive(
                    bundle_dir,
                    root / "bundle.zip",
                    run_id="123456789",
                    source_commit="a" * 40,
                    source_manifest=source_manifest,
                )

    def test_archive_refuses_symlinked_candidate_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle_dir, source_manifest = self._create_bundle(root)
            artifact = bundle_dir / "XAUUSD" / "advanced_oos.pkl"
            original = artifact.read_bytes()
            artifact.unlink()
            target = root / "external-model.pkl"
            target.write_bytes(original)
            artifact.symlink_to(target)

            with self.assertRaisesRegex(ValueError, "symlink"):
                build_bundle_archive(
                    bundle_dir,
                    root / "bundle.zip",
                    run_id="123456789",
                    source_commit="a" * 40,
                    source_manifest=source_manifest,
                )

    def test_archive_refuses_noncanonical_run_and_commit_identity(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle_dir, source_manifest = self._create_bundle(root)

            with self.assertRaisesRegex(ValueError, "run ID"):
                build_bundle_archive(
                    bundle_dir,
                    root / "bundle.zip",
                    run_id="../123",
                    source_commit="a" * 40,
                    source_manifest=source_manifest,
                )
            with self.assertRaisesRegex(ValueError, "commit"):
                build_bundle_archive(
                    bundle_dir,
                    root / "bundle.zip",
                    run_id="123456789",
                    source_commit="not-a-commit",
                    source_manifest=source_manifest,
                )

    def test_archive_refuses_unexpected_candidate_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle_dir, source_manifest = self._create_bundle(root)
            (bundle_dir / "XAUUSD" / "credentials.json").write_text("{}")

            with self.assertRaisesRegex(ValueError, "unexpected files"):
                build_bundle_archive(
                    bundle_dir,
                    root / "bundle.zip",
                    run_id="123456789",
                    source_commit="a" * 40,
                    source_manifest=source_manifest,
                )


if __name__ == "__main__":
    unittest.main()
