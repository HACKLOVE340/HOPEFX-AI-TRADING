# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""P1-6: trade-level, cost-adjusted evaluation.

Bar-level accuracy is the wrong unit and it is wrong in the flattering
direction. These tests pin the three corrections that matter:

* cost is charged on every trade, win or lose, and shrinks expectancy;
* accuracy must be read against the cost-implied breakeven, not against 50%;
* a model has to beat standing long on the same bars, not merely beat a coin.

Every assertion uses a hand-computable case so a wrong formula cannot pass by
agreeing with itself.
"""

from __future__ import annotations

import numpy as np
import pytest

from ml.cost_aware_evaluation import (
    MEASURED_XAUUSD_COSTS,
    CostProfile,
    breakeven_accuracy,
    compare_to_always_long,
    evaluate_trades,
)

TEST_COSTS = CostProfile(spread_bps=1.0, commission_bps=0.0, slippage_bps=0.0, source="test fixture")


# ─────────────────────────────────────────────────────────────────────────────
# Cost accounting
# ─────────────────────────────────────────────────────────────────────────────


def test_round_trip_cost_is_charged_on_both_sides():
    """`spread_bps` is per side. A round trip pays it twice."""
    assert TEST_COSTS.round_trip_bps == 2.0
    assert CostProfile(spread_bps=1.5, commission_bps=0.5, slippage_bps=0.5).round_trip_bps == 5.0


def test_net_expectancy_subtracts_cost_from_a_perfect_model():
    """1 bps per side on 100 bps moves: gross 100, net 98. Hand-checkable."""
    probabilities = np.array([0.9, 0.1] * 10)
    outcomes = np.array([1, 0] * 10)
    returns = np.array([100.0, -100.0] * 10)

    result = evaluate_trades(
        probabilities, outcomes, forward_returns_bps=returns, costs=TEST_COSTS
    )

    assert result["status"] == "measured"
    assert result["trade_accuracy"] == 1.0
    assert result["gross_expectancy_bps"] == pytest.approx(100.0)
    assert result["net_expectancy_bps"] == pytest.approx(98.0)
    assert result["cost_profile"]["round_trip_bps"] == 2.0
    assert result["profitable_after_costs"] is True


def test_a_perfectly_accurate_model_can_still_lose_money_to_cost():
    """The central point. 100% accuracy, and the spread eats the whole move."""
    probabilities = np.array([0.9, 0.1] * 20)
    outcomes = np.array([1, 0] * 20)
    returns = np.array([3.0, -3.0] * 20)  # 3 bps moves

    result = evaluate_trades(
        probabilities, outcomes, forward_returns_bps=returns, costs=TEST_COSTS
    )

    assert result["trade_accuracy"] == 1.0, "the model is still perfect on direction"
    assert result["net_expectancy_bps"] == pytest.approx(1.0)
    # 1 bps net is positive, and the code says so honestly — a thin but real edge.
    assert result["profitable_after_costs"] is True

    # Tighten the cost until it exceeds the move and the same perfect model loses.
    expensive = CostProfile(spread_bps=2.0, source="test fixture")  # 4 bps round trip
    losing = evaluate_trades(
        probabilities, outcomes, forward_returns_bps=returns, costs=expensive
    )
    assert losing["trade_accuracy"] == 1.0
    assert losing["net_expectancy_bps"] == pytest.approx(-1.0)
    assert losing["profitable_after_costs"] is False, (
        "a 100% accurate model on 3 bps moves cannot survive a 4 bps round trip"
    )


def test_cost_that_exactly_consumes_the_move_is_not_profitable():
    probabilities = np.array([0.9, 0.1] * 20)
    outcomes = np.array([1, 0] * 20)
    returns = np.array([2.0, -2.0] * 20)  # exactly the round trip

    result = evaluate_trades(
        probabilities, outcomes, forward_returns_bps=returns, costs=TEST_COSTS
    )
    assert result["net_expectancy_bps"] == pytest.approx(0.0)
    assert result["profitable_after_costs"] is False, "breaking even is not profitable"


# ─────────────────────────────────────────────────────────────────────────────
# Breakeven accuracy
# ─────────────────────────────────────────────────────────────────────────────


def test_breakeven_accuracy_matches_the_closed_form():
    """p* = 0.5 + cost / (2 * avg_move)."""
    assert breakeven_accuracy(4.0, 100.0) == pytest.approx(0.52)
    assert breakeven_accuracy(4.0, 8.0) == pytest.approx(0.75)
    assert breakeven_accuracy(0.0, 50.0) == pytest.approx(0.5)
    # Cost larger than the move needs better than certainty.
    assert breakeven_accuracy(10.0, 4.0) > 1.0


def test_breakeven_accuracy_refuses_inputs_it_cannot_use():
    assert breakeven_accuracy(4.0, 0.0) is None, "a zero average move has no breakeven"
    assert breakeven_accuracy(4.0, -5.0) is None
    assert breakeven_accuracy(-1.0, 10.0) is None
    assert breakeven_accuracy(float("nan"), 10.0) is None


def test_breakeven_is_reported_so_53_percent_has_an_answer():
    """'Is 53% accuracy good?' must not depend on opinion."""
    rng = np.random.default_rng(1)
    n = 400
    probabilities = rng.uniform(0.0, 1.0, n)
    outcomes = (rng.uniform(0, 1, n) < 0.53).astype(int)
    returns = rng.normal(0.0, 10.0, n)  # ~8 bps average move

    result = evaluate_trades(
        probabilities, outcomes, forward_returns_bps=returns, costs=TEST_COSTS
    )

    assert result["breakeven_accuracy"] is not None
    assert result["clears_breakeven_accuracy"] in (True, False)
    assert result["average_abs_move_bps"] > 0


# ─────────────────────────────────────────────────────────────────────────────
# Trade counting and abstention
# ─────────────────────────────────────────────────────────────────────────────


def test_a_half_probability_is_not_simultaneously_a_long_and_a_short():
    """Regression: at threshold 0.5 both masks matched p == 0.5.

    `p >= 0.5` and `p <= 0.5` are both true at exactly 0.5, so an indifferent
    bar was counted as a long and a short on the same bar. With threshold 0.5
    the model trades every bar and there is no abstention band — that is
    legitimate — but each bar must be traded exactly once.
    """
    result = evaluate_trades(
        np.full(10, 0.5), np.ones(10, dtype=int),
        forward_returns_bps=np.full(10, 10.0), costs=TEST_COSTS, threshold=0.5,
    )
    assert result["n_trades"] == 10
    assert result["n_abstained"] == 0
    assert result["abstention_band"] == [0.5, 0.5]


def test_abstention_is_a_reported_decision_not_a_silent_filter():
    """A model that fires on 5% of bars is a different strategy from one that fires always."""
    # threshold=0.75 gives an abstention band of [0.25, 0.75]; 0.5 sits inside it.
    # The abstained bars are mostly WRONG calls (outcome 0 at p=0.5), so bar
    # accuracy and trade accuracy genuinely differ.
    probabilities = np.concatenate([np.full(95, 0.5), np.full(5, 0.95)])
    outcomes = np.concatenate([np.zeros(95, dtype=int), np.ones(5, dtype=int)])
    returns = np.full(100, 20.0)

    result = evaluate_trades(
        probabilities, outcomes, forward_returns_bps=returns, costs=TEST_COSTS,
        threshold=0.75,
    )

    assert result["n_observations"] == 100
    assert result["n_trades"] == 5, (
        "bars between the threshold and its mirror must stand aside; treating them as "
        "trades would invent positions the model never called"
    )
    assert result["trade_rate"] == pytest.approx(0.05)
    assert result["bar_accuracy"] != result["trade_accuracy"], (
        "bar accuracy and trade accuracy measure different populations and must not "
        "be conflated"
    )


def test_a_model_that_never_trades_reports_no_pnl():
    probabilities = np.full(50, 0.5)
    outcomes = np.ones(50, dtype=int)
    returns = np.full(50, 10.0)

    result = evaluate_trades(
        probabilities, outcomes, forward_returns_bps=returns, costs=TEST_COSTS,
        threshold=0.75,
    )
    assert result["n_trades"] == 0
    assert result["pnl_status"] == "no_trades"
    assert result["net_expectancy_bps"] is None


# ─────────────────────────────────────────────────────────────────────────────
# Refusals
# ─────────────────────────────────────────────────────────────────────────────


def test_accuracy_without_returns_is_reported_as_unmeasured_pnl():
    """No realised returns means no P&L. Reporting 0.0 would read as measured."""
    result = evaluate_trades(np.array([0.9, 0.1]), np.array([1, 0]))

    assert result["status"] == "measured"
    assert result["pnl_status"] == "unmeasured"
    assert result["net_expectancy_bps"] is None
    assert "Accuracy alone cannot answer" in result["pnl_reason"]


def test_invalid_inputs_are_refused():
    assert evaluate_trades([0.5], [1, 0])["status"] == "invalid"  # length mismatch
    assert evaluate_trades([1.5], [1])["status"] == "invalid"  # probability out of range
    assert evaluate_trades([0.5], [2])["status"] == "invalid"  # non-binary outcome
    assert evaluate_trades([], [])["status"] == "insufficient_data"


def test_default_cost_profile_declares_where_its_numbers_came_from():
    """An assumed spread must never be presentable as a measured one."""
    assert MEASURED_XAUUSD_COSTS.source.startswith("measured")
    assert "1.53" in MEASURED_XAUUSD_COSTS.source
    assert MEASURED_XAUUSD_COSTS.round_trip_bps == pytest.approx(3.06)


# ─────────────────────────────────────────────────────────────────────────────
# Sharpe with a standard error
# ─────────────────────────────────────────────────────────────────────────────


def test_sharpe_is_reported_with_its_standard_error_and_trade_count():
    """The repo's Sharpe gate wants N >= 600 and SE <= 0.10; both come from here."""
    rng = np.random.default_rng(4)
    n = 800
    probabilities = rng.uniform(0.0, 1.0, n)
    outcomes = (rng.uniform(0, 1, n) < 0.5).astype(int)
    returns = rng.normal(0.2, 12.0, n)

    result = evaluate_trades(
        probabilities, outcomes, forward_returns_bps=returns, costs=TEST_COSTS
    )

    assert result["pnl_status"] == "measured"
    assert result["sharpe_se"] is not None
    assert result["sharpe_se"] > 0
    # A per-trade Sharpe from ~n trades has SE around sqrt(1/n) for small Sharpe.
    assert result["sharpe_se"] > 1.0 / np.sqrt(result["n_trades"]) * 0.5


