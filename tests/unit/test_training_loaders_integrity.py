# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

"""Corrupt real saved bytes and prove every training loader refuses them."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest


def test_scaler_load_refuses_unrecorded_pickle_before_unpickling(tmp_path, monkeypatch):
    from ml import training

    path = tmp_path / "scaler.pkl"
    path.write_bytes(b"payload")
    monkeypatch.setattr(training._mod.joblib, "load", lambda _: pytest.fail("unpickled untrusted bytes"))
    with pytest.raises(ValueError, match="integrity"):
        training.FeatureEngineer(include_macro=False, include_regime=False).load_scaler(str(path))
    assert not (tmp_path / "model_checksums.json").exists()


@pytest.mark.parametrize("model_name", ["XGBoostModel", "RandomForestModel"])
def test_training_pickle_loader_refuses_modified_saved_artifact(tmp_path, monkeypatch, model_name):
    from ml import training

    path = tmp_path / "model.pkl"
    monkeypatch.setattr(training._mod, "XGBOOST_AVAILABLE", True)
    instance = getattr(training, model_name)()
    instance.model = object()
    monkeypatch.setattr(training._mod.joblib, "dump", lambda _model, target: Path(target).write_bytes(b"original"))
    instance.save(str(path))
    path.write_bytes(b"original!")
    monkeypatch.setattr(training._mod.joblib, "load", lambda _: pytest.fail("unpickled modified bytes"))
    with pytest.raises(ValueError, match="integrity"):
        getattr(training, model_name)().load(str(path))


def test_training_keras_loader_refuses_changed_savedmodel_nested_file(tmp_path, monkeypatch):
    from ml import training

    monkeypatch.setattr(training._mod, "TENSORFLOW_AVAILABLE", True)
    path = tmp_path / "model.h5"
    nested = path / "variables" / "weights.bin"

    def save(target):
        nested.parent.mkdir(parents=True)
        nested.write_bytes(b"weights")

    instance = training.LSTMModel()
    instance.model = SimpleNamespace(save=save)
    instance.save(str(path))
    nested.write_bytes(b"changed")
    monkeypatch.setattr(training._mod, "load_model", lambda _: pytest.fail("loaded modified SavedModel"), raising=False)
    with pytest.raises(ValueError, match="integrity"):
        training.LSTMModel().load(str(path))


def test_predictor_savedmodel_requires_manifest_and_refuses_corruption(tmp_path, monkeypatch):
    from ml.models import lstm_predictor

    path = tmp_path / "network.keras"
    nested = path / "variables" / "weights.bin"
    nested.parent.mkdir(parents=True)
    nested.write_bytes(b"weights")
    predictor = lstm_predictor.LSTMPredictor.__new__(lstm_predictor.LSTMPredictor)
    predictor.model = SimpleNamespace(save=lambda _: None)
    monkeypatch.setattr(
        lstm_predictor,
        "keras",
        SimpleNamespace(models=SimpleNamespace(load_model=lambda _: pytest.fail("loaded untrusted SavedModel"))),
        raising=False,
    )
    with pytest.raises(ValueError, match="integrity"):
        predictor.load(str(path))
    assert not (tmp_path / "model_checksums.json").exists()
    predictor.save(str(path))
    nested.write_bytes(b"modified")
    with pytest.raises(ValueError, match="integrity"):
        predictor.load(str(path))


def test_corrupt_manifest_cannot_be_repaired_during_load(tmp_path, monkeypatch):
    from ml import training

    path = tmp_path / "forest.pkl"
    path.write_bytes(b"fake-model")
    (tmp_path / "model_checksums.json").write_text(json.dumps({path.name: "bad-digest"}))
    monkeypatch.setattr(training._mod.joblib, "load", lambda _: pytest.fail("loaded modified model"))
    with pytest.raises(ValueError, match="integrity"):
        training.RandomForestModel().load(str(path))
    assert json.loads((tmp_path / "model_checksums.json").read_text())[path.name] == "bad-digest"


def test_saved_scaler_round_trips_through_recorded_digest(tmp_path):
    from ml import training

    path = tmp_path / "scaler.pkl"
    scaler = training.FeatureEngineer(include_macro=False, include_regime=False)
    scaler.save_scaler(str(path))

    restored = training.FeatureEngineer(include_macro=False, include_regime=False)
    restored.load_scaler(str(path))
    assert type(restored.scaler) is type(scaler.scaler)
    assert path.name in json.loads((tmp_path / "model_checksums.json").read_text())


def test_savedmodel_file_list_is_bound_before_loading(tmp_path):
    from ml.model_artifact_integrity import record_artifact, verify_artifact

    path = tmp_path / "model.keras"
    nested = path / "variables"
    nested.mkdir(parents=True)
    (nested / "weights.bin").write_bytes(b"weights")
    record_artifact(path)
    verify_artifact(path)
    (nested / "additional.bin").write_bytes(b"unrecorded addition")
    with pytest.raises(ValueError, match="integrity"):
        verify_artifact(path)


def test_savedmodel_symlinks_cannot_leave_verified_directory(tmp_path):
    from ml.model_artifact_integrity import record_artifact, verify_artifact

    path = tmp_path / "model.keras"
    path.mkdir()
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"outside")
    (path / "escaped.bin").symlink_to(outside)
    with pytest.raises(ValueError, match="integrity"):
        record_artifact(path)
    assert not (tmp_path / "model_checksums.json").exists()
    with pytest.raises(ValueError, match="integrity"):
        verify_artifact(path)
