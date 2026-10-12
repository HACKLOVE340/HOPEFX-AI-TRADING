from __future__ import annotations

import importlib.util
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "deployment_evidence.py"
spec = importlib.util.spec_from_file_location("deployment_evidence", SCRIPT)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

COMMIT = "a" * 40
DIGEST = "sha256:" + "b" * 64


def make_artifact(root: Path, **changes: object) -> Path:
    metadata = {
        "buildx.build.provenance": {"mode": "max"},
        "buildx.build.sbom": {"generator": "BuildKit"},
    }
    (root / "build-metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    archive = root / "deployment-image.tar"
    archive.write_bytes(b"immutable image archive")
    evidence = {
        "schema_version": 2,
        "evidence_type": "ci-deployment",
        "commit": {"sha": COMMIT, "ref": "refs/heads/main"},
        "image": {
            "name": "hopefx/ai-trading",
            "digest": DIGEST,
            "digest_kind": "oci-image-config",
            "archive": archive.name,
            "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        },
        "attestations": {
            "provenance": {
                "reference": "build-metadata.json#buildx.build.provenance",
                "builder": "Docker BuildKit",
            },
            "sbom": {
                "reference": "build-metadata.json#buildx.build.sbom",
                "format": "BuildKit SBOM attestation",
            },
        },
        "tests": {"conclusion": "success", "conclusions": {"unit": "success", "security": "success"}},
    }
    for dotted_key, value in changes.items():
        target = evidence
        parts = dotted_key.split(".")
        for part in parts[:-1]:
            target = target[part]  # type: ignore[assignment]
        target[parts[-1]] = value  # type: ignore[index]
    path = root / "deployment-evidence.json"
    path.write_text(json.dumps(evidence), encoding="utf-8")
    return path


class DeploymentEvidenceTests(unittest.TestCase):
    def test_valid_evidence_returns_bound_digest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            evidence = make_artifact(root)
            self.assertEqual(module.validate_evidence(evidence, COMMIT, artifact_root=root), DIGEST)

    def test_wrong_commit_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            evidence = make_artifact(root)
            with self.assertRaises(module.EvidenceError):
                module.validate_evidence(evidence, "c" * 40, artifact_root=root)

    def test_wrong_digest_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            evidence = make_artifact(root)
            with self.assertRaises(module.EvidenceError):
                module.validate_evidence(
                    evidence, COMMIT, artifact_root=root, expected_digest="sha256:" + "c" * 64
                )

    def test_failed_test_conclusion_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            evidence = make_artifact(root, **{"tests.conclusions.unit": "failure"})
            with self.assertRaises(module.EvidenceError):
                module.validate_evidence(evidence, COMMIT, artifact_root=root)

    def test_missing_provenance_metadata_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            evidence = make_artifact(root)
            (root / "build-metadata.json").write_text(json.dumps({}), encoding="utf-8")
            with self.assertRaises(module.EvidenceError):
                module.validate_evidence(evidence, COMMIT, artifact_root=root)

    def test_reference_cannot_escape_artifact_root(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            evidence = make_artifact(
                root, **{"attestations.provenance.reference": "../outside.json"}
            )
            with self.assertRaises(module.EvidenceError):
                module.validate_evidence(evidence, COMMIT, artifact_root=root)

    def test_missing_image_archive_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            evidence = make_artifact(root)
            (root / "deployment-image.tar").unlink()
            with self.assertRaises(module.EvidenceError):
                module.validate_evidence(evidence, COMMIT, artifact_root=root)

    def test_tampered_image_archive_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            evidence = make_artifact(root)
            (root / "deployment-image.tar").write_bytes(b"tampered image archive")
            with self.assertRaises(module.EvidenceError):
                module.validate_evidence(evidence, COMMIT, artifact_root=root)

    def test_rebuild_style_digest_kind_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            evidence = make_artifact(root, **{"image.digest_kind": "rebuild-image-id"})
            with self.assertRaises(module.EvidenceError):
                module.validate_evidence(evidence, COMMIT, artifact_root=root)


if __name__ == "__main__":
    unittest.main()
