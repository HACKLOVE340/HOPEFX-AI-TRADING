# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import pytest

from backtesting.net_edge import EdgeRun, NetEdgeEvaluator, NetEdgePolicy, Verdict


def _run(label: str, *, cost_multiplier: float = 1.0, **overrides: Any) -> EdgeRun:
    values: dict[str, Any] = {
        "net_return_pct": 8.0,
        "trades": 80,
        "expectancy": 25.0,
        "profit_factor": 1.35,
        "sharpe": 1.1,
        "max_drawdown_pct": 8.0,
        "ruin_probability": 0.0,
        "cost_multiplier": cost_multiplier,
        "cost_attribution_complete": True,
        "mark_to_market_drawdown": True,
        "lookahead_protected": True,
        "strategy_errors": (),
    }
    values.update(overrides)
    return EdgeRun(label=label, **values)


def _complete_packet():
    oos = _run("oos")
    folds = [_run("wf_1"), _run("wf_2"), _run("wf_3")]
    stress = [
        _run("covid_crash_2020"),
        _run("gold_flash_crash_2021"),
        _run("fed_rate_shock_2022"),
        _run("ukraine_gold_spike_2022"),
        _run("svb_banking_crisis_2023"),
        _run("normal_2019"),
    ]
    costs = [
        _run("cost_1x", cost_multiplier=1.0),
        _run("cost_2x", cost_multiplier=2.0),
        _run("cost_3x", cost_multiplier=3.0),
    ]
    return oos, folds, stress, costs


def _evaluate(*, strategy: str = "candidate", oos=None, folds=None, stress=None, costs=None):
    base_oos, base_folds, base_stress, base_costs = _complete_packet()
    return NetEdgeEvaluator().evaluate(
        strategy,
        oos=base_oos if oos is None else oos,
        walk_forward=base_folds if folds is None else folds,
        stress=base_stress if stress is None else stress,
        cost_stress=base_costs if costs is None else costs,
    )


def test_complete_positive_evidence_can_pass():
    report = _evaluate()
    assert report.verdict is Verdict.PASS
    assert report.certifiable is True
    assert report.reasons == ()


def test_missing_cost_attribution_is_not_certifiable():
    report = _evaluate(oos=_run("oos", cost_attribution_complete=False))
    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "incomplete_cost_attribution" in report.reasons


def test_mark_to_market_drawdown_is_required():
    report = _evaluate(oos=_run("oos", mark_to_market_drawdown=False))
    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "drawdown_not_mark_to_market" in report.reasons


def test_lookahead_protection_is_required():
    report = _evaluate(oos=_run("oos", lookahead_protected=False))
    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "lookahead_protection_unproven" in report.reasons


def test_strategy_errors_are_not_flat_success():
    _, folds, _, _ = _complete_packet()
    folds[0] = _run("wf_1", strategy_errors=("ValueError: broken signal",))
    report = _evaluate(folds=folds)
    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "strategy_errors_present" in report.reasons


def test_missing_stress_scenario_is_not_certifiable():
    _, _, stress, _ = _complete_packet()
    report = _evaluate(stress=stress[:-1])
    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "missing_stress_scenarios" in report.reasons


def test_losing_stress_regime_cannot_pass_on_drawdown_alone():
    _, _, stress, _ = _complete_packet()
    stress[0] = _run("covid_crash_2020", net_return_pct=-1.0, expectancy=-1.0)
    report = _evaluate(stress=stress)
    assert report.verdict is Verdict.WATCH
    assert "stress_edge_not_positive" in report.reasons


def test_stress_drawdown_and_ruin_are_both_enforced():
    _, _, stress, _ = _complete_packet()
    stress[0] = _run("covid_crash_2020", max_drawdown_pct=25.0, ruin_probability=0.10)
    report = _evaluate(stress=stress)
    assert "stress_drawdown_above_policy" in report.reasons
    assert "stress_ruin_probability_above_policy" in report.reasons


def test_missing_three_x_cost_stress_is_not_certifiable():
    _, _, _, costs = _complete_packet()
    report = _evaluate(costs=costs[:-1])
    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "missing_cost_stress" in report.reasons


def test_cost_stress_requires_positive_expectancy_and_net_return():
    _, _, _, costs = _complete_packet()
    costs[-1] = _run("cost_3x", cost_multiplier=3.0, net_return_pct=-0.1, expectancy=1.0)
    report = _evaluate(costs=costs)
    assert report.verdict is Verdict.WATCH
    assert "cost_stress_edge_not_positive" in report.reasons


def test_cost_stress_profit_factor_drawdown_and_ruin_are_enforced():
    _, _, _, costs = _complete_packet()
    costs[-1] = _run(
        "cost_3x",
        cost_multiplier=3.0,
        profit_factor=1.0,
        max_drawdown_pct=21.0,
        ruin_probability=0.06,
    )
    report = _evaluate(costs=costs)
    assert "cost_stress_profit_factor_below_policy" in report.reasons
    assert "cost_stress_drawdown_above_policy" in report.reasons
    assert "cost_stress_ruin_probability_above_policy" in report.reasons


def test_insufficient_oos_trades_are_not_certifiable():
    report = _evaluate(oos=_run("oos", trades=29))
    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "insufficient_oos_trades" in report.reasons


def test_walk_forward_requires_consistent_positive_folds():
    folds = [
        _run("wf_1", net_return_pct=-1.0, expectancy=-1.0),
        _run("wf_2", net_return_pct=-1.0, expectancy=-1.0),
        _run("wf_3"),
    ]
    report = _evaluate(folds=folds)
    assert report.verdict is Verdict.WATCH
    assert "walk_forward_consistency_below_policy" in report.reasons


