"""Tests for ai.causal: graph checks, ATE estimators with a known true effect, refuters."""

from __future__ import annotations

import numpy as np
import pytest

from ai.causal import (
    AdjustmentRefused,
    CausalGraph,
    GraphCycleError,
    e_value,
    estimate_ate_ipw,
    estimate_ate_regression,
    naive_difference,
    refute_data_subset,
    refute_placebo_treatment,
    refute_random_common_cause,
)
from ai.causal.estimate import make_ipw_estimator, regression_estimator

TRUE_ATE = 2.0


def confounded_data(n: int = 4000, seed: int = 7) -> dict[str, np.ndarray]:
    """Z confounds T and Y; M is a mediator-free collider-like descendant of T."""
    rng = np.random.default_rng(seed)
    z = rng.standard_normal(n)
    t = (rng.random(n) < 1 / (1 + np.exp(-1.5 * z))).astype(float)
    y = TRUE_ATE * t + 3.0 * z + rng.standard_normal(n)
    post = t + y + rng.standard_normal(n)  # descendant of T (and Y)
    return {"Z": z, "T": t, "Y": y, "POST": post}


def graph() -> CausalGraph:
    return CausalGraph([("Z", "T"), ("Z", "Y"), ("T", "Y"), ("T", "POST"), ("Y", "POST")])


def test_cycle_refused() -> None:
    with pytest.raises(GraphCycleError):
        CausalGraph([("A", "B"), ("B", "C"), ("C", "A")])
    g = CausalGraph([("A", "B")])
    with pytest.raises(GraphCycleError):
        g.add_edge("B", "A")
    with pytest.raises(GraphCycleError):
        g.add_edge("A", "A")


def test_d_separation() -> None:
    chain = CausalGraph([("A", "B"), ("B", "C")])
    assert not chain.d_separated({"A"}, {"C"})
    assert chain.d_separated({"A"}, {"C"}, {"B"})
    collider = CausalGraph([("A", "C"), ("B", "C"), ("C", "D")])
    assert collider.d_separated({"A"}, {"B"})
    assert not collider.d_separated({"A"}, {"B"}, {"C"})
    assert not collider.d_separated({"A"}, {"B"}, {"D"})


def test_backdoor_valid_and_refusals() -> None:
    g = graph()
    ok = g.check_backdoor("T", "Y", {"Z"})
    assert ok.valid and ok.adjustment_set == frozenset({"Z"})
    empty = g.check_backdoor("T", "Y", set())
    assert not empty.valid and "open" in empty.reason
    desc = g.check_backdoor("T", "Y", {"Z", "POST"})
    assert not desc.valid and "descendant" in desc.reason
    found = g.find_adjustment_set("T", "Y")
    assert found.valid and found.adjustment_set == frozenset({"Z"})


def test_regression_recovers_known_effect_and_states_assumptions() -> None:
    data = confounded_data()
    est = estimate_ate_regression(data, "T", "Y", ["Z"], graph=graph(), n_boot=100, seed=1)
    assert abs(est.value - TRUE_ATE) < 0.15
    assert est.ci is not None and est.ci[0] < TRUE_ATE < est.ci[1]
    assert est.label == "estimate"
    assert est.adjustment_set == ("Z",)
    assert any("DAG" in a for a in est.assumptions)
    assert "not a fact" in est.summary()


def test_confounded_naive_biased_adjustment_recovers() -> None:
    data = confounded_data()
    naive = naive_difference(data, "T", "Y")
    assert abs(naive - TRUE_ATE) > 1.0  # confounding bias
    ipw = estimate_ate_ipw(data, "T", "Y", ["Z"], graph=graph(), n_boot=50, seed=2)
    assert abs(ipw.value - TRUE_ATE) < 0.3
    assert "trimmed" in ipw.diagnostics


def test_invalid_adjustment_set_refused() -> None:
    data = confounded_data()
    with pytest.raises(AdjustmentRefused):
        estimate_ate_regression(data, "T", "Y", [], graph=graph(), n_boot=0)
    with pytest.raises(AdjustmentRefused):
        estimate_ate_ipw(data, "T", "Y", ["Z", "POST"], graph=graph(), n_boot=0)


def test_without_graph_assumption_is_flagged() -> None:
    est = estimate_ate_regression(confounded_data(), "T", "Y", ["Z"], n_boot=0)
    assert est.ci is None
    assert any("NOT checked" in a for a in est.assumptions)


def test_refuters() -> None:
    data = confounded_data()
    placebo = refute_placebo_treatment(data, "T", "Y", ["Z"], regression_estimator, seed=3)
    assert abs(placebo.refuted) < 0.15 and placebo.stable
    rcc = refute_random_common_cause(data, "T", "Y", ["Z"], regression_estimator, seed=4)
    assert rcc.stable
    sub = refute_data_subset(data, "T", "Y", ["Z"], make_ipw_estimator(), seed=5)
    assert sub.stable and sub.label == "estimate"


def test_e_value() -> None:
    assert e_value(1.0, risk_ratio=True) == pytest.approx(1.0)
    assert e_value(2.0, risk_ratio=True) == pytest.approx(2 + np.sqrt(2))
    assert e_value(0.5, risk_ratio=True) == pytest.approx(2 + np.sqrt(2))
    assert e_value(1.0, outcome_sd=2.0) > 1.0
    with pytest.raises(ValueError):
        e_value(1.0)


def test_naive_difference_refuses_when_a_group_is_empty() -> None:
    """An empty arm used to return NaN (mean of nothing) instead of refusing."""
    data = {"T": np.ones(10), "Y": np.arange(10.0)}
    with pytest.raises(ValueError, match="treated and a control"):
        naive_difference(data, "T", "Y")
    with pytest.raises(ValueError, match="treated and a control"):
        naive_difference({"T": np.zeros(10), "Y": np.arange(10.0)}, "T", "Y")
