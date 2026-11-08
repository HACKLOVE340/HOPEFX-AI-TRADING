"""Forecast contract: labelling, look-ahead, conformal coverage, calibration, ledger."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from ai.forecast import (
    Forecast,
    ForecastError,
    OutcomeLedger,
    PredictionInterval,
    conformal_half_width,
    conformal_interval,
    evaluate_calibration,
    monte_carlo_scenario,
    normal_sampler,
    pinball_loss,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _fc(**kw):
    base = {
        "forecast_id": "f1",
        "kind": "forecast",
        "target": "XAUUSD close",
        "horizon": timedelta(days=1),
        "issued_at": T0,
        "data_cutoff": T0,
        "model_id": "m@1",
        "point": 100.0,
    }
    base.update(kw)
    return Forecast(**base)


def test_observed_and_unknown_kinds_refused():
    with pytest.raises(ForecastError, match="observed"):
        _fc(kind="observed")
    with pytest.raises(ForecastError):
        _fc(kind="fact")


@pytest.mark.parametrize("kind", ["scenario", "hypothesis"])
def test_conditional_kinds_need_assumptions(kind):
    with pytest.raises(ForecastError, match="assumptions"):
        _fc(kind=kind)
    with pytest.raises(ForecastError, match="assumptions"):
        _fc(kind=kind, assumptions=("  ",))
    assert _fc(kind=kind, assumptions=("rates flat",)).label.startswith(kind.upper())


def test_forecast_needs_point_or_interval():
    with pytest.raises(ForecastError):
        _fc(point=None)
    _fc(point=None, intervals=(PredictionInterval(0.9, 1.0, 2.0),))


def test_cutoff_after_issue_is_look_ahead():
    with pytest.raises(ForecastError, match="look-ahead"):
        _fc(data_cutoff=T0 + timedelta(seconds=1))
    _fc(data_cutoff=T0 - timedelta(hours=1))
    with pytest.raises(ForecastError, match="timezone"):
        _fc(issued_at=datetime(2026, 1, 1), data_cutoff=datetime(2026, 1, 1))


def test_interval_validation_and_immutability():
    with pytest.raises(ForecastError):
        PredictionInterval(1.0, 0, 1)
    with pytest.raises(ForecastError):
        PredictionInterval(0.9, 2, 1)
    with pytest.raises(AttributeError):
        _fc().kind = "observed"  # type: ignore[misc]


def test_conformal_rank_and_refusal():
    res = np.arange(1, 10)  # n=9, coverage .8 -> rank ceil(10*.8)=8
    assert conformal_half_width(res, 0.8) == 8.0
    assert conformal_half_width(-res, 0.8) == 8.0
    with pytest.raises(ForecastError, match="too few"):
        conformal_half_width(res, 0.95)
    iv = conformal_interval(10.0, res, 0.8)
    assert (iv.lower, iv.upper) == (2.0, 18.0)


def test_conformal_empirical_coverage_within_tolerance():
    rng = np.random.default_rng(7)
    cal = rng.standard_normal(999) * 2.0
    h = conformal_half_width(cal, 0.9)
    test = rng.standard_normal(20_000) * 2.0
    cov = float(np.mean(np.abs(test) <= h))
    assert abs(cov - 0.9) < 0.02
    rep = evaluate_calibration([PredictionInterval(0.9, -h, h)] * len(test), test)
    assert rep.empirical_coverage == pytest.approx(cov)
    assert rep.mean_width == pytest.approx(2 * h)


def test_pinball_hand_computed():
    # tau=0.9: y=10,q=8 -> 0.9*2=1.8 ; y=5,q=8 -> 0.1*3=0.3 ; mean = 1.05
    assert pinball_loss([10, 5], [8, 8], 0.9) == pytest.approx(1.05)
    # tau=0.1: y=10,q=8 -> 0.1*2=0.2 ; y=5,q=8 -> 0.9*3=2.7 ; mean = 1.45
    assert pinball_loss([10, 5], [8, 8], 0.1) == pytest.approx(1.45)
    with pytest.raises(ForecastError):
        pinball_loss([1], [1], 1.0)


def test_report_pinball_averages_both_quantiles():
    rep = evaluate_calibration([PredictionInterval(0.8, 8, 12)] * 2, [10, 14])
    # lower=8, tau .1: (.1*2 + .1*6)/2 = .4 ; upper=12, tau .9: (.1*2 + .9*2)/2 = 1.0
    assert rep.mean_pinball == pytest.approx(0.7)
    assert rep.empirical_coverage == 0.5


def test_ledger_refuses_early_double_unknown_and_non_forecast():
    led = OutcomeLedger()
    f = _fc()
    led.register(f)
    with pytest.raises(ForecastError, match="horizon ends"):
        led.resolve("f1", 101.0, resolved_at=T0 + timedelta(hours=23))
    rec = led.resolve("f1", 101.0, resolved_at=T0 + timedelta(days=1))
    assert rec.value == 101.0 and len(led.records) == 1
    with pytest.raises(ForecastError, match="already resolved"):
        led.resolve("f1", 99.0, resolved_at=T0 + timedelta(days=2))
    with pytest.raises(ForecastError, match="unknown"):
        led.resolve("nope", 1.0, resolved_at=T0 + timedelta(days=2))
    led.register(_fc(forecast_id="s1", kind="scenario", assumptions=("x",)))
    with pytest.raises(ForecastError, match="only kind='forecast'"):
        led.resolve("s1", 1.0, resolved_at=T0 + timedelta(days=2))
    with pytest.raises(ForecastError):
        led.register(f)
    assert led.resolved_pairs() == [(f, 101.0)]


def test_monte_carlo_is_simulation_seeded_and_reproducible():
    kw = {
        "forecast_id": "s",
        "target": "ret",
        "model_id": "mc@1",
        "sampler": normal_sampler(0.0, 1.0),
        "assumptions": ("iid normal",),
        "issued_at": T0,
        "data_cutoff": T0,
        "horizon": timedelta(days=5),
        "seed": 42,
        "coverages": (0.5, 0.9),
    }
    a, b = monte_carlo_scenario(**kw), monte_carlo_scenario(**kw)
    assert a.kind == "simulation" and a == b
    assert "seed=42" in a.assumptions
    iv90 = a.intervals[1]
    assert iv90.lower == pytest.approx(-1.645, abs=0.08)
    assert iv90.upper == pytest.approx(1.645, abs=0.08)
    assert monte_carlo_scenario(**{**kw, "seed": 43}) != a
    with pytest.raises(ForecastError):
        monte_carlo_scenario(**{**kw, "assumptions": ()})
    with pytest.raises(ForecastError):
        monte_carlo_scenario(**{**kw, "sampler": lambda rng, n: np.full(n, np.nan)})
