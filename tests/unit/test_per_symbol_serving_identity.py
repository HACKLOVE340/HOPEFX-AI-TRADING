"""Per-symbol serving: does a prediction identify the artifact that made it?

Two defects are pinned here. Both were source-level findings, and both are the
kind that a dashboard cannot catch: each produces a plausible number, attributed
to the wrong model.

**1. Verification consults the global pointer.** The per-symbol loader resolves
`USD_JPY` to `USD_JPY/xgb.pkl` and constructs a predictor with that path and
version. But `_verify_model_integrity()` asked the registry for the *global*
active version. A correctly mapped symbol artifact is therefore checked against
an identity that was never chosen for it — it is either rejected for not
matching the global model, or (worse) accepted while the global pointer speaks
for it.

**2. The contract stamps the engine's predictor, not the symbol's.** `_contract()`
is built for one `symbol` but took `artifact_digest` from `self._predictor`, the
engine's shared instance. With per-symbol models the digest in the evidence
belongs to whichever model the engine happened to hold, so a decision record can
name bytes that did not produce the probability beside it. In a system whose
whole claim is auditable decisions, that is the record lying.

Both tests fail against the current implementation. That is the point: the
per-symbol path has never been exercised end to end, so nothing has yet asserted
that the model which scores is the model which is named.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest


def _write_manifest(root: Path, *, active_models: dict[str, str], versions: dict) -> Path:
    """A registry naming a per-symbol pointer, plus real artifact bytes to verify."""
    manifest = {
        "schema_version": 1,
        # A global pointer that is deliberately a different model: this is what
        # makes the defect observable instead of coincidentally correct.
        "active_version": "xau_global",
        "active_models": active_models,
        "versions": versions,
    }
    path = root / "registry.json"
    path.write_text(json.dumps(manifest))
    return path


@pytest.fixture()
def registry_dir(tmp_path, monkeypatch):
    from ml.model_registry import ModelRegistry
    import ml.model_registry as mr

    root = tmp_path / "models"
    root.mkdir()

    # Two real artifacts with distinct bytes so their digests differ.
    (root / "xau_global.pkl").write_bytes(b"GLOBAL-XAU-ARTIFACT")
    jpy = root / "USD_JPY"
    jpy.mkdir()
    (jpy / "xgb.pkl").write_bytes(b"SYMBOL-USDJPY-ARTIFACT")

    digest_jpy = hashlib.sha256((jpy / "xgb.pkl").read_bytes()).hexdigest()
    digest_xau = hashlib.sha256((root / "xau_global.pkl").read_bytes()).hexdigest()

    path = _write_manifest(
        root,
        active_models={"USDJPY": "usdjpy_xgb"},
        versions={
            "xau_global": {
                "name": "xau_global",
                "state": "active",
                "symbol": "XAU_USD",
                "file": "xau_global.pkl",
                "sha256": digest_xau,
            },
            "usdjpy_xgb": {
                "name": "usdjpy_xgb",
                "state": "active",
                "symbol": "USD_JPY",
                "file": "USD_JPY/xgb.pkl",
                "sha256": digest_jpy,
            },
        },
    )
    registry = ModelRegistry(registry_path=path)
    # The module-level singleton is what live_inference consults; the repo's
    # established injection point for it is this patch.
    monkeypatch.setattr(mr, "get_registry", lambda: registry)
    return root, path


def test_symbol_lookup_resolves_the_symbol_artifact(registry_dir):
    """The foundation the loader already has: symbol -> its own entry."""
    from ml.model_registry import ModelRegistry

    _root, path = registry_dir
    registry = ModelRegistry(registry_path=path)

    entry = registry.active_version_for_symbol("USD_JPY")
    assert entry is not None and entry["name"] == "usdjpy_xgb"
    # And the global pointer is a different model — so the two cannot both be
    # right, which is what makes the next test meaningful.
    assert registry.active_version()["name"] == "xau_global"


def test_verification_accepts_a_symbol_artifact_named_by_its_own_entry(registry_dir):
    """DEFECT 1: verification must consult the SYMBOL's identity.

    A predictor built for `USD_JPY` with that symbol's path and version must be
    accepted. Against the current implementation it is checked against
    `xau_global`, whose path differs, and refused (or passed while unverified,
    depending on environment) — never verified as itself.
    """
    from ml.live_inference import AdvancedModelPredictor

    root, _path = registry_dir

    predictor = AdvancedModelPredictor(
        model_path=root / "USD_JPY" / "xgb.pkl",
        model_version="usdjpy_xgb",
        symbol="USD_JPY",
    )

    assert predictor._verify_model_integrity() is True, (
        "a predictor whose path and version are exactly the symbol's active "
        "entry must pass verification; consulting the global pointer rejects it"
    )


def test_verification_refuses_a_symbol_artifact_claiming_the_wrong_version(registry_dir):
    """And the symbol path must still be checked, not waved through."""
    from ml.live_inference import AdvancedModelPredictor

    root, _path = registry_dir

    predictor = AdvancedModelPredictor(
        model_path=root / "USD_JPY" / "xgb.pkl",
        model_version="some_other_model",
        symbol="USD_JPY",
    )

    assert predictor._verify_model_integrity() is False


def test_contract_digest_identifies_the_model_that_scored(registry_dir):
    """DEFECT 2: the contract must stamp the digest of the scoring artifact.

    With a shared engine predictor, `_contract()` stamped that predictor's
    digest no matter which symbol it was building a record for.
    """
    from ml.inference_engine import InferenceEngine

    root, _path = registry_dir
    symbol_bytes = (root / "USD_JPY" / "xgb.pkl").read_bytes()
    expected = hashlib.sha256(symbol_bytes).hexdigest()

    engine = InferenceEngine.__new__(InferenceEngine)  # no model load for this unit

    class _SymbolPredictor:
        artifact_digest = expected
        version = "usdjpy_xgb"

    class _WrongPredictor:
        artifact_digest = hashlib.sha256(b"GLOBAL-XAU-ARTIFACT").hexdigest()
        version = "xau_global"

    # The engine holds one predictor; the symbol has another.
    engine._predictor = _WrongPredictor()
    engine._symbol_predictors = {"USD_JPY": _SymbolPredictor()}

    engine._prediction_contracts = {}

    contract = engine._contract(
        decision_id="d-1",
        symbol="USD_JPY",
        model_version="usdjpy_xgb",
        feature_schema_digest="schema",
        probability=0.53,
        confidence=0.53,
        direction="long",
    )

    assert contract.artifact_digest == expected, (
        "the contract named the engine's global artifact for a USD_JPY "
        "prediction; the evidence must identify the bytes that scored"
    )


def test_contract_without_a_symbol_predictor_stamps_nothing_rather_than_the_wrong_model(
    registry_dir,
):
    """An absent symbol predictor must yield no digest, not another model's.

    Stamping the global digest here would be worse than stamping none: it
    asserts provenance that does not exist.
    """
    from ml.inference_engine import InferenceEngine

    engine = InferenceEngine.__new__(InferenceEngine)

    class _WrongPredictor:
        artifact_digest = hashlib.sha256(b"GLOBAL-XAU-ARTIFACT").hexdigest()
        version = "xau_global"

    engine._predictor = _WrongPredictor()
    engine._symbol_predictors = {}
    engine._prediction_contracts = {}

    contract = engine._contract(
        decision_id="d-2",
        symbol="EUR_USD",
        model_version="eur_xgb",
        feature_schema_digest="schema",
        probability=0.51,
        confidence=0.51,
        direction="long",
    )

    assert contract.artifact_digest == ""


# ─────────────────────────────────────────────────────────────────────────────
# LSTM artifact contract: availability must describe the load, not the laziness
# ─────────────────────────────────────────────────────────────────────────────


def test_lstm_availability_reflects_the_artifact_not_whether_it_was_touched():
    """`is_available()` must attempt the load it reports on.

    `predict()` lazy-loads its checkpoint. `is_available()` returned the flag
    that load sets, without ever calling it — so a health check ran before the
    first prediction reported `False` for a model that scores correctly. That is
    the "loads but cannot score" defect inverted: here it scores but reports
    itself absent, which is just as misleading on a readiness surface and was
    live: the layer answered 0.5533 for a 260-bar frame while claiming
    `is_available() == False`.
    """
    from ml.lstm_signal_layer import LSTMSignalLayer

    layer = LSTMSignalLayer()
    if not layer._model_path.exists():  # pragma: no cover - artifact is committed
        pytest.skip(f"no LSTM checkpoint at {layer._model_path}")

    # A fresh instance has attempted nothing yet; availability must still be a
    # statement about the artifact, not about the absence of a prior call.
    assert layer.is_available() is True, (
        "is_available() reported the model absent before attempting the load it "
        "is describing; the checkpoint is present and predict() can load it"
    )


def test_lstm_reports_unavailable_when_the_artifact_is_genuinely_absent(tmp_path):
    """And the honest case must still say no."""
    from ml.lstm_signal_layer import LSTMSignalLayer

    layer = LSTMSignalLayer(model_path=tmp_path / "does_not_exist.pt")
    assert layer.is_available() is False
