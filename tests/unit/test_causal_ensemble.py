from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from ml.causal_ensemble import ComponentForecast, blend_causal_forecasts, fit_causal_weights

UTC = timezone.utc


def _forecast(component: str, probability: float, *, as_of: datetime, decision: datetime) -> ComponentForecast:
    return ComponentForecast(
        component=component,  # type: ignore[arg-type]
        symbol="XAU_USD",
        probability_up=probability,
        as_of=as_of,
        decision_time=decision,
        horizon_end=decision + timedelta(hours=1),
        model_version=f"{component}-v1",
        feature_hash="abc123",
        calibration_score=0.9,
    )


def test_causal_ensemble_requires_supervised_and_rejects_future_data() -> None:
    decision = datetime(2026, 10, 24, 12, tzinfo=UTC)
    future = _forecast("rl", 0.9, as_of=decision + timedelta(minutes=1), decision=decision)
    result = blend_causal_forecasts([future], symbol="XAU_USD", decision_time=decision)
    assert result.abstain is True
    assert result.reason == "supervised_forecast_unusable"


def test_auxiliary_components_are_capped_and_used_only_when_causal() -> None:
    decision = datetime(2026, 10, 24, 12, tzinfo=UTC)
    forecasts = [
        _forecast("supervised", 0.7, as_of=decision - timedelta(hours=1), decision=decision),
        _forecast("rl", 0.9, as_of=decision - timedelta(minutes=5), decision=decision),
        _forecast("nlp", 0.8, as_of=decision - timedelta(minutes=5), decision=decision),
    ]
    result = blend_causal_forecasts(forecasts, symbol="XAU_USD", decision_time=decision)
    assert result.abstain is False
    assert result.used_components == ("supervised", "rl", "nlp")
    assert result.probability_up is not None
    assert result.probability_up < 0.8


def test_component_disagreement_abstains() -> None:
    decision = datetime(2026, 10, 24, 12, tzinfo=UTC)
    forecasts = [
        _forecast("supervised", 0.9, as_of=decision - timedelta(hours=1), decision=decision),
        _forecast("rl", 0.1, as_of=decision - timedelta(minutes=5), decision=decision),
        _forecast("nlp", 0.1, as_of=decision - timedelta(minutes=5), decision=decision),
    ]
    result = blend_causal_forecasts(forecasts, symbol="XAU_USD", decision_time=decision)
    assert result.abstain is True
    assert result.reason == "component_disagreement"


def test_fit_causal_weights_is_chronological() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    rows = []
    for i in range(80):
        as_of = start + timedelta(days=i)
        p = 0.8 if i % 2 == 0 else 0.2
        rows.append(
            {
                "symbol": "XAU_USD",
                "as_of": as_of,
                "label": int(i % 2 == 0),
                "supervised_probability": p,
                "rl_probability": 0.5,
                "nlp_probability": 0.5,
            }
        )
    report = fit_causal_weights(
        rows,
        symbol="XAU_USD",
        fit_end=start + timedelta(days=40),
        validation_end=start + timedelta(days=80),
    )
    assert report["contract"] == "causal-v2"
    assert report["fit_samples"] == 40
    assert report["validation_samples"] == 40
    assert sum(report["weights"].values()) == pytest.approx(1.0)


def _rows(n: int = 80, *, nlp: str = "present", rl: str = "present") -> list[dict]:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    out = []
    for i in range(n):
        row = {
            "symbol": "XAU_USD",
            "as_of": start + timedelta(days=i),
            "label": int(i % 2 == 0),
            "supervised_probability": 0.8 if i % 2 == 0 else 0.2,
            "rl_probability": 0.6 if i % 2 == 0 else 0.4,
            "nlp_probability": 0.6 if i % 2 == 0 else 0.4,
        }
        if nlp == "absent":
            del row["nlp_probability"]
        elif nlp == "half" and i % 2:
            row["nlp_available"] = False
            row["nlp_probability"] = None
        if rl == "absent":
            del row["rl_probability"]
        out.append(row)
    return out


def _fit(rows, **kwargs):
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return fit_causal_weights(
        rows,
        symbol="XAU_USD",
        fit_end=start + timedelta(days=40),
        validation_end=start + timedelta(days=80),
        **kwargs,
    )


def test_absent_nlp_column_is_excluded_not_a_crash() -> None:
    report = _fit(_rows(nlp="absent"))
    assert "nlp" not in report["included_components"]
    assert report["excluded_components"]["nlp"] == "insufficient_coverage"
    assert report["weights"]["nlp"] == 0.0
    assert sum(report["weights"].values()) == pytest.approx(1.0)


def test_declared_unavailable_wins_even_when_columns_exist() -> None:
    report = _fit(_rows(), declared_availability={"nlp": False})
    assert report["excluded_components"]["nlp"] == "declared_unavailable"
    assert report["weights"]["nlp"] == 0.0
    assert "nlp" not in report["component_coverage"]


def test_partial_nlp_is_renormalised_per_row_when_coverage_allows() -> None:
    report = _fit(_rows(nlp="half"), min_component_coverage=0.4)
    assert "nlp" in report["included_components"]
    assert report["component_coverage"]["nlp"]["fit"] == pytest.approx(0.5, abs=0.05)
    assert sum(report["weights"].values()) == pytest.approx(1.0)


def test_partial_nlp_below_coverage_is_excluded() -> None:
    report = _fit(_rows(nlp="half"), min_component_coverage=0.8)
    assert report["excluded_components"]["nlp"] == "insufficient_coverage"


