from __future__ import annotations

import importlib
from unittest.mock import patch

import pytest

joblib = importlib.import_module("joblib")

pytestmark = pytest.mark.unit


def _registry(tmp_path):
    from ml.model_registry import ModelRegistry

    return ModelRegistry(tmp_path / "registry.json")


def test_registered_staging_model_can_be_loaded_for_shadow(tmp_path):
    artifact = tmp_path / "candidate.pkl"
    joblib.dump({"kind": "shadow-candidate", "value": 7}, artifact)

    registry = _registry(tmp_path)
    registry.register("candidate_v1", artifact, symbol="XAU_USD")

    loaded = registry.load_model("candidate_v1")

    assert loaded == {"kind": "shadow-candidate", "value": 7}


def test_tampered_registered_model_is_refused_before_deserialisation(tmp_path):
    artifact = tmp_path / "candidate.pkl"
    joblib.dump({"kind": "original"}, artifact)

    registry = _registry(tmp_path)
    registry.register("candidate_v1", artifact, symbol="XAU_USD")
    artifact.write_bytes(b"tampered after registration")

    with patch("joblib.load") as loader:
        with pytest.raises(RuntimeError, match="SHA-256 MISMATCH"):
            registry.load_model("candidate_v1")

    loader.assert_not_called()


def test_unknown_shadow_version_cannot_be_loaded(tmp_path):
    registry = _registry(tmp_path)

    with pytest.raises(KeyError, match="not found"):
        registry.load_model("missing")


def test_missing_registered_artifact_cannot_be_loaded(tmp_path):
    artifact = tmp_path / "candidate.pkl"
    joblib.dump({"kind": "candidate"}, artifact)

    registry = _registry(tmp_path)
    registry.register("candidate_v1", artifact, symbol="XAU_USD")
    artifact.unlink()

    with pytest.raises(FileNotFoundError, match="does not exist"):
        registry.load_model("candidate_v1")


def test_model_registry_has_one_shadow_loader_definition():
    import ast
    from pathlib import Path

    source = Path("ml/model_registry.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    registry = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "ModelRegistry")
    loaders = [node for node in registry.body if isinstance(node, ast.FunctionDef) and node.name == "load_model"]

    assert len(loaders) == 1


def test_shadow_registration_records_serving_provenance(tmp_path):
    artifact = tmp_path / "candidate.pkl"
    joblib.dump({"kind": "candidate"}, artifact)
    registry = _registry(tmp_path)

    entry = registry.register(
        "candidate_v1",
        artifact,
        symbol="XAU_USD",
        timeframe_s=86400,
        target_horizon_bars=1,
    )

    assert entry["symbol"] == "XAU_USD"
    assert entry["timeframe_s"] == 86400
    assert entry["target_horizon_bars"] == 1


@pytest.mark.parametrize(
    ("field", "value"),
    [("timeframe_s", 0), ("target_horizon_bars", -1)],
)
def test_invalid_shadow_provenance_is_refused(tmp_path, field, value):
    artifact = tmp_path / "candidate.pkl"
    joblib.dump({"kind": "candidate"}, artifact)
    registry = _registry(tmp_path)

    kwargs = {field: value}
    with pytest.raises(ValueError, match=field):
        registry.register("candidate_v1", artifact, **kwargs)
