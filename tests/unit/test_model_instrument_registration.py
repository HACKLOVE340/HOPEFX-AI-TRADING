from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


def test_registry_records_instrument_contract(tmp_path):
    from ml.model_registry import ModelRegistry

    artifact = tmp_path / "model.pkl"
    artifact.write_bytes(b"model")
    entry = ModelRegistry(tmp_path / "registry.json").register(
        "candidate",
        artifact,
        symbol="XAUUSD",
    )
    assert entry["symbol"] == "XAUUSD"


def test_bootstrap_carries_instrument_from_sidecar(tmp_path):
    from ml.model_registry import ModelRegistry

    artifact = tmp_path / "model.pkl"
    artifact.write_bytes(b"model")
    meta = tmp_path / "meta.json"
    meta.write_text(
        '{"symbol":"GC=F","oos_accuracy":0.0,"oos_auc":0.0,"oos_p_value":1.0}',
        encoding="utf-8",
    )
    entry = ModelRegistry(tmp_path / "registry.json").bootstrap_from_meta(
        meta_path=meta,
        model_path=artifact,
        name="candidate",
    )
    assert entry is not None
    assert entry["symbol"] == "GC=F"


def test_generic_training_registration_uses_real_registry_api(monkeypatch, tmp_path):
    import ml.run_training as run_training

    artifact = tmp_path / "candidate.pkl"
    artifact.write_bytes(b"candidate")
    seen = {}

    class Registry:
        def register(self, **kwargs):
            seen.update(kwargs)
            return {"sha256": "a" * 64}

    monkeypatch.setattr("ml.model_registry.ModelRegistry", lambda: Registry())
    run_training._register_with_model_registry(
        {"xgboost": {"model_path": str(artifact), "metrics": {"accuracy": 0.61}}},
        "XAU_USD",
        tmp_path,
    )

    assert seen["file_path"] == Path(artifact)
    assert seen["symbol"] == "XAU_USD"
    assert seen["oos_accuracy"] == pytest.approx(0.61)
    assert "path" not in seen and "metadata" not in seen