def test_rows_missing_supervised_are_dropped_and_counted() -> None:
    rows = _rows()
    for row in rows[:5]:
        row["supervised_probability"] = None
    report = _fit(rows)
    assert report["rows_dropped_missing_supervised"] == 5


def test_supervised_cannot_be_declared_unavailable() -> None:
    with pytest.raises(ValueError, match="supervised"):
        _fit(_rows(), declared_availability={"supervised": False})


def test_unknown_component_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown"):
        _fit(_rows(), components=("supervised", "sentiment"))


DECISION = datetime(2026, 2, 1, tzinfo=UTC)


def _good(**overrides: Any) -> ComponentForecast:
    base: dict[str, Any] = dict(
        component="supervised",
        symbol="XAU_USD",
        probability_up=0.7,
        as_of=DECISION - timedelta(minutes=5),
        decision_time=DECISION,
        horizon_end=DECISION + timedelta(hours=1),
        model_version="m-v1",
        feature_hash="abc",
        calibration_score=0.9,
    )
    base.update(overrides)
    return ComponentForecast(**base)


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"component": "sentiment"}, "unsupported ensemble component"),
        ({"symbol": ""}, "required"),
        ({"model_version": ""}, "required"),
        ({"feature_hash": ""}, "required"),
        ({"as_of": "2026-02-01"}, "datetime values"),
        ({"as_of": datetime(2026, 2, 1)}, "timezone-aware"),
        ({"as_of": DECISION + timedelta(minutes=1)}, "after the decision"),
        ({"horizon_end": DECISION}, "horizon_end"),
        ({"probability_up": 1.2}, "probability_up"),
        ({"calibration_score": -0.1}, "calibration_score"),
        ({"quality_score": 2.0}, "quality_score"),
        ({"stale_after_seconds": 0}, "stale_after_seconds"),
    ],
)
def test_forecast_validation_refuses_each_malformed_field(overrides, message) -> None:
    with pytest.raises(ValueError, match=message):
        _good(**overrides).validate()


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"supervised_weight": 0}, "supervised_weight"),
        ({"auxiliary_weight_cap": 0.6}, "auxiliary_weight_cap"),
        ({"minimum_calibration_score": 0.4}, "minimum_calibration_score"),
        ({"minimum_confidence": 1.5}, "minimum_confidence"),
        ({"maximum_disagreement": 0.9}, "maximum_disagreement"),
    ],
)
def test_config_validation_refuses_out_of_range_values(overrides, message) -> None:
    from ml.causal_ensemble import CausalEnsembleConfig

    with pytest.raises(ValueError, match=message):
        CausalEnsembleConfig(**overrides).validate()


def test_blend_refuses_a_naive_decision_time() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        blend_causal_forecasts([_good()], symbol="XAU_USD", decision_time=datetime(2026, 2, 1))


def test_blend_excludes_invalid_mismatched_and_uncalibrated_forecasts() -> None:
    bad = _good(probability_up=5.0)  # invalid: excluded, not raised
    other_symbol = _good(symbol="EUR_USD")
    other_time = _good(decision_time=DECISION - timedelta(hours=1), as_of=DECISION - timedelta(hours=2))
    uncalibrated = _good(calibration_score=0.5)
    decision = blend_causal_forecasts(
        [bad, other_symbol, other_time, uncalibrated], symbol="XAU_USD", decision_time=DECISION
    )
    assert decision.abstain is True
    assert decision.reason == "supervised_forecast_unusable"


def test_blend_refuses_a_duplicate_component() -> None:
    decision = blend_causal_forecasts([_good(), _good()], symbol="XAU_USD", decision_time=DECISION)
    assert decision.abstain is True
    assert decision.reason == "duplicate_component"


def test_blend_abstains_when_confidence_is_below_the_floor() -> None:
    from ml.causal_ensemble import CausalEnsembleConfig

    decision = blend_causal_forecasts(
        [_good(probability_up=0.5)],
        symbol="XAU_USD",
        decision_time=DECISION,
        config=CausalEnsembleConfig(minimum_confidence=0.9),
    )
    assert decision.abstain is True
    assert decision.reason == "low_ensemble_confidence"


def test_blend_row_refuses_when_no_component_has_weight() -> None:
    from ml.causal_ensemble import _blend_row

    with pytest.raises(ValueError, match="no present component"):
        _blend_row({"supervised_probability": None}, {"supervised": 1.0})


def test_fit_refuses_naive_or_unordered_boundaries() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    with pytest.raises(ValueError, match="ordered"):
        fit_causal_weights(_rows(), symbol="XAU_USD", fit_end=start, validation_end=start)
    with pytest.raises(ValueError, match="ordered"):
        fit_causal_weights(
            _rows(), symbol="XAU_USD", fit_end=start.replace(tzinfo=None), validation_end=start + timedelta(days=1)
        )


def test_fit_refuses_unknown_declared_component_and_bad_coverage() -> None:
    with pytest.raises(ValueError, match="unknown declared"):
        _fit(_rows(), declared_availability={"sentiment": True})
    with pytest.raises(ValueError, match="min_component_coverage"):
        _fit(_rows(), min_component_coverage=0.0)


def test_fit_needs_enough_rows_on_both_sides_of_the_boundary() -> None:
    with pytest.raises(ValueError, match="at least"):
        _fit(_rows(n=20), min_rows=30)


def test_fit_with_no_auxiliary_requested_uses_supervised_only() -> None:
    report = _fit(_rows(), components=("supervised",))
    assert report["included_components"] == ["supervised"]
    assert report["excluded_components"]["nlp"] == "not_requested"
    assert report["weights"]["supervised"] == pytest.approx(1.0)
