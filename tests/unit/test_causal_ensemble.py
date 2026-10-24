from __future__ import annotations

from datetime import datetime, timedelta, timezone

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
        rows.append({
            "symbol": "XAU_USD",
            "as_of": as_of,
            "label": int(i % 2 == 0),
            "supervised_probability": p,
            "rl_probability": 0.5,
            "nlp_probability": 0.5,
        })
    report = fit_causal_weights(
        rows,
        symbol="XAU_USD",
        fit_end=start + timedelta(days=40),
        validation_end=start + timedelta(days=80),
    )
    assert report["contract"] == "causal-v1"
    assert report["fit_samples"] == 40
    assert report["validation_samples"] == 40
    assert sum(report["weights"].values()) == pytest.approx(1.0)