def test_non_finite_metrics_are_not_certifiable():
    report = _evaluate(oos=_run("oos", sharpe=math.nan))
    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "non_finite_metric" in report.reasons


def test_invalid_domain_values_are_not_certifiable():
    report = _evaluate(oos=_run("oos", trades=-1, max_drawdown_pct=-1.0, ruin_probability=1.1))
    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "negative_trade_count" in report.reasons
    assert "negative_drawdown" in report.reasons
    assert "invalid_ruin_probability" in report.reasons


def test_missing_strategy_identity_is_not_certifiable():
    report = _evaluate(strategy="   ")
    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "missing_strategy_identity" in report.reasons


def test_negative_all_run_edge_fails():
    negative = {
        "net_return_pct": -5.0,
        "expectancy": -10.0,
        "profit_factor": 0.7,
    }
    oos, folds, stress, costs = _complete_packet()
    oos = _run("oos", **negative)
    folds = [_run(f"wf_{i}", **negative) for i in range(3)]
    stress = [_run(run.label, **negative) for run in stress]
    costs = [_run(run.label, cost_multiplier=run.cost_multiplier, **negative) for run in costs]
    report = NetEdgeEvaluator().evaluate(
        "candidate",
        oos=oos,
        walk_forward=folds,
        stress=stress,
        cost_stress=costs,
    )
    assert report.verdict is Verdict.FAIL


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_oos_trades": 0},
        {"min_positive_fold_fraction": 0.0},
        {"min_positive_fold_fraction": 1.1},
        {"min_profit_factor": 0.0},
        {"max_drawdown_pct": 0.0},
        {"max_ruin_probability": -0.1},
        {"max_ruin_probability": 1.1},
        {"required_cost_multipliers": ()},
        {"required_cost_multipliers": (1.0, 1.0)},
        {"required_stress_labels": ()},
        {"required_stress_labels": ("same", "same")},
    ],
)
def test_invalid_policy_is_rejected(kwargs):
    with pytest.raises(ValueError):
        NetEdgePolicy(**kwargs)


def _backtest_result(**overrides):
    metrics = {
        "avg_trade_pnl": 25.0,
        "cost_multiplier": 1.0,
        "cost_attribution_complete": True,
        "mark_to_market_drawdown": True,
        "lookahead_protection": "point_in_time+guard",
        "strategy_error_count": 0,
    }
    values = {
        "total_return": 0.08,
        "total_trades": 80,
        "profit_factor": 1.35,
        "sharpe_ratio": 1.1,
        "max_drawdown": 0.08,
        "mc_ruin_probability": 0.0,
        "metrics": metrics,
    }
    metric_overrides = overrides.pop("metrics", {})
    metrics.update(metric_overrides)
    values.update(overrides)
    return SimpleNamespace(**values)


def test_edge_run_from_backtest_result_uses_canonical_engine_evidence():
    result = _backtest_result()
    run = EdgeRun.from_backtest_result("oos", result)

    assert run.net_return_pct == pytest.approx(8.0)
    assert run.max_drawdown_pct == pytest.approx(8.0)
    assert run.expectancy == pytest.approx(25.0)
    assert run.cost_attribution_complete is True
    assert run.mark_to_market_drawdown is True
    assert run.lookahead_protected is True
    assert run.strategy_errors == ()


def test_edge_run_from_backtest_result_refuses_missing_engine_evidence():
    result = _backtest_result(
        metrics={
            "cost_attribution_complete": False,
            "mark_to_market_drawdown": False,
            "lookahead_protection": "not_run",
            "strategy_error_count": 2,
        }
    )
    run = EdgeRun.from_backtest_result("oos", result)

    assert run.cost_attribution_complete is False
    assert run.mark_to_market_drawdown is False
    assert run.lookahead_protected is False
    assert len(run.strategy_errors) == 2


def test_evaluate_backtest_results_uses_embedded_cost_multipliers():
    oos = _backtest_result()
    folds = [_backtest_result(), _backtest_result(), _backtest_result()]
    stress = [
        ("covid_crash_2020", _backtest_result()),
        ("gold_flash_crash_2021", _backtest_result()),
        ("fed_rate_shock_2022", _backtest_result()),
        ("ukraine_gold_spike_2022", _backtest_result()),
        ("svb_banking_crisis_2023", _backtest_result()),
        ("normal_2019", _backtest_result()),
    ]
    costs = [
        _backtest_result(metrics={"cost_multiplier": 1.0}),
        _backtest_result(metrics={"cost_multiplier": 2.0}),
        _backtest_result(metrics={"cost_multiplier": 3.0}),
    ]

    report = NetEdgeEvaluator().evaluate_backtest_results(
        "candidate",
        oos=oos,
        walk_forward=folds,
        stress=stress,
        cost_stress=costs,
    )

    assert report.verdict is Verdict.PASS
    assert report.certifiable is True


def test_evaluate_backtest_results_cannot_promote_engine_run_with_strategy_errors():
    bad_oos = _backtest_result(metrics={"strategy_error_count": 1})
    folds = [_backtest_result(), _backtest_result(), _backtest_result()]
    stress = [(label, _backtest_result()) for label in NetEdgePolicy().required_stress_labels]
    costs = [
        _backtest_result(metrics={"cost_multiplier": 1.0}),
        _backtest_result(metrics={"cost_multiplier": 2.0}),
        _backtest_result(metrics={"cost_multiplier": 3.0}),
    ]

    report = NetEdgeEvaluator().evaluate_backtest_results(
        "candidate",
        oos=bad_oos,
        walk_forward=folds,
        stress=stress,
        cost_stress=costs,
    )

    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "strategy_errors_present" in report.reasons
