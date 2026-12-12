# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Sixty models were rejected for "no edge"; the pipeline could not classify at all.

These tests exercise `ml/prediction_health.py`, which exists because nothing in
the training path asked whether the fitted object distinguishes anything. It
reported accuracy, AUC and Sharpe from a model that emitted one class for every
input, and every number was correctly computed from a degenerate object.

The cases below are the real ones: the measured collapse, its mirror image (which
nobody had noticed is equally broken), and the healthy models that must NOT be
flagged — a guard that fires on a working model gets deleted, taking the real
detection with it.
"""

from __future__ import annotations

import numpy as np
import pytest

pytestmark = pytest.mark.unit


# ---- the measured collapse -------------------------------------------------


def test_the_actual_collapse_is_caught():
    """94% up, the distribution measured from CalibratedClassifierCV(cv=3)."""
    from ml.prediction_health import check_probabilities

    rng = np.random.default_rng(0)
    p = np.clip(rng.normal(0.55, 0.03, 756), 0, 1)  # measured: [0.365, 0.701]
    health = check_probabilities(p)

    assert not health.healthy
    assert any("do not depend on the input" in f or "does not depend on the input" in f for f in health.findings), (
        health.findings
    )


def test_a_perfectly_constant_up_prediction_is_caught():
    from ml.prediction_health import check_probabilities

    health = check_probabilities(np.full(700, 0.62))
    assert not health.healthy
    assert any("up" in f for f in health.findings)


def test_a_perfectly_constant_down_prediction_is_caught_too():
    """The mirror. Nobody was watching this direction, and it is equally broken."""
    from ml.prediction_health import check_probabilities

    health = check_probabilities(np.full(700, 0.31))
    assert not health.healthy
    assert any("down" in f for f in health.findings)


def test_a_handful_of_distinct_values_is_caught():
    from ml.prediction_health import check_probabilities

    p = np.tile([0.45, 0.55], 350)  # varies, but only between two values
    health = check_probabilities(p)
    assert not health.healthy
    assert any("distinct" in f for f in health.findings)


def test_non_finite_predictions_are_a_finding():
    from ml.prediction_health import check_probabilities

    p = np.random.default_rng(1).normal(0.5, 0.1, 500)
    p[:5] = np.nan
    health = check_probabilities(p)
    assert not health.healthy
    assert any("not finite" in f for f in health.findings)


def test_an_empty_vector_is_a_finding_not_a_pass():
    from ml.prediction_health import check_probabilities

    health = check_probabilities([])
    assert not health.healthy
    assert "no predictions" in health.summary()


# ---- healthy models must not be flagged ------------------------------------


def test_the_raw_xgboost_distribution_is_healthy():
    """Measured: 54.7% up, range 0.061-0.929. This must pass."""
    from ml.prediction_health import check_probabilities

    rng = np.random.default_rng(2)
    p = np.clip(rng.beta(2, 1.8, 756), 0.01, 0.99)
    health = check_probabilities(p)
    assert health.healthy, health.findings


def test_a_genuinely_imbalanced_but_informative_model_passes():
    """67% up on a 55/45 problem is a real model, not a collapse."""
    from ml.prediction_health import check_probabilities

    p = np.clip(np.random.default_rng(3).normal(0.58, 0.12, 756), 0.01, 0.99)
    health = check_probabilities(p)
    assert health.healthy, health.findings


def test_the_threshold_is_a_parameter_not_a_law():
    from ml.prediction_health import check_probabilities

    # Centred at 0.5 with wide spread: ~50% up, so it passes by default. A guard
    # that fired on this would be firing on a working model.
    rng = np.random.default_rng(4)
    p = np.clip(rng.normal(0.50, 0.18, 500), 0.01, 0.99)
    assert check_probabilities(p).healthy

    # Narrowing the spread about the same centre drives ~97% of the vector above
    # 0.5 — no longer a distribution over classes — and a 0.70 limit catches it.
    collapsed = np.clip(rng.normal(0.60, 0.05, 500), 0.01, 0.99)
    assert not check_probabilities(collapsed, max_single_class_share=0.70).healthy


# ---- the calibration-fold check -------------------------------------------


def test_a_fold_floored_at_the_decision_boundary_is_caught():
    """The exact defect: one fold whose isotonic curve never drops below 0.5."""
    from types import SimpleNamespace

    from ml.prediction_health import check_calibration_folds

    def fold(floor):
        cal = SimpleNamespace(y_thresholds_=np.array([floor, floor + 0.1, floor + 0.2]))
        return SimpleNamespace(calibrators=[cal])

    fitted = SimpleNamespace(calibrated_classifiers_=[fold(0.0), fold(0.5), fold(0.0)])
    health = check_calibration_folds(fitted)

    assert not health.healthy
    assert any("floor 0.500" in f and "never predict" in f for f in health.findings), health.findings


def test_healthy_folds_pass():
    from types import SimpleNamespace

    from ml.prediction_health import check_calibration_folds

    def fold(floor):
        cal = SimpleNamespace(y_thresholds_=np.array([floor, floor + 0.3, floor + 0.6]))
        return SimpleNamespace(calibrators=[cal])

    fitted = SimpleNamespace(calibrated_classifiers_=[fold(0.02), fold(0.05), fold(0.01)])
    assert check_calibration_folds(fitted).healthy


def test_a_fitted_object_without_folds_says_the_check_did_not_run():
    """Absence must not read as a pass — the same rule as everywhere else here."""
    from types import SimpleNamespace

    from ml.prediction_health import check_calibration_folds

    health = check_calibration_folds(SimpleNamespace())
    assert not health.healthy
    assert "did not run" in health.findings[0]


def test_it_finds_the_calibrator_inside_a_sklearn_pipeline():
    from types import SimpleNamespace

    from ml.prediction_health import check_calibration_folds

    cal = SimpleNamespace(y_thresholds_=np.array([0.5, 0.6]))
    fitted = SimpleNamespace(
        named_steps={
            "scaler": object(),
            "model": SimpleNamespace(calibrated_classifiers_=[SimpleNamespace(calibrators=[cal])]),
        }
    )
    assert not check_calibration_folds(fitted).healthy


# ---- the raising variant ---------------------------------------------------


def test_assert_usable_raises_with_the_measurement_in_the_message():
    from ml.prediction_health import assert_usable

    with pytest.raises(ValueError) as caught:
        assert_usable(np.full(600, 0.7), context="train_advanced")
    assert "train_advanced" in str(caught.value)
    assert "DEGENERATE" in str(caught.value)


def test_assert_usable_returns_the_measurement_for_a_good_model():
    from ml.prediction_health import assert_usable

    p = np.clip(np.random.default_rng(5).normal(0.5, 0.15, 600), 0.01, 0.99)
    assert assert_usable(p).healthy
