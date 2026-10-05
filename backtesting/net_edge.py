# HOPEFX-AI-TRADING
# Licensed under GNU AGPL-3.0
"""Fail-closed net-edge evidence assessment.

The evaluator never treats missing evidence as zero or as a pass.  It compares
candidate-strategy evidence under one policy and refuses certification when
cost, drawdown, walk-forward, stress, or execution-error evidence is missing.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import isfinite
from typing import Sequence


class Verdict(str, Enum):
    PASS = "PASS"
    WATCH = "WATCH"
    FAIL = "FAIL"
    NOT_CERTIFIABLE = "NOT_CERTIFIABLE"


@dataclass(frozen=True)
class EdgeRun:
    label: str
    net_return_pct: float
    trades: int
    expectancy: float
    profit_factor: float
    sharpe: float
    max_drawdown_pct: float
    ruin_probability: float
    cost_multiplier: float = 1.0
    cost_attribution_complete: bool = False
    mark_to_market_drawdown: bool = False
    lookahead_protected: bool = False
    strategy_errors: tuple[str, ...] = ()

    def finite(self) -> bool:
        return all(
            isfinite(value)
            for value in (
                self.net_return_pct,
                float(self.trades),
                self.expectancy,
                self.profit_factor,
                self.sharpe,
                self.max_drawdown_pct,
                self.ruin_probability,
                self.cost_multiplier,
            )
        )


@dataclass(frozen=True)
class NetEdgePolicy:
    min_oos_trades: int = 30
    min_positive_fold_fraction: float = 0.60
    min_profit_factor: float = 1.05
    max_drawdown_pct: float = 20.0
    max_ruin_probability: float = 0.05
    required_cost_multipliers: tuple[float, ...] = (1.0, 2.0, 3.0)
    required_stress_labels: tuple[str, ...] = (
        "covid_crash_2020",
        "gold_flash_crash_2021",
        "fed_rate_shock_2022",
        "ukraine_gold_spike_2022",
        "svb_banking_crisis_2023",
        "normal_2019",
    )


@dataclass(frozen=True)
class NetEdgeReport:
    strategy: str
    verdict: Verdict
    reasons: tuple[str, ...]

    @property
    def certifiable(self) -> bool:
        return self.verdict is Verdict.PASS


class NetEdgeEvaluator:
    def __init__(self, policy: NetEdgePolicy | None = None) -> None:
        self.policy = policy or NetEdgePolicy()

    def evaluate(
        self,
        strategy: str,
        *,
        oos: EdgeRun | None,
        walk_forward: Sequence[EdgeRun],
        stress: Sequence[EdgeRun],
        cost_stress: Sequence[EdgeRun],
    ) -> NetEdgeReport:
        reasons: list[str] = []
        runs = ([oos] if oos else []) + list(walk_forward) + list(stress) + list(cost_stress)

        if oos is None:
            reasons.append("missing_oos_result")
        if any(not run.finite() for run in runs):
            reasons.append("non_finite_metric")
        if any(run.strategy_errors for run in runs):
            reasons.append("strategy_errors_present")
        if any(not run.cost_attribution_complete for run in runs):
            reasons.append("incomplete_cost_attribution")
        if any(not run.mark_to_market_drawdown for run in runs):
            reasons.append("drawdown_not_mark_to_market")
        if any(not run.lookahead_protected for run in runs):
            reasons.append("lookahead_protection_unproven")

        if oos is not None:
            if oos.trades < self.policy.min_oos_trades:
                reasons.append("insufficient_oos_trades")
            if oos.expectancy <= 0 or oos.net_return_pct <= 0:
                reasons.append("non_positive_oos_edge")
            if oos.profit_factor < self.policy.min_profit_factor:
                reasons.append("oos_profit_factor_below_policy")
            if oos.max_drawdown_pct > self.policy.max_drawdown_pct:
                reasons.append("oos_drawdown_above_policy")
            if oos.ruin_probability > self.policy.max_ruin_probability:
                reasons.append("oos_ruin_probability_above_policy")

        if not walk_forward:
            reasons.append("missing_walk_forward_folds")
        else:
            positive = sum(run.expectancy > 0 and run.net_return_pct > 0 for run in walk_forward)
            if positive / len(walk_forward) < self.policy.min_positive_fold_fraction:
                reasons.append("walk_forward_consistency_below_policy")

        stress_labels = {run.label for run in stress}
        missing_stress = [label for label in self.policy.required_stress_labels if label not in stress_labels]
        if missing_stress:
            reasons.append("missing_stress_scenarios")
        elif any(run.max_drawdown_pct > self.policy.max_drawdown_pct for run in stress):
            reasons.append("stress_drawdown_above_policy")

        cost_multipliers = {round(run.cost_multiplier, 8) for run in cost_stress}
        if any(round(value, 8) not in cost_multipliers for value in self.policy.required_cost_multipliers):
            reasons.append("missing_cost_stress")
        elif any(run.expectancy <= 0 for run in cost_stress):
            reasons.append("cost_stress_expectancy_not_positive")

        if not reasons:
            verdict = Verdict.PASS
        elif any(
            reason.startswith(("missing_", "incomplete_", "drawdown_not_", "lookahead_", "strategy_errors", "non_finite", "insufficient_"))
            for reason in reasons
        ):
            verdict = Verdict.NOT_CERTIFIABLE
        elif runs and all(run.expectancy <= 0 or run.net_return_pct <= 0 for run in runs):
            verdict = Verdict.FAIL
        else:
            verdict = Verdict.WATCH

        return NetEdgeReport(strategy=strategy, verdict=verdict, reasons=tuple(reasons))
