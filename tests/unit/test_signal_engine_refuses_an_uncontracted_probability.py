"""A probability that did not come through the engine cannot be traded on.

`core/signal_engine.py` used to accept any dict with the right shape: `fallback`
False, `evidence["model_quality_passed"]` True, a number in [0, 1]. Three
consequences, in the order they matter:

* A probability assembled anywhere in the process — a backfill, a test helper, a
  half-migrated module — was served as a model opinion because it looked like
  one. Shape is not provenance.
* `passed is True` means "all three quality signals were measured and in
  bounds". The isotonic calibrator is absent on this platform, so that could
  never hold: every prediction was refused, and the refusal looked like
  prudence. The right question is whether a *measured* signal failed.
* The old fallback for a refusal was strategy confidence, which turned "the
  model declined" into "the strategy is confident" — the same trade, with a
  different justification.

`_compute_ml_probability` now reads a `PredictionContract` off the prediction and
verifies it against the dict it was attached to. These tests pin each refusal
and the one acceptance, and they pin the absence of a base-confidence fallback.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

import core.signal_engine as se
from ml.prediction_contract import PredictionContract, attach

pytestmark = pytest.mark.unit

_DATA = {"bars": [{"open": 1900.0, "high": 1930.0, "low": 1890.0, "close": 1920.0, "volume": 5000.0}] * 120}


def _contract(**overrides):
    payload = {
        "decision_id": "XAUUSD:7:served",
        "symbol": "XAUUSD",
        "event_time": datetime.now(UTC),
        "model_version": "advanced_oos_v1",
        "artifact_digest": "c" * 64,
        "provider_chain": ("model", "calibrator"),
        "calibrator": "isotonic",
        "feature_schema_digest": "d" * 64,
        "probability": 0.72,
        "confidence": 0.72,
        "direction": "long",
    }
    payload.update(overrides)
    return PredictionContract(**payload)


def _result(contract=None, **dict_overrides):
    contract = contract or _contract()
    result = {
        "fallback": False,
        "probability": round(float(contract.probability or 0.0), 4),
        "model_version": contract.model_version,
        "evidence": {"model_quality_passed": True},
    }
    result.update(dict_overrides)
    return attach(result, contract)


def _serve(result):
    gateway = MagicMock()
    gateway.predict.return_value = result
    with patch.object(se, "_ML_AVAILABLE", True):
        with patch("ml.inference_engine.get_inference_engine", return_value=gateway):
            return se._compute_ml_probability(_DATA, "XAUUSD", 0.61)


def test_a_contracted_prediction_is_served():
    assert _serve(_result()) == (0.72, "advanced_oos_v1")


def test_a_bare_dict_is_refused_even_with_perfect_looking_evidence():
    """Shape is not provenance. This used to be accepted."""
    bare = {
        "fallback": False,
        "probability": 0.95,
        "model_version": "advanced_oos_v1",
        "evidence": {"model_quality_passed": True},
    }
    assert _serve(bare) == (None, "none")


def test_a_transplanted_contract_is_refused():
    """The record's digest must match the prediction it was attached to."""
    result = _result()
    result["probability"] = 0.99  # the number now disagrees with the record
    assert _serve(result) == (None, "none")


def test_a_record_cannot_be_swapped_between_predictions():
    result = _result()
    result["contract_digest"] = "0" * 64
    assert _serve(result) == (None, "none")


def test_a_refusal_is_not_served_and_keeps_its_reason():
    contract = _contract(
        probability=None,
        confidence=0.0,
        direction="neutral",
        refused=True,
        refusal_reason="insufficient_bars",
    )
    result = attach({"fallback": True, "probability": None, "model_version": "fallback"}, contract)
    assert _serve(result) == (None, "none")


def test_unmeasured_quality_is_not_a_block():
    """The calibrator is absent on this platform; absence must not refuse."""
    contract = _contract(quality_unmeasured=("calibration",))
    assert contract.quality_blocking == ()
    assert _serve(_result(contract)) == (0.72, "advanced_oos_v1")


def test_measured_quality_failure_blocks():
    contract = _contract(quality_blocking=("DRIFT_ABOVE_THRESHOLD",))
    assert _serve(_result(contract)) == (None, "none")


def test_a_fallback_version_is_not_served():
    contract = _contract(model_version="fallback")
    result = {
        "fallback": True,
        "probability": 0.72,
        "model_version": "fallback",
    }
    assert _serve(attach(result, contract)) == (None, "none")


def test_the_base_confidence_is_never_substituted_for_a_refusal():
    """The whole point: a refusal is absent, not the strategy's own confidence."""
    probability, version = _serve({"fallback": False, "probability": 0.95})
    assert (probability, version) == (None, "none")


def test_the_engine_stamps_a_contract_on_a_real_prediction():
    """End-to-end: the engine's own output passes the check the engine writes."""
    from ml.inference_engine import InferenceEngine

    engine = InferenceEngine()
    import pandas as pd

    frame = pd.DataFrame(
        {
            "open": [1900.0] * 120,
            "high": [1930.0] * 120,
            "low": [1890.0] * 120,
            "close": [1920.0] * 120,
            "volume": [5000.0] * 120,
        }
    )
    result, contract = engine.predict_with_contract(frame, symbol="XAU_USD")
    assert isinstance(contract, PredictionContract)
    assert result["contract_digest"] == contract.digest
    # Whatever the engine decided, the record and the dict agree about it.
    assert PredictionContract.from_result(result) == contract
    assert contract.symbol == "XAU_USD"
    assert contract.event_time.tzinfo is not None
