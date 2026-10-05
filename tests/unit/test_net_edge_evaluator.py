# HOPEFX-AI-TRADING
# Licensed under GNU AGPL-3.0
from __future__ import annotations

from backtesting.net_edge import EdgeRun, NetEdgeEvaluator, Verdict


def _run(label: str, *, cost_multiplier: float = 1.0, **overrides) -> EdgeRun:
    values = {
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
    costs = [_run("cost_1x", cost_multiplier=1.0), _run("cost_2x", cost_multiplier=2.0), _run("cost_3x", cost_multiplier=3.0)]
    return oos, folds, stress, costs


def test_complete_positive_evidence_can_pass():
    oos, folds, stress, costs = _complete_packet()
    report = NetEdgeEvaluator().evaluate(
        "candidate",
        oos=oos,
        walk_forward=folds,
        stress=stress,
        cost_stress=costs,
    )
    assert report.verdict is Verdict.PASS
    assert report.certifiable is True
    assert report.reasons == ()


def test_missing_cost_attribution_is_not_certifiable():
    oos, folds, stress, costs = _complete_packet()
    oos = _run("oos", cost_attribution_complete=False)
    report = NetEdgeEvaluator().evaluate(
        "candidate",
        oos=oos,
        walk_forward=folds,
        stress=stress,
        cost_stress=costs,
    )
    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "incomplete_cost_attribution" in report.reasons


def test_strategy_errors_are_not_flat_success():
    oos, folds, stress, costs = _complete_packet()
    folds[0] = _run("wf_1", strategy_errors=("ValueError: broken signal",))
    report = NetEdgeEvaluator().evaluate(
        "candidate",
        oos=oos,
        walk_forward=folds,
        stress=stress,
        cost_stress=costs,
    )
    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "strategy_errors_present" in report.reasons


def test_missing_stress_scenario_is_not_certifiable():
    oos, folds, stress, costs = _complete_packet()
    report = NetEdgeEvaluator().evaluate(
        "candidate",
        oos=oos,
        walk_forward=folds,
        stress=stress[:-1],
        cost_stress=costs,
    )
    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "missing_stress_scenarios" in report.reasons


def test_missing_three_x_cost_stress_is_not_certifiable():
    oos, folds, stress, costs = _complete_packet()
    report = NetEdgeEvaluator().evaluate(
        "candidate",
        oos=oos,
        walk_forward=folds,
        stress=stress,
        cost_stress=costs[:-1],
    )
    assert report.verdict is Verdict.NOT_CERTIFIABLE
    assert "missing_cost_stress" in report.reasons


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
