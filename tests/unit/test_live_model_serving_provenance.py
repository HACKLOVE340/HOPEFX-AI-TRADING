from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


class _FakeRegistry:
    def __init__(self, path: Path, name: str = "candidate_v7") -> None:
        self.path = path
        self.name = name
        self.verify_ok = True

    def active_version(self):
        return {"name": self.name, "file": str(self.path), "state": "active"}

    def active_path(self):
        return self.path

    def verify(self, name):
        if name != self.name:
            return False, "wrong version"
        return (self.verify_ok, "Integrity OK" if self.verify_ok else "checksum mismatch")


def test_default_predictor_uses_exact_registry_active_identity(tmp_path, monkeypatch):
    import ml.live_inference as li
    import ml.model_registry as mr

    artifact = tmp_path / "promoted.pkl"
    artifact.write_bytes(b"registered bytes")
    registry = _FakeRegistry(artifact, "xgb_candidate_v7")
    monkeypatch.setattr(mr, "get_registry", lambda: registry)
    monkeypatch.setattr(li, "_predictor", None)

    predictor = li.AdvancedModelPredictor()

    assert predictor.model_path == artifact
    assert predictor.version == "xgb_candidate_v7"


def test_predictor_integrity_binds_path_and_version_to_active_entry(tmp_path, monkeypatch):
    import ml.live_inference as li
    import ml.model_registry as mr

    artifact = tmp_path / "active.pkl"
    artifact.write_bytes(b"registered bytes")
    registry = _FakeRegistry(artifact, "active_v3")
    monkeypatch.setattr(mr, "get_registry", lambda: registry)

    predictor = li.AdvancedModelPredictor(model_path=artifact, model_version="active_v3")

    assert predictor._verify_model_integrity() is True
    assert predictor.version == "active_v3"


def test_production_refuses_explicit_path_that_is_not_registry_active(tmp_path, monkeypatch):
    import ml.live_inference as li
    import ml.model_registry as mr

    active = tmp_path / "active.pkl"
    other = tmp_path / "other.pkl"
    active.write_bytes(b"active")
    other.write_bytes(b"other")
    registry = _FakeRegistry(active, "active_v3")
    monkeypatch.setattr(mr, "get_registry", lambda: registry)
    monkeypatch.setenv("APP_ENV", "production")

    predictor = li.AdvancedModelPredictor(model_path=other)

    assert predictor._verify_model_integrity() is False
    assert predictor.version == "unregistered:other"


def test_module_singleton_rotates_when_registry_active_version_changes(tmp_path, monkeypatch):
    import ml.live_inference as li
    import ml.model_registry as mr

    first = tmp_path / "first.pkl"
    second = tmp_path / "second.pkl"
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    registry = _FakeRegistry(first, "v1")
    monkeypatch.setattr(mr, "get_registry", lambda: registry)
    monkeypatch.setattr(li, "_predictor", None)

    p1 = li.get_advanced_predictor()
    registry.path = second
    registry.name = "v2"
    p2 = li.get_advanced_predictor()

    assert p1.version == "v1"
    assert p2.version == "v2"
    assert p2.model_path == second
    assert p2 is not p1


def test_inference_engine_replaces_cached_predictor_when_singleton_rotates(tmp_path, monkeypatch):
    import ml.inference_engine as ie
    import ml.live_inference as li

    old = SimpleNamespace(version="v1", model_path=tmp_path / "old.pkl")
    new = SimpleNamespace(version="v2", model_path=tmp_path / "new.pkl")
    inference = ie.InferenceEngine()
    inference._predictor = old
    # the engine always calls get_advanced_predictor(symbol=...) — the stub must accept the kwarg
    monkeypatch.setattr(li, "get_advanced_predictor", lambda symbol=None: new)

    assert inference._get_predictor() is new
    assert inference._previous_model_path == old.model_path
    assert inference._active_model_path == new.model_path
