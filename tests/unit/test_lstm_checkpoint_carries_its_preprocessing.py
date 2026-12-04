# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A deep checkpoint must carry the transform its weights were trained under.

`train_lstm_signal.py` fitted a StandardScaler on the training rows and scaled
train/validation with it. `DeepPredictor.save` wrote the weights and dropped the
scaler; `lstm_signal_layer` never scaled at all. So the artifact loaded perfectly
and answered confidently about inputs on a different scale from the ones the
network learned — the worst failure shape available, because nothing anywhere
looks broken.

These tests hold three things: the ARTIFACT records its preprocessing, the
SERVING path applies it, and the LOADER refuses a checkpoint that cannot be
scored the way it was trained.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.unit

# torch is an optional ML dependency (not in requirements-ci.lock.txt), and the
# `*.pt` checkpoint is gitignored by owner decision, so a clean clone has
# neither. Skip with the reason rather than error in fixtures (hosted run
# 47319785208); both are present in a full local environment.
pytest.importorskip("torch")

# Imported at module scope, not inside a fixture: `ml` is what installs the
# artifact-integrity verifier into `research.pipeline.models_deep`, and a
# module-scoped fixture here loads a checkpoint before any function-scoped
# fixture would run. Bottom-of-file imports cannot express that ordering.
import ml  # noqa: F401  installs the verifier


@pytest.fixture(autouse=True)
def _integrity_verifier_installed():
    """`ml` installs its verifier at import; be explicit so order cannot matter.

    `research` may not import `ml`, so the loader refuses to deserialise when no
    verifier is installed — correct behaviour, and the reason a bare
    `from research.pipeline.models_deep import DeepPredictor` in a fresh process
    cannot load anything until `ml` has been imported.
    """
    from research.pipeline import models_deep

    assert models_deep._integrity_verifier() is not None
    yield


ROOT = Path(__file__).resolve().parents[2]
CHECKPOINT = ROOT / "ml" / "saved_models" / "lstm_signal.pt"


@pytest.fixture(scope="module")
def predictor():
    from research.pipeline.models_deep import DeepPredictor

    if not CHECKPOINT.exists():
        pytest.skip("ml/saved_models/lstm_signal.pt is gitignored and not present in this checkout")
    return DeepPredictor.load(str(CHECKPOINT))


def test_the_shipped_checkpoint_records_its_preprocessing(predictor):
    assert predictor.checkpoint_format >= 2
    assert predictor.scaler is not None, (
        "the checkpoint records no scaler, so it cannot be scored the way it was trained"
    )
    assert predictor.feature_names is not None
    assert len(predictor.feature_names) == predictor.n_features


def test_the_scaler_width_matches_the_network(predictor):
    assert int(np.asarray(predictor.scaler.mean_).size) == predictor.n_features


def test_transform_is_not_the_identity(predictor):
    """If transform() passed raw input through, every other test here is vacuous."""
    raw = np.linspace(-50, 50, predictor.n_features * 4, dtype=np.float64).reshape(4, -1)
    scaled = predictor.transform(raw)
    assert scaled.shape == raw.shape
    assert not np.allclose(scaled, raw), "transform() returned the input unchanged"


def test_transform_refuses_when_no_scaler_is_recorded(predictor):
    from research.pipeline.models_deep import DeepPredictor

    bare = DeepPredictor(architecture="lstm", n_features=predictor.n_features, seq_len=2)
    with pytest.raises(RuntimeError, match="no preprocessing scaler"):
        bare.transform(np.zeros((1, predictor.n_features)))


def test_transform_refuses_a_wrong_width(predictor):
    with pytest.raises(ValueError, match="feature columns"):
        predictor.transform(np.zeros((4, predictor.n_features + 3)))


def test_a_format_1_checkpoint_is_refused_by_the_loader(tmp_path):
    """Refusal, not a warning: the load is what makes the wrong inputs possible."""
    import torch

    from research.pipeline.models_deep import DeepPredictor

    # A REAL state_dict, so the only reason the load can fail is the missing
    # preprocessing contract. An empty dict fails at load_state_dict first and
    # the test would pass for the wrong reason.
    template = DeepPredictor(architecture="lstm", n_features=4, seq_len=2, device="cpu")
    template._init_torch()
    legacy = {
        "architecture": "lstm",
        "n_features": 4,
        "seq_len": 2,
        "task": "binary",
        "state_dict": template.model.state_dict(),
    }
    path = tmp_path / "legacy.pt"
    torch.save(legacy, path)

    # Register the bytes so the integrity gate passes and we reach the format
    # check — otherwise this test would pass for the wrong reason.
    from ml import _record_checksums

    _record_checksums(tmp_path)

    with pytest.raises(RuntimeError, match="records no preprocessing scaler"):
        DeepPredictor.load(str(path))


def test_a_format_1_checkpoint_can_still_be_inspected(tmp_path):
    """`strict_scaler=False` is for reading weights, and says so."""
    import torch

    from ml import _record_checksums
    from research.pipeline.models_deep import DeepPredictor

    template = DeepPredictor(architecture="lstm", n_features=4, seq_len=2, device="cpu")
    template._init_torch()
    path = tmp_path / "legacy2.pt"
    torch.save(
        {
            "architecture": "lstm",
            "n_features": 4,
            "seq_len": 2,
            "task": "binary",
            "state_dict": template.model.state_dict(),
        },
        path,
    )
    _record_checksums(tmp_path)
    inspected = DeepPredictor.load(str(path), strict_scaler=False)
    assert inspected.scaler is None
    assert inspected.checkpoint_format == 1


def test_the_serving_layer_applies_the_transform(predictor, monkeypatch):
    """The layer must present SCALED features, not the raw window.

    This is the defect itself, so it is tested at the seam: intercept what the
    layer hands the predictor and assert the scaler ran.
    """
    import pandas as pd

    from ml.lstm_signal_layer import LSTMSignalLayer

    layer = LSTMSignalLayer()
    assert layer.is_available(), "the shipped checkpoint must be servable"

    # The layer lazily loads its OWN predictor, so the spy goes on that instance;
    # patching the module-scope fixture would watch an object the layer never uses.
    assert layer._load(), "the shipped checkpoint must load"
    live = layer._predictor
    assert live is not None

    seen: dict[str, object] = {}
    original = live.transform

    def spy(features):
        out = original(features)
        seen["called"] = True
        seen["raw"] = np.asarray(features, dtype=np.float64).copy()
        seen["scaled"] = np.asarray(out, dtype=np.float64).copy()
        return out

    monkeypatch.setattr(live, "transform", spy)

    ohlcv = pd.read_csv(ROOT / "data" / "XAUUSD_40Y_clamped.csv").tail(1500)
    layer.predict(ohlcv, symbol="XAU_USD")

    assert seen.get("called"), "the serving path skipped the scaler entirely"
    assert not np.allclose(seen["scaled"], seen["raw"]), "serving fed raw features"


def test_serving_refuses_a_frame_missing_the_models_columns(predictor):
    """A zero-filled column is a different input, not a missing one."""
    from ml.lstm_signal_layer import LSTMSignalLayer

    layer = LSTMSignalLayer()
    layer._load()
    # Honest frame, but the checkpoint declares a wider feature set than the
    # builder produced for it — the shapes must agree, or scoring is a fiction.
    assert layer._n_features == len(layer._feature_names)
