from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from ml.model_registry import ModelRegistry

pytestmark = pytest.mark.unit


def _registry_with_relative_artifact(tmp_path: Path, monkeypatch):
    import ml.model_registry as mr

    repo_root = tmp_path / "repo"
    saved = repo_root / "ml" / "saved_models"
    saved.mkdir(parents=True)
    artifact = saved / "candidate.pkl"
    artifact.write_bytes(b"candidate-v1")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    registry_path = saved / "registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "active_version": "candidate_v1",
                "versions": {
                    "candidate_v1": {
                        "name": "candidate_v1",
                        "file": "ml/saved_models/candidate.pkl",
                        "sha256": digest,
                        "state": "active",
                        "oos_accuracy": 0.61,
                    }
                },
            }
        )
    )
    monkeypatch.setattr(mr, "_REPO_ROOT", repo_root)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    return ModelRegistry(registry_path=registry_path), artifact, digest


def test_active_path_resolves_repo_relative_entry_outside_repo_cwd(tmp_path, monkeypatch):
    registry, artifact, _ = _registry_with_relative_artifact(tmp_path, monkeypatch)

    assert registry.active_path() == artifact
    assert registry.verify_active()[0] is True


def test_manifest_audit_uses_same_artifact_resolver_outside_repo_cwd(tmp_path, monkeypatch):
    registry, _artifact, _ = _registry_with_relative_artifact(tmp_path, monkeypatch)

    report = registry.audit_manifest()

    assert report["missing_artifacts"] == []


def test_refresh_digest_accepts_unchanged_bytes_without_rewriting_manifest(tmp_path, monkeypatch):
    registry, _artifact, digest = _registry_with_relative_artifact(tmp_path, monkeypatch)
    before = registry._path.read_text()

    assert registry.refresh_digest("candidate_v1") == digest
    assert registry._path.read_text() == before


def test_refresh_digest_refuses_to_bless_changed_registered_bytes(tmp_path, monkeypatch):
    registry, artifact, registered_digest = _registry_with_relative_artifact(tmp_path, monkeypatch)
    artifact.write_bytes(b"retrained-but-not-promoted")

    with pytest.raises(RuntimeError, match="Register the retrained artifact as a new version"):
        registry.refresh_digest("candidate_v1")

    manifest = json.loads(registry._path.read_text())
    assert manifest["versions"]["candidate_v1"]["sha256"] == registered_digest
    ok, reason = registry.verify_active()
    assert ok is False
    assert "MISMATCH" in reason