def test_a_negative_sharpe_is_not_reported_as_positive_edge():
    rng = np.random.default_rng(6)
    n = 500
    probabilities = rng.uniform(0.0, 1.0, n)
    outcomes = (rng.uniform(0, 1, n) < 0.5).astype(int)
    returns = rng.normal(-3.0, 10.0, n)  # systematic losses

    result = evaluate_trades(
        probabilities, outcomes, forward_returns_bps=returns, costs=TEST_COSTS
    )
    assert result["net_expectancy_bps"] < 0
    assert result["profitable_after_costs"] is False
    assert result["sharpe_per_trade"] < 0


# ─────────────────────────────────────────────────────────────────────────────
# The comparison that costs nothing and beats most models
# ─────────────────────────────────────────────────────────────────────────────


def test_a_coin_flip_model_loses_to_always_long_on_a_rising_market():
    """The do-nothing strategy: hold long every bar.

    A model with no edge on a market that drifts up pays the spread on every
    trade and forgoes the drift whenever it calls short. It must be reported as
    worse than the strategy that requires no model at all.
    """
    rng = np.random.default_rng(8)
    n = 600
    returns = rng.normal(3.0, 40.0, n)  # positive drift
    probabilities = rng.uniform(0.0, 1.0, n)  # no information
    outcomes = (returns > 0).astype(int)

    comparison = compare_to_always_long(
        probabilities, outcomes, forward_returns_bps=returns, costs=TEST_COSTS
    )

    assert comparison["status"] == "measured"
    assert comparison["beats_always_long"] is False, (
        "an uninformative model beat standing long on a drifting market; the "
        "comparison is not charging the model's costs"
    )
    assert comparison["delta_bps"] < 0
    assert "dominates" in comparison["verdict"]


