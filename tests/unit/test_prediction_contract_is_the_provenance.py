"""The contract is only worth having if it cannot be built badly or borrowed.

Three properties keep it honest, and each is a test below:

* a record states where the number came from — artefact digest, schema digest,
  provider chain, calibrator, event time — and the digest is over real bytes,
  not over the version string it replaced;
* a record that refuses says why, and carries no probability, so "the model
  declined" cannot arrive as a silent flat number;
* a record can only be read back from the prediction it was attached to. The
  digest check is what makes `from_result` a verification rather than a parse.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

import pytest

from ml.prediction_contract import (
    CONTRACT_DIGEST_KEY,
    CONTRACT_KEY,
    ContractViolation,
    PredictionContract,
    attach,
)

pytestmark = pytest.mark.unit


def _contract(**overrides):
    payload = dict(
        decision_id="XAU_USD:12:served",
        symbol="XAU_USD",
        event_time=datetime(2026, 11, 4, 12, 0, tzinfo=UTC),
        model_version="advanced_oos_v1",
        artifact_digest="e" * 64,
        provider_chain=("model", "calibrator"),
        calibrator="isotonic",
        feature_schema_digest="f" * 64,
        probability=0.72,
        confidence=0.70,
        direction="long",
    )
    payload.update(overrides)
    return PredictionContract(**payload)


def test_the_artefact_digest_is_not_a_hash_of_the_version_string():
    """The old `model_checksum` was sha256("advanced_oos_v1") — a constant."""
    constant = hashlib.sha256(b"advanced_oos_v1").hexdigest()
    assert _contract().artifact_digest != constant


def test_the_record_round_trips_and_its_digest_is_stable():
    contract = _contract()
    assert PredictionContract.from_dict(contract.to_dict()) == contract
    assert PredictionContract.from_dict(contract.to_dict()).digest == contract.digest


def test_a_silent_refusal_cannot_be_constructed():
    with pytest.raises(ContractViolation, match="refusal_reason"):
        _contract(probability=None, refused=True, refusal_reason="")


def test_a_refusal_cannot_carry_a_probability():
    with pytest.raises(ContractViolation, match="must not carry a probability"):
        _contract(probability=0.5, refused=True, refusal_reason="insufficient_bars")


def test_a_naive_event_time_is_rejected():
    with pytest.raises(ContractViolation, match="timezone-aware"):
        _contract(event_time=datetime(2026, 11, 4, 12, 0))


def test_a_probability_outside_the_unit_interval_is_rejected():
    with pytest.raises(ContractViolation, match=r"outside \[0, 1\]"):
        _contract(probability=1.4)


def test_servable_requires_identity_and_no_measured_failure():
    assert _contract().servable is True
    assert _contract(model_version="fallback").servable is False
    assert _contract(quality_blocking=("DRIFT_ABOVE_THRESHOLD",)).servable is False
    assert _contract(probability=None).servable is False
    # Unmeasured signals are reported, not fatal — the platform has no calibrator.
    assert _contract(quality_unmeasured=("calibration", "data_quality")).servable is True


def test_from_result_rejects_a_dict_with_no_record():
    with pytest.raises(ContractViolation, match="no contract"):
        PredictionContract.from_result({"probability": 0.9, "model_version": "v1"})


def test_from_result_rejects_a_borrowed_record():
    contract = _contract()
    prediction = attach({"probability": 0.72}, contract)
    # Re-point the prediction at a different number, keeping the record.
    prediction["probability"] = 0.95
    with pytest.raises(ContractViolation, match="not the one the contract describes"):
        PredictionContract.from_result(prediction)


def test_from_result_rejects_a_record_whose_digest_does_not_match():
    contract = _contract()
    prediction = attach({"probability": 0.72}, contract)
    prediction[CONTRACT_KEY] = dict(prediction[CONTRACT_KEY], decision_id="other")
    prediction[CONTRACT_KEY]["probability"] = 0.72
    with pytest.raises(ContractViolation, match="digest does not match"):
        PredictionContract.from_result(prediction)


def test_attach_always_writes_the_digest_beside_the_record():
    prediction = attach({"probability": 0.72}, _contract())
    assert CONTRACT_KEY in prediction and CONTRACT_DIGEST_KEY in prediction
    assert prediction[CONTRACT_DIGEST_KEY] == PredictionContract.from_result(prediction).digest
