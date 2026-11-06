"""Shadow loading and emergency restore retain the registered artifact identity."""

import hashlib
import importlib

import pytest

joblib = importlib.import_module("joblib")

from ml.model_registry import ModelRegistry

pytestmark = pytest.mark.unit


def registered(tmp_path):
    artifact = tmp_path / "candidate.pkl"
    joblib.dump({"model": "verified"}, artifact)
    registry = ModelRegistry(tmp_path / "registry.json")
    registry.register("candidate", artifact)
    return registry, artifact


def previously_promoted(registry, *, state="retired"):
    manifest = registry._load()
    manifest["versions"]["candidate"]["state"] = state
    manifest["versions"]["candidate"]["promoted_at"] = "2026-10-01T00:00:00+00:00"
    registry._save(manifest)


def test_loader_deserializes_the_exact_verified_bytes(tmp_path, monkeypatch):
    registry, artifact = registered(tmp_path)
    original_load = joblib.load

    def replace_at_deserialization(source, *args, **kwargs):
        joblib.dump({"model": "unverified replacement"}, artifact)
        return original_load(source, *args, **kwargs)

    monkeypatch.setattr(joblib, "load", replace_at_deserialization)
    assert registry.load_model("candidate") == {"model": "verified"}


def test_loader_uses_one_manifest_snapshot(tmp_path, monkeypatch):
    registry, artifact = registered(tmp_path)
    original_load = registry._load
    observed = 0
    joblib.dump({"model": "unregistered replacement"}, artifact)

    def second_read_changes_manifest():
        nonlocal observed
        observed += 1
        manifest = original_load()
        if observed > 1:
            manifest["versions"]["candidate"]["sha256"] = hashlib.sha256(artifact.read_bytes()).hexdigest()
        return manifest

    monkeypatch.setattr(registry, "_load", second_read_changes_manifest)
    with pytest.raises(RuntimeError, match="SHA-256 MISMATCH"):
        registry.load_model("candidate")


@pytest.mark.parametrize("promoted_before", [False, True])
def test_rollback_never_activates_staging(tmp_path, promoted_before):
    registry, _artifact = registered(tmp_path)
    if promoted_before:
        previously_promoted(registry, state="staging")
    before = registry._path.read_bytes()
    with pytest.raises(RuntimeError, match="previously promoted"):
        registry.rollback("candidate")
    assert registry._path.read_bytes() == before
    assert not (tmp_path / "current.pkl").exists()


def test_rollback_refuses_changed_previously_promoted_artifact(tmp_path):
    registry, artifact = registered(tmp_path)
    previously_promoted(registry)
    before = registry._path.read_bytes()
    joblib.dump({"model": "unqualified replacement"}, artifact)
    with pytest.raises(RuntimeError, match="checksum"):
        registry.rollback("candidate")
    assert registry._path.read_bytes() == before
    assert not (tmp_path / "current.pkl").exists()


def test_rollback_restores_unchanged_previously_promoted_artifact(tmp_path):
    registry, artifact = registered(tmp_path)
    previously_promoted(registry)
    entry = registry.rollback("candidate")
    assert entry["state"] == "active"
    assert registry.verify_active()[0]
    assert (tmp_path / "current.pkl").resolve() == artifact.resolve()
