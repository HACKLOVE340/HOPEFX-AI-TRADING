from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from ml import inference_engine
from ml.model_registry import ModelRegistry

pytestmark = pytest.mark.unit


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _entry(artifact: Path, digest: str, *, accuracy: float, trained_at: str | None = None) -> dict:
    entry = {
        "name": "v1",
        "file": str(artifact),
        "sha256": digest,
        "oos_accuracy": accuracy,
    }
    if trained_at is not None:
        entry["trained_at"] = trained_at
    return entry


def test_freshness_refuses_conflicting_metrics_for_identical_bytes(tmp_path, monkeypatch):
    artifact = tmp_path / "advanced_oos.pkl"
    artifact.write_bytes(b"one immutable model")
    digest = _digest(artifact)
    (tmp_path / "registry.json").write_text(
        json.dumps(
            {
                "active_version": "v1",
                "versions": {
                    "v1": _entry(artifact, digest, accuracy=0.61, trained_at="2026-01-01T00:00:00Z"),
                    "v2": {
                        **_entry(artifact, digest, accuracy=0.72, trained_at="2026-01-02T00:00:00Z"),
                        "name": "v2",
                    },
                },
            }
        )
    )
    monkeypatch.setattr(inference_engine, "_SAVED", tmp_path)
    inference_engine._model_sha256.cache_clear()

    when, reason = inference_engine._model_training_time(artifact)

    assert when is None
    assert "contradictory oos_accuracy" in reason


def test_freshness_refuses_hash_mismatched_sidecar_metadata(tmp_path, monkeypatch):
    artifact = tmp_path / "advanced_oos.pkl"
    artifact.write_bytes(b"one immutable model")
    digest = _digest(artifact)
    (tmp_path / "registry.json").write_text(
        json.dumps(
            {
                "active_version": "v1",
                "versions": {"v1": _entry(artifact, digest, accuracy=0.61, trained_at="2026-01-01T00:00:00Z")},
            }
        )
    )
    (tmp_path / "advanced_oos_meta.json").write_text(
        json.dumps({"artifact_sha256": "0" * 64, "oos_accuracy": 0.61})
    )
    monkeypatch.setattr(inference_engine, "_SAVED", tmp_path)
    inference_engine._model_sha256.cache_clear()

    when, reason = inference_engine._model_training_time(artifact)

    assert when is None
    assert "metadata sha256" in reason


def test_authoritative_registry_refuses_contradictory_duplicate_provenance(tmp_path):
    artifact = tmp_path / "model.pkl"
    artifact.write_bytes(b"one immutable model")
    digest = _digest(artifact)
    manifest = {
        "authoritative_version": "v1",
        "active_version": "v1",
        "versions": {
            "v1": {**_entry(artifact, digest, accuracy=0.61), "authoritative": True},
            "v2": {**_entry(artifact, digest, accuracy=0.62), "name": "v2"},
        },
    }
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps(manifest))

    registry = ModelRegistry(registry_path)

    with pytest.raises(RuntimeError, match="contradicts"):
        registry.authoritative_entry()
    assert registry.verify_active()[0] is False


def test_unmeasured_authoritative_timestamp_is_not_fresh(tmp_path, monkeypatch):
    artifact = tmp_path / "advanced_oos.pkl"
    artifact.write_bytes(b"one immutable model")
    digest = _digest(artifact)
    (tmp_path / "registry.json").write_text(
        json.dumps({"active_version": "v1", "versions": {"v1": _entry(artifact, digest, accuracy=0.61)}})
    )
    monkeypatch.setattr(inference_engine, "_SAVED", tmp_path)
    inference_engine._model_sha256.cache_clear()

    when, reason = inference_engine._model_training_time(artifact)

    assert when is None
    assert "no usable trained_at/registered_at" in reason