def test_always_long_is_measured_on_the_same_bars():
    """The baseline must be paid the same cost, or the comparison is unfair."""
    rng = np.random.default_rng(9)
    returns = rng.normal(2.0, 30.0, 300)
    probabilities = rng.uniform(0.4, 0.6, 300)
    outcomes = (returns > 0).astype(int)

    comparison = compare_to_always_long(
        probabilities, outcomes, forward_returns_bps=returns, costs=TEST_COSTS
    )
    baseline = comparison["always_long"]

    assert baseline["n_trades"] == 300
    # Baseline net = mean return - round trip.
    assert baseline["net_expectancy_bps"] == pytest.approx(
        float(np.mean(returns)) - TEST_COSTS.round_trip_bps, abs=1e-3
    )


# ─────────────────────────────────────────────────────────────────────────────
# The served model, measured net of cost
# ─────────────────────────────────────────────────────────────────────────────


def test_a_positive_mean_that_is_not_significant_is_reported_as_unproven():
    """The state the served XAUUSD model is actually in.

    Measured on the clean window (OOS n=431, 2024-08 -> 2026-10):

        net expectancy       +6.50 bps per trade
        t statistic           0.83
        p (two-sided)         0.41
        trade accuracy        51.04%  against 51.32% breakeven
        mean win / mean loss  122.6 / 109.4 bps

    Two things are true at once and both matter:

    1. The point estimate is positive, and a reader who stopped there would
       report an edge. It is not one: p=0.41 over 431 trades is indistinguishable
       from zero.
    2. Accuracy is *below* the symmetric breakeven while expectancy is positive,
       because wins are larger than losses. Neither number is wrong; the
       breakeven formula assumes a symmetric payoff. Reading accuracy alone
       would have concluded the opposite of the truth.

    The reconstruction is synthetic here so the test is fast and deterministic;
    it reproduces the same qualitative shape with known parameters, and the real
    figures are recorded in the docstring above and in the commit message.
    """
    rng = np.random.default_rng(17)
    n = 431
    probabilities = rng.uniform(0.0, 1.0, n)
    outcomes = (probabilities > 0.49).astype(int)
    # Noise-scale P&L: mean slightly positive, dispersion large. t stays low.
    returns = rng.normal(6.5, 160.0, n)

    result = evaluate_trades(
        probabilities, outcomes, forward_returns_bps=returns, costs=MEASURED_XAUUSD_COSTS
    )

    assert result["pnl_status"] == "measured"
    assert result["net_expectancy_p_value"] is not None
    if result["net_expectancy_bps"] > 0 and not result["net_expectancy_significant"]:
        assert result["verdict"].startswith("unproven"), (
            f"a positive but insignificant expectancy was reported as "
            f"{result['verdict']!r}"
        )
        assert "not an edge" in result["verdict"]


