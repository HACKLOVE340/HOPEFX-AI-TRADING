"""A missing measurement and a failing measurement are different facts.

`ModelQualitySnapshot` reported both as one `..._UNAVAILABLE_OR_BELOW_THRESHOLD`
code. With `MODEL_QUALITY_BLOCK` defaulting on (ADR 0019, accepted 2026-11-04)
that single code decides a question nobody asked: on this platform the isotonic
calibrator is absent and the data layer has no tick on most calls, so "absent
blocks" is a total inference outage wearing fail-closed's clothes, and "absent
passes" is a gate that never measured anything reporting a clean bill of health.

The gate now separates the states. `passed` still means all three measured and
in bounds; `blocking_reasons` carries only measured failures; `unmeasured` names
the rest, and the prediction carries that list in its evidence payload.
"""

from __future__ import annotations

import pytest

from ml.model_quality_gate import ModelQualityGate

pytestmark = pytest.mark.unit

GATE = ModelQualityGate(minimum_calibration=0.0, maximum_drift=3.0, minimum_data_quality=0.3)


def test_an_absent_score_is_unmeasured_not_below_threshold():
    snapshot = GATE.evaluate(calibration_score=None, drift_score=2.0, data_quality_score=0.9)

    assert snapshot.calibration_ok is False
    assert snapshot.passed is False, "an unmeasured signal must never read as a pass"
    assert snapshot.unmeasured == ("calibration",)
    assert snapshot.blocking_reasons == (), "absence was counted as a measurable failure"
    assert "CALIBRATION_UNMEASURED" in snapshot.reason_codes


def test_a_measured_failure_blocks_and_is_named():
    snapshot = GATE.evaluate(calibration_score=0.9, drift_score=4.5, data_quality_score=0.9)

    assert snapshot.blocking_reasons == ("DRIFT_ABOVE_THRESHOLD",)
    assert snapshot.unmeasured == ()


def test_both_states_can_hold_at_once():
    """A drifting model with no calibrator: one blocks, one is reported."""
    snapshot = GATE.evaluate(calibration_score=None, drift_score=9.0, data_quality_score=None)

    assert snapshot.blocking_reasons == ("DRIFT_ABOVE_THRESHOLD",)
    assert set(snapshot.unmeasured) == {"calibration", "data_quality"}
    assert set(snapshot.reason_codes) == {
        "DRIFT_ABOVE_THRESHOLD",
        "CALIBRATION_UNMEASURED",
        "DATA_QUALITY_UNMEASURED",
    }


def test_require_pass_refuses_a_measured_failure():
    with pytest.raises(RuntimeError, match="DRIFT_ABOVE_THRESHOLD"):
        GATE.require_pass(calibration_score=0.9, drift_score=4.5, data_quality_score=0.9)


def test_require_pass_does_not_refuse_absence():
    """Reporting absence is the caller's job; inventing a failure here is not."""
    snapshot = GATE.require_pass(calibration_score=None, drift_score=1.0, data_quality_score=0.9)
    assert snapshot.unmeasured == ("calibration",)
    assert snapshot.passed is False


def test_the_engine_carries_the_unmeasured_list_into_the_evidence():
    """A consumer reading only `passed: false` cannot tell drift from absence."""
    import inspect

    from ml import inference_engine

    source = inspect.getsource(inference_engine.InferenceEngine.predict)
    assert '"model_quality_unmeasured"' in source, (
        "the evidence payload does not separate unmeasured signals from failed ones"
    )
