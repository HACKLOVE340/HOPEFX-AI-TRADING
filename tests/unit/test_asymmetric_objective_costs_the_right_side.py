# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The directional loss must penalise the mistake the costs name, per symbol.

An asymmetric objective is easy to write backwards. If `false_long` is the cost
of saying UP and being wrong, then a *down* row must carry that weight; swapping
the two turns the whole module into a machine for making the expensive mistake
more likely, and every number it reports still looks plausible — a shifted
prediction mix is exactly what the correct version produces too.

So the tests here do two jobs: pin the arithmetic (threshold, gradient, weights)
and pin the direction, by constructing data where one mistake is unambiguously
more expensive and checking the model leans the other way.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ml.asymmetric_objective import (
    MAX_ASYMMETRY,
    MIN_ASYMMETRY,
    DirectionalCosts,
    asymmetric_objective,
    cost_profiles,
    costs_for,
    decide,
    expected_cost,
    measure_costs,
    sample_weights,
    summarise,
)


# ── the rule ────────────────────────────────────────────────────────────────


def test_equal_costs_put_the_threshold_at_a_half():
    assert DirectionalCosts().threshold == pytest.approx(0.5)


def test_a_dearer_false_long_raises_the_bar_for_going_long():
    """Costing a bad long more means the model must be surer before it buys."""
    costs = DirectionalCosts(false_long=3.0, false_short=1.0)
    assert costs.threshold == pytest.approx(0.75)
    assert decide([0.70, 0.76], costs).tolist() == [0, 1]


def test_a_dearer_false_short_lowers_the_bar_for_going_long():
    costs = DirectionalCosts(false_long=1.0, false_short=3.0)
    assert costs.threshold == pytest.approx(0.25)
    assert decide([0.24, 0.26], costs).tolist() == [0, 1]


def test_a_cost_of_zero_or_less_is_refused():
    for bad in (0.0, -1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            DirectionalCosts(false_long=bad)


# ── the gradient, and which row it is attached to ───────────────────────────


class _DMatrix:
    """The one method the objective uses, so the test need not build an xgboost one."""

    def __init__(self, labels):
        self._labels = np.asarray(labels, dtype=float)

    def get_label(self):
        return self._labels


def test_the_dearer_mistake_carries_the_larger_gradient():
    """`false_long` is the cost of saying UP and being wrong: down rows pay it."""
    costs = DirectionalCosts(false_long=2.0, false_short=1.0)
    objective = asymmetric_objective(costs)
    dtrain = _DMatrix([0.0, 1.0])  # one down row, one up row
    margin = np.array([1.2, 1.2])  # both confidently "up"
    grad, hess = objective(margin, dtrain)
    assert grad.shape == hess.shape == (2,)
    # Row 0 is a down move the model called up: the false long, and the dearer one.
    assert grad[0] > grad[1] * 1.9
    assert hess[0] == pytest.approx(hess[1] * 2.0)


def test_a_saturated_margin_keeps_a_hessian_large_enough_to_split_on():
    costs = DirectionalCosts(false_long=1.0, false_short=1.0)
    grad, hess = asymmetric_objective(costs)(np.array([40.0, -40.0]), _DMatrix([0.0, 1.0]))
    assert np.all(hess >= 1e-6)
    assert np.all(np.isfinite(grad))


def test_the_objective_names_the_symbol_it_costs():
    assert "XAUUSD" in (asymmetric_objective(DirectionalCosts(symbol="XAUUSD")).__doc__ or "")


# ── the weights a linear learner uses ───────────────────────────────────────


def test_up_rows_carry_the_false_short_cost():
    costs = DirectionalCosts(false_long=1.0, false_short=2.0)
    weights = sample_weights([1, 0, 1, 0], costs)
    assert weights[0] == pytest.approx(weights[2])
    assert weights[0] > weights[1]


def test_weights_are_normalised_so_regularisation_keeps_its_meaning():
    """A 2x cost ratio must not silently halve the effective C."""
    for costs in (DirectionalCosts(), DirectionalCosts(false_long=2.0), DirectionalCosts(false_short=2.5)):
        assert float(np.mean(sample_weights([0, 1, 0, 1], costs))) == pytest.approx(1.0)


# ── the measurement ─────────────────────────────────────────────────────────


def test_costs_are_measured_from_the_returns_that_were_actually_realised():
    """Down moves twice as large as up moves → a false long costs twice as much."""
    returns = pd.Series([0.01, -0.02] * 50)
    costs = measure_costs(returns, symbol="ETHUSD")
    assert costs.false_long == pytest.approx(2.0, rel=1e-6)
    assert costs.false_short == pytest.approx(1.0)
    assert costs.threshold == pytest.approx(2 / 3)
    assert "ETHUSD" == costs.symbol


def test_the_measurement_is_clamped_so_one_observation_cannot_become_policy():
    returns = pd.Series([0.0001] + [-0.05] * 40)
    costs = measure_costs(returns)
    assert costs.false_long == pytest.approx(MAX_ASYMMETRY)
    assert MIN_ASYMMETRY <= costs.false_long <= MAX_ASYMMETRY


def test_a_one_directional_series_says_so_instead_of_inventing_the_other_side():
    costs = measure_costs(pd.Series([0.01, 0.02, 0.03]))
    assert "symmetric fallback" in costs.rationale
    assert costs.threshold == pytest.approx(0.5)


def test_an_empty_series_is_symmetric_and_says_why():
    costs = measure_costs(pd.Series([], dtype=float))
    assert costs.threshold == pytest.approx(0.5)
    assert "no usable returns" in costs.rationale


def test_profiles_are_measured_per_symbol_not_pooled():
    """Gold and crypto do not have the same asymmetry, which is the whole point."""
    panel = pd.DataFrame(
        {
            "symbol": ["XAUUSD"] * 4 + ["ETHUSD"] * 4,
            "close": [100, 101, 100.5, 101.5, 100, 99, 98.5, 97],
        }
    )
    profiles = cost_profiles(panel)
    assert set(profiles) == {"XAUUSD", "ETHUSD"}
    assert profiles["ETHUSD"].false_long > profiles["XAUUSD"].false_long


def test_an_unmeasured_symbol_falls_back_and_names_itself():
    costs = costs_for({}, "BTCUSD")
    assert costs.threshold == pytest.approx(0.5)
    assert "no measured profile" in costs.rationale


# ── the score that a trader actually pays ───────────────────────────────────


def test_expected_cost_counts_each_mistake_at_its_own_price():
    costs = DirectionalCosts(false_long=2.0, false_short=1.0)
    prob = np.array([0.9, 0.9])  # both decided UP under a 2/3 threshold
    labels = np.array([1.0, 0.0])  # one right, one wrong long
    assert expected_cost(prob, labels, costs) == pytest.approx(2.0 / 2.0)


def test_the_cost_rule_can_beat_the_half_threshold_on_accuracy():
    """The reason the threshold is part of the design and not an afterthought."""
    costs = DirectionalCosts(false_long=1.5, false_short=1.0)  # threshold 0.6
    prob = np.array([0.55, 0.55, 0.55, 0.55])
    labels = np.array([0.0, 0.0, 0.0, 1.0])
    at_half = float(((prob >= 0.5) == labels).mean())
    costed = summarise(prob, labels, costs)
    assert at_half == 0.25  # three wrong longs
    assert costed["accuracy"] == 0.75  # the same probabilities, decided at 0.6
    assert costed["threshold"] == pytest.approx(0.6)
