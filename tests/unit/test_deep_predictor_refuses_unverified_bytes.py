# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`DeepPredictor.load` must verify the artifact before it deserialises it.

The loader calls ``torch.load(..., weights_only=False)`` because the checkpoint
carries non-tensor metadata. That is a pickle: it can execute code while it
loads. The comment beside it said "Path is validated by caller" and no caller
validated anything, so ``model_checksums.json`` recorded a digest that nothing
ever compared against — the baseline looked like a control and was decoration.

The check now lives in the loader, before the load, because a gate a caller can
forget is not a gate. These tests exercise the refusal paths and, just as
importantly, the ACCEPT path: a check that refuses everything gets deleted.
"""

from __future__ import annotations

from pathlib import Path

import pytest

# torch is an optional ML dependency (not in requirements-ci.lock.txt) and the
# `*.pt` checkpoint is gitignored by owner decision; a clean clone has neither.
pytest.importorskip("torch")
CHECKPOINT_PATH = Path(__file__).resolve().parents[2] / "ml" / "saved_models" / "lstm_signal.pt"
pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(
        not CHECKPOINT_PATH.exists(),
        reason="ml/saved_models/lstm_signal.pt is gitignored and not present in this checkout",
    ),
]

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


def test_the_shipped_checkpoint_loads():
    """The happy path must keep working, or the gate is untested in practice."""
    from research.pipeline.models_deep import DeepPredictor

    predictor = DeepPredictor.load(str(CHECKPOINT))
    assert predictor.n_features > 0


def test_tampered_bytes_are_refused_before_deserialisation(tmp_path, monkeypatch):
    """A single flipped byte must refuse the load, and must not reach torch.load.

    The second half matters more than the first: if refusal happened after
    deserialisation the code would already have run.
    """
    import shutil

    from research.pipeline import models_deep

    target = tmp_path / "lstm_signal.pt"
    shutil.copy2(CHECKPOINT, target)

    # Same bytes -> accepted, so the fixture is a real servable artifact.
    from research.pipeline.models_deep import DeepPredictor

    assert DeepPredictor.load(str(target)).n_features > 0

    # Flip one byte in the middle of the file and register nothing: the recorded
    # digest no longer describes these bytes.
    payload = bytearray(target.read_bytes())
    payload[len(payload) // 2] ^= 0xFF
    target.write_bytes(bytes(payload))

    reached: list[object] = []
    real_load = models_deep.torch.load

    def spy(*args, **kwargs):
        reached.append(args)
        return real_load(*args, **kwargs)

    monkeypatch.setattr(models_deep.torch, "load", spy)

    with pytest.raises(RuntimeError, match="REFUSING to load"):
        DeepPredictor.load(str(target))
    assert not reached, "torch.load ran on bytes that failed the integrity check"


def test_an_unlisted_artifact_is_refused_in_production(tmp_path, monkeypatch):
    """Fail-closed in the PACKAGED directory: an unrecorded artifact is not trusted.

    Bootstrapping a baseline is legitimate for `ML_MODEL_DIR` and for a
    development checkout — an operator's retrain job wrote those files and no
    shipped baseline could exist for them. The packaged directory is the case
    that is NOT legitimate: its baseline is committed beside the artifacts, so a
    missing entry there means the file arrived unrecorded.
    """
    import shutil

    import ml as ml_pkg

    target = tmp_path / "unknown_model.pt"
    shutil.copy2(CHECKPOINT, target)

    monkeypatch.setattr(ml_pkg, "_PACKAGED", tmp_path)
    monkeypatch.setattr(ml_pkg, "_BOOTSTRAP_OK_ENVS", frozenset())
    monkeypatch.setenv("APP_ENV", "production")

    from research.pipeline.models_deep import DeepPredictor

    with pytest.raises(RuntimeError, match="REFUSING to load"):
        DeepPredictor.load(str(target))


def test_the_refusal_names_the_reason(tmp_path, monkeypatch):
    """An operator must be able to tell tampering from a missing file."""
    import shutil

    import ml as ml_pkg

    target = tmp_path / "corrupt.pt"
    shutil.copy2(CHECKPOINT, target)

    # Recorded honestly first, so the ONLY thing wrong is the bytes.
    monkeypatch.setattr(ml_pkg, "_PACKAGED", tmp_path)
    from ml import _record_checksums
    from research.pipeline.models_deep import DeepPredictor

    _record_checksums(tmp_path)
    monkeypatch.setattr(ml_pkg, "_BOOTSTRAP_OK_ENVS", frozenset())
    monkeypatch.setenv("APP_ENV", "production")

    payload = bytearray(target.read_bytes())
    payload[-1] ^= 0xFF
    target.write_bytes(bytes(payload))

    with pytest.raises(RuntimeError) as caught:
        DeepPredictor.load(str(target))
    message = str(caught.value)
    assert "integrity" in message
    assert "not a missing model" in message
