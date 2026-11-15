"""An ensemble member with no measured history takes no weight.

Owner decision (2026-10-22): the cold-start 0.5 prior is replaced by an absent
value. A model with no performance history must not dilute or lift the
combined prediction, and must not be given a weight by _update_weights.
"""

from __future__ import annotations

import pytest

from ml.models.ensemble import EnsemblePredictor, ModelPrediction


def _predictor() -> EnsemblePredictor:
    return EnsemblePredictor(config={"use_lstm": False, "use_rf": False, "use_gb": False, "use_xgb": False})


def _mp(name: str, prediction: float, confidence: float | None, weight: float) -> ModelPrediction:
    return ModelPrediction(model_name=name, prediction=prediction, confidence=confidence, weight=weight)


def test_an_unmeasured_model_does_not_move_the_combined_prediction():
    ep = _predictor()
    measured_only = ep._combine_predictions({"rf": _mp("rf", 10.0, 0.8, 1.0)})
    with_unmeasured = ep._combine_predictions({"rf": _mp("rf", 10.0, 0.8, 1.0), "xgb": _mp("xgb", -500.0, None, 1.0)})
    assert with_unmeasured.prediction == pytest.approx(measured_only.prediction)


def test_the_ensemble_confidence_is_absent_when_no_model_has_history():
    ep = _predictor()
    result = ep._combine_predictions({"random_forest": _mp("random_forest", 10.0, None, 1.0)})
    assert result.prediction is None
    assert result.confidence is None
    # Zero volatility is a measured property of a steady ensemble; an ensemble
    # that measured nothing has no volatility reading either.
    assert result.volatility_factor is None


def test_an_ensemble_with_no_members_measures_nothing():
    """The empty case used to report 0.0 / 0.0 / 0.0 and `divergent`.

    That is a measured prediction of zero from an ensemble that never ran, plus
    a consensus word between models that were never asked. Rule 2: unmeasured is
    absent, never zero.
    """
    result = _predictor()._combine_predictions({})
    assert result.prediction is None
    assert result.confidence is None
    assert result.volatility_factor is None
    assert result.consensus == "unmeasured"
    assert result.predictions_by_model == {}


def test_ensemble_confidence_averages_only_measured_members():
    ep = _predictor()
    result = ep._combine_predictions({"rf": _mp("rf", 10.0, 0.8, 1.0), "xgb": _mp("xgb", 10.0, None, 1.0)})
    # Only rf is measured, so the mean is 0.8 whatever the unmeasured member is.
    factor = {"strong": 1.2, "moderate": 1.0, "weak": 0.8, "divergent": 0.6, "single_model": 0.9}
    assert result.confidence == pytest.approx(min(0.8 * factor[result.consensus], 1.0))


def test_update_weights_gives_an_unmeasured_model_no_weight():
    ep = _predictor()
    ep.models = {"random_forest": object(), "xgboost": object()}
    perf = ep.model_performance["random_forest"]
    perf["total"] = 10
    perf["correct"] = 7
    perf["recent_errors"] = [0.1] * 10
    ep.model_performance["xgboost"]["total"] = 0
    ep._update_weights()
    assert ep.model_weights["xgboost"] == pytest.approx(0.0)
    assert ep.model_weights["random_forest"] == pytest.approx(1.0)


_FACTOR = {"strong": 1.2, "moderate": 1.0, "weak": 0.8, "divergent": 0.6, "single_model": 0.9}


@pytest.mark.parametrize(
    ("predictions", "expected"),
    [
        ([10.0, 10.1, 9.9], "strong"),  # cv ~0.008
        ([10.0, 11.0, 9.0], "moderate"),  # cv ~0.082
        ([10.0, 12.5, 7.5], "weak"),  # cv ~0.204
        ([10.0, 20.0, 0.0], "divergent"),  # cv ~0.816
        ([5.0, -5.0], "divergent"),  # zero mean: cv is set to 1.0
    ],
)
def test_consensus_band_follows_the_coefficient_of_variation(predictions, expected):
    ep = _predictor()
    members = {f"m{i}": _mp(f"m{i}", value, 0.8, 1.0) for i, value in enumerate(predictions)}
    result = ep._combine_predictions(members)
    assert result.consensus == expected
    assert result.confidence == pytest.approx(min(0.8 * _FACTOR[expected], 1.0))


def test_a_single_measured_model_is_a_single_model_consensus():
    ep = _predictor()
    result = ep._combine_predictions({"random_forest": _mp("random_forest", 10.0, 0.8, 1.0)})
    assert result.consensus == "single_model"
    assert result.confidence == pytest.approx(0.8 * _FACTOR["single_model"])


def test_build_creates_the_tree_members_and_starts_them_unmeasured():
    ep = EnsemblePredictor(config={"use_lstm": False, "use_rf": True, "use_gb": True, "use_xgb": True})
    ep.build()
    assert {"random_forest", "gradient_boosting", "xgboost"} <= set(ep.models)
    for name in ("random_forest", "gradient_boosting", "xgboost"):
        assert ep._calculate_model_confidence(name) is None
