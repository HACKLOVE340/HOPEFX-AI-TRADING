"""Probability calibration and abstention policy for ML signals.

The policy is deliberately conservative: a probability is not a trade signal
unless it is finite, calibrated, outside the neutral band, and backed by a
measured calibration report.
"""

from __future__ import annotations

import importlib
import math
import os
from dataclasses import dataclass
from typing import Any

import numpy as np

_IsotonicRegression: Any = importlib.import_module("sklearn.isotonic").IsotonicRegression


# Daily fallback histories expose roughly 80 OOS rows.  Thirty observations per
# calibration fit is the minimum workable staging threshold here; production
# promotion still requires the measured score floor below and must not treat a
# small-sample report as strong evidence.
MIN_CALIBRATION_SAMPLES = int(os.getenv("ML_MIN_CALIBRATION_SAMPLES", "30"))
MIN_CALIBRATION_SCORE = float(os.getenv("ML_MIN_CALIBRATION_SCORE", "0.70"))
ABSTAIN_LOW = float(os.getenv("ML_ABSTAIN_LOW", "0.40"))
ABSTAIN_HIGH = float(os.getenv("ML_ABSTAIN_HIGH", "0.60"))


@dataclass(frozen=True)
class CalibrationReport:
    samples: int
    brier: float
    ece: float
    score: float
    passed: bool
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "samples": self.samples,
            "brier": self.brier,
            "ece": self.ece,
            "score": self.score,
            "passed": self.passed,
            "reason": self.reason,
        }


def _finite_probability(values: Any) -> np.ndarray:
    probs = np.asarray(values, dtype=float).reshape(-1)
    if probs.size == 0 or not np.isfinite(probs).all() or ((probs < 0) | (probs > 1)).any():
        raise ValueError("probabilities must be finite and within [0, 1]")
    return probs


def expected_calibration_error(probabilities: Any, labels: Any, bins: int = 10) -> float:
    probs = _finite_probability(probabilities)
    y = np.asarray(labels, dtype=float).reshape(-1)
    if len(probs) != len(y) or len(y) == 0 or not np.isfinite(y).all():
        raise ValueError("calibration labels must align and be finite")
    total = len(y)
    ece = 0.0
    for bucket in range(bins):
        lo = bucket / bins
        hi = (bucket + 1) / bins
        # isfinite is explicit here, not only inherited from _finite_probability
        mask = np.isfinite(probs) & (probs >= lo) & ((probs < hi) if bucket < bins - 1 else (probs <= hi))
        if mask.any():
            ece += float(mask.sum() / total) * abs(float(probs[mask].mean()) - float(y[mask].mean()))
    return float(ece)


def fit_isotonic_calibrator(raw_probabilities: Any, labels: Any) -> tuple[Any, CalibrationReport]:
    probs = _finite_probability(raw_probabilities)
    y = np.asarray(labels, dtype=float).reshape(-1)
    if len(probs) != len(y) or len(probs) < MIN_CALIBRATION_SAMPLES:
        raise ValueError(f"at least {MIN_CALIBRATION_SAMPLES} calibration samples are required")
    if not np.isfinite(y).all() or not set(np.unique(y)).issubset({0.0, 1.0}) or len(np.unique(y)) < 2:
        raise ValueError("calibration labels must contain both binary classes")
    calibrator = _IsotonicRegression(out_of_bounds="clip").fit(probs, y)
    calibrated = _finite_probability(calibrator.predict(probs))
    brier = float(np.mean((calibrated - y) ** 2))
    ece = expected_calibration_error(calibrated, y)
    score = float(max(0.0, min(1.0, 1.0 - ece)))
    passed = score >= MIN_CALIBRATION_SCORE
    return calibrator, CalibrationReport(
        len(y), brier, ece, score, passed, "passed" if passed else "calibration score below floor"
    )


def apply_calibrator(calibrator: Any, raw_probability: float) -> float:
    raw = float(raw_probability)
    if not math.isfinite(raw) or not 0.0 <= raw <= 1.0:
        raise ValueError("raw probability is not finite or within [0, 1]")
    calibrated = float(np.asarray(calibrator.predict([raw]), dtype=float).reshape(-1)[0])
    if not math.isfinite(calibrated) or not 0.0 <= calibrated <= 1.0:
        raise ValueError("calibrator returned an invalid probability")
    return calibrated


def abstention_decision(
    probability: float | None,
    *,
    calibration: CalibrationReport | dict[str, Any] | None,
    feature_quality: bool = True,
) -> dict[str, Any]:
    """Return a signal decision; refuse to invent a probability on failure."""
    if probability is None or not feature_quality:
        return {
            "abstain": True,
            "direction": "neutral",
            "probability": None,
            "confidence": 0.0,
            "reason": "unusable_features",
        }
    try:
        probability = float(probability)
    except (TypeError, ValueError):
        probability = float("nan")
    if not math.isfinite(probability) or not 0.0 <= probability <= 1.0:
        return {
            "abstain": True,
            "direction": "neutral",
            "probability": None,
            "confidence": 0.0,
            "reason": "invalid_probability",
        }
    report = calibration.as_dict() if isinstance(calibration, CalibrationReport) else calibration
    if not report or not bool(report.get("passed")) or float(report.get("score", 0.0)) < MIN_CALIBRATION_SCORE:
        return {
            "abstain": True,
            "direction": "neutral",
            "probability": None,
            "confidence": 0.0,
            "reason": "calibration_unproven",
        }
    confidence = abs(probability - 0.5) * 2.0
    if ABSTAIN_LOW <= probability <= ABSTAIN_HIGH:
        return {
            "abstain": True,
            "direction": "neutral",
            "probability": probability,
            "confidence": confidence,
            "reason": "low_confidence",
        }
    return {
        "abstain": False,
        "direction": "long" if probability > 0.5 else "short",
        "probability": probability,
        "confidence": confidence,
        "reason": "calibrated_threshold_passed",
    }
