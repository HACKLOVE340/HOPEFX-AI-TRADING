"""Refusal and abstention branches of ml/probability_policy.

The policy must refuse to invent a probability. Each branch below is a place it
could quietly do otherwise, so each one is pinned.
"""

from __future__ import annotations

import numpy as np
import pytest

from ml import probability_policy as pp
from ml.probability_policy import (
    CalibrationReport,
    abstention_decision,
    apply_calibrator,
    expected_calibration_error,
    fit_isotonic_calibrator,
)


def test_calibration_report_serialises_every_field() -> None:
    report = CalibrationReport(samples=120, brier=0.15, ece=0.03, score=0.95, passed=True, reason="ok")  # fmt: skip
    data = report.as_dict()
    assert data["samples"] == 120
    assert data["passed"] is True
    assert data["brier"] == 0.15
    assert set(data) == {"samples", "brier", "ece", "score", "passed", "reason"}


@pytest.mark.parametrize("bad", [[], [float("nan")], [1.5], [-0.1]])
def test_probabilities_must_be_finite_and_in_range(bad) -> None:
    with pytest.raises(ValueError, match="finite and within"):
        pp._finite_probability(bad)


def test_ece_refuses_misaligned_or_nonfinite_labels() -> None:
    with pytest.raises(ValueError, match="align and be finite"):
        expected_calibration_error([0.2, 0.8], [1.0])
    with pytest.raises(ValueError, match="align and be finite"):
        expected_calibration_error([0.2, 0.8], [1.0, float("nan")])


def test_ece_is_near_zero_for_a_calibrated_series() -> None:
    rng = np.random.default_rng(3)
    probs = rng.uniform(0.0, 1.0, 20000)
    labels = (rng.uniform(0.0, 1.0, 20000) < probs).astype(float)
    assert expected_calibration_error(probs, labels) < 0.02


def test_isotonic_refuses_too_few_samples() -> None:
    probs = np.linspace(0.1, 0.9, pp.MIN_CALIBRATION_SAMPLES - 1)
    labels = (probs > 0.5).astype(float)
    with pytest.raises(ValueError, match="calibration samples"):
        fit_isotonic_calibrator(probs, labels)


def test_isotonic_refuses_non_binary_labels() -> None:
    probs = np.linspace(0.05, 0.95, pp.MIN_CALIBRATION_SAMPLES + 20)
    labels = np.full(len(probs), 0.5)
    with pytest.raises(ValueError, match="both binary classes"):
        fit_isotonic_calibrator(probs, labels)


def test_isotonic_fits_on_two_classes_and_returns_a_report() -> None:
    rng = np.random.default_rng(5)
    probs = rng.uniform(0.0, 1.0, pp.MIN_CALIBRATION_SAMPLES + 100)
    labels = (rng.uniform(0.0, 1.0, len(probs)) < probs).astype(float)
    calibrator, report = fit_isotonic_calibrator(probs, labels)
    assert report.samples == len(probs)
    out = apply_calibrator(calibrator, 0.7)
    assert 0.0 <= out <= 1.0


def test_apply_calibrator_refuses_a_bad_raw_probability() -> None:
    class _Identity:
        def predict(self, x):
            return np.asarray(x, dtype=float)

    with pytest.raises(ValueError, match="raw probability"):
        apply_calibrator(_Identity(), float("nan"))
    with pytest.raises(ValueError, match="raw probability"):
        apply_calibrator(_Identity(), 1.2)


def test_apply_calibrator_refuses_an_invalid_calibrated_output() -> None:
    class _Broken:
        def predict(self, x):
            return np.asarray([2.0])

    with pytest.raises(ValueError, match="invalid probability"):
        apply_calibrator(_Broken(), 0.5)


def test_abstains_when_features_are_unusable() -> None:
    d = abstention_decision(0.9, calibration={"passed": True, "score": 0.99}, feature_quality=False)
    assert d["abstain"] is True and d["reason"] == "unusable_features" and d["probability"] is None


def test_abstains_on_a_non_numeric_probability() -> None:
    d = abstention_decision("not-a-number", calibration={"passed": True, "score": 0.99})
    assert d["reason"] == "invalid_probability"
    assert d["probability"] is None


def test_abstains_on_an_out_of_range_probability() -> None:
    d = abstention_decision(1.4, calibration={"passed": True, "score": 0.99})
    assert d["reason"] == "invalid_probability"


def test_abstains_when_calibration_is_unproven_or_below_the_floor() -> None:
    assert abstention_decision(0.9, calibration={"passed": False, "score": 0.99})["reason"] == "calibration_unproven"
    low = {"passed": True, "score": pp.MIN_CALIBRATION_SCORE - 0.01}
    assert abstention_decision(0.9, calibration=low)["reason"] == "calibration_unproven"


def test_accepts_a_calibration_report_object_and_signs_the_direction() -> None:
    report = CalibrationReport(samples=200, brier=0.15, ece=0.03, score=0.95, passed=True, reason="ok")  # fmt: skip
    long_d = abstention_decision(0.9, calibration=report)
    short_d = abstention_decision(0.1, calibration=report)
    assert long_d["abstain"] is False and long_d["direction"] == "long"
    assert short_d["abstain"] is False and short_d["direction"] == "short"
    assert long_d["confidence"] == pytest.approx(0.8)


def test_abstains_in_the_neutral_band_with_the_probability_kept() -> None:
    d = abstention_decision(0.5, calibration={"passed": True, "score": 0.99})
    assert d["abstain"] is True and d["reason"] == "low_confidence" and d["probability"] == 0.5