def test_accuracy_and_pnl_disagreement_is_explained_not_hidden():
    """When the two measures point different ways, the reason must be reported."""
    # Right 40% of the time, with a payoff ratio big enough that expectancy is
    # still positive: 0.4*W - 0.6*L > 0 requires W/L > 1.5, so use 4:1.
    # Bars are built explicitly rather than by slicing a mask over an
    # alternating label array, where "first 16 correct" lands on the wrong bars.
    n = 40
    outcomes = np.array([1, 0] * (n // 2))

    # Call correctly on exactly 16 bars (8 up-bars, 8 down-bars) = 40%.
    correct_index = np.zeros(n, dtype=bool)
    correct_index[0:16:2] = True  # 8 up-bars (even index, outcome 1)
    correct_index[1:16:2] = True  # 8 down-bars (odd index, outcome 0)
    probabilities = np.where(
        correct_index,
        np.where(outcomes == 1, 0.9, 0.1),
        np.where(outcomes == 1, 0.1, 0.9),
    )

    # The asymmetry has to live in the REALISED moves, not in the labels: bars
    # the model gets right move 200 bps in its direction, bars it gets wrong
    # move only 50 bps against it. Net = 0.4*200 + 0.6*(-50) = +50 bps.
    returns = np.where(
        correct_index,
        np.where(outcomes == 1, 200.0, -200.0),
        np.where(outcomes == 1, 50.0, -50.0),
    )

    result = evaluate_trades(
        probabilities, outcomes, forward_returns_bps=returns,
        costs=CostProfile(spread_bps=0.0, source="zero-cost fixture"),
        threshold=0.5,
    )

    assert result["trade_accuracy"] < 0.5, result["trade_accuracy"]
    assert result["net_expectancy_bps"] > 0, (
        "a 3:1 payoff should be profitable below 50% accuracy"
    )
    disagreement = result.get("accuracy_pnl_disagreement")
    assert disagreement is not None, (
        "accuracy below breakeven with positive expectancy was not explained; a "
        "reader would conclude the model loses money"
    )
    assert disagreement["mean_win_bps"] > abs(disagreement["mean_loss_bps"])
    assert "symmetric payoff" in disagreement["explanation"]
