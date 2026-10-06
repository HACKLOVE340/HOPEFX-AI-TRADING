# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Fail-closed net-edge evidence assessment.

The evaluator never treats missing evidence as zero or as a pass. It compares
candidate-strategy evidence under one policy and refuses certification when
cost, drawdown, walk-forward, stress, or execution-error evidence is missing.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import isfinite
from typing import Any, Sequence


class Verdict(str, Enum):
    PASS = "PASS"  # noqa: S105 -- evaluation verdict, not a credential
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

    @classmethod
    def from_backtest_result(cls, label: str, result: Any) -> EdgeRun:
        """Build evidence from the canonical BacktestResult without optimistic defaults."""
        metrics = dict(getattr(result, "metrics", {}) or {})
        error_count = int(metrics.get("strategy_error_count", 0) or 0)
        errors = tuple(f"strategy_error_{i + 1}" for i in range(error_count))
        lookahead = str(metrics.get("lookahead_protection", "not_run"))
        return cls(
            label=label,
            net_return_pct=float(getattr(result, "total_return", float("nan"))) * 100.0,
            trades=int(getattr(result, "total_trades", -1)),
            expectancy=float(metrics.get("avg_trade_pnl", float("nan"))),
            profit_factor=float(getattr(result, "profit_factor", float("nan"))),
            sharpe=float(getattr(result, "sharpe_ratio", float("nan"))),
            max_drawdown_pct=float(getattr(result, "max_drawdown", float("nan"))) * 100.0,
            ruin_probability=float(getattr(result, "mc_ruin_probability", float("nan"))),
            cost_multiplier=float(metrics.get("cost_multiplier", float("nan"))),
            cost_attribution_complete=metrics.get("cost_attribution_complete") is True,
            mark_to_market_drawdown=metrics.get("mark_to_market_drawdown") is True,
            lookahead_protected=lookahead.startswith("point_in_time"),
            strategy_errors=errors,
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

    def __post_init__(self) -> None:
        if self.min_oos_trades <= 0:
            raise ValueError("min_oos_trades must be positive")
        if not 0 < self.min_positive_fold_fraction <= 1:
            raise ValueError("min_positive_fold_fraction must be in (0, 1]")
        if self.min_profit_factor <= 0:
            raise ValueError("min_profit_factor must be positive")
        if self.max_drawdown_pct <= 0:
            raise ValueError("max_drawdown_pct must be positive")
        if not 0 <= self.max_ruin_probability <= 1:
            raise ValueError("max_ruin_probability must be in [0, 1]")
        if not self.required_cost_multipliers or any(value <= 0 for value in self.required_cost_multipliers):
            raise ValueError("required_cost_multipliers must contain only positive values")
        if len(set(self.required_cost_multipliers)) != len(self.required_cost_multipliers):
            raise ValueError("required_cost_multipliers must be unique")
        if not self.required_stress_labels or len(set(self.required_stress_labels)) != len(self.required_stress_labels):
            raise ValueError("required_stress_labels must be non-empty and unique")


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

    def evaluate_backtest_results(
        self,
        strategy: str,
        *,
        oos: Any | None,
        walk_forward: Sequence[Any],
        stress: Sequence[tuple[str, Any]],
        cost_stress: Sequence[Any],
    ) -> NetEdgeReport:
        """Evaluate canonical BacktestResult objects using their embedded evidence metadata."""
        return self.evaluate(
            strategy,
            oos=EdgeRun.from_backtest_result("oos", oos) if oos is not None else None,
            walk_forward=[
                EdgeRun.from_backtest_result(f"wf_{index + 1}", result)
                for index, result in enumerate(walk_forward)
            ],
            stress=[EdgeRun.from_backtest_result(label, result) for label, result in stress],
            cost_stress=[
                EdgeRun.from_backtest_result(
                    f"cost_{getattr(result, 'metrics', {}).get('cost_multiplier', 'unknown')}x",
                    result,
                )
                for result in cost_stress
            ],
        )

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

        if not strategy.strip():
            reasons.append("missing_strategy_identity")
        if oos is None:
            reasons.append("missing_oos_result")
        if any(not run.finite() for run in runs):
            reasons.append("non_finite_metric")
        if any(run.trades < 0 for run in runs):
            reasons.append("negative_trade_count")
        if any(run.max_drawdown_pct < 0 for run in runs):
            reasons.append("negative_drawdown")
        if any(not 0 <= run.ruin_probability <= 1 for run in runs):
            reasons.append("invalid_ruin_probability")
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

        stress_by_label = {run.label: run for run in stress}
        missing_stress = [label for label in self.policy.required_stress_labels if label not in stress_by_label]
        if missing_stress:
            reasons.append("missing_stress_scenarios")
        else:
            required_stress = [stress_by_label[label] for label in self.policy.required_stress_labels]
            if any(run.expectancy <= 0 or run.net_return_pct <= 0 for run in required_stress):
                reasons.append("stress_edge_not_positive")
            if any(run.profit_factor < self.policy.min_profit_factor for run in required_stress):
                reasons.append("stress_profit_factor_below_policy")
            if any(run.max_drawdown_pct > self.policy.max_drawdown_pct for run in required_stress):
                reasons.append("stress_drawdown_above_policy")
            if any(run.ruin_probability > self.policy.max_ruin_probability for run in required_stress):
                reasons.append("stress_ruin_probability_above_policy")

        cost_by_multiplier = {round(run.cost_multiplier, 8): run for run in cost_stress}
        missing_cost = [
            value
            for value in self.policy.required_cost_multipliers
            if round(value, 8) not in cost_by_multiplier
        ]
        if missing_cost:
            reasons.append("missing_cost_stress")
        else:
            required_cost_runs = [cost_by_multiplier[round(value, 8)] for value in self.policy.required_cost_multipliers]
            if any(run.expectancy <= 0 or run.net_return_pct <= 0 for run in required_cost_runs):
                reasons.append("cost_stress_edge_not_positive")
            if any(run.profit_factor < self.policy.min_profit_factor for run in required_cost_runs):
                reasons.append("cost_stress_profit_factor_below_policy")
            if any(run.max_drawdown_pct > self.policy.max_drawdown_pct for run in required_cost_runs):
                reasons.append("cost_stress_drawdown_above_policy")
            if any(run.ruin_probability > self.policy.max_ruin_probability for run in required_cost_runs):
                reasons.append("cost_stress_ruin_probability_above_policy")

        if not reasons:
            verdict = Verdict.PASS
        elif any(
            reason.startswith(
                (
                    "missing_",
                    "incomplete_",
                    "drawdown_not_",
                    "lookahead_",
                    "strategy_errors",
                    "non_finite",
                    "negative_",
                    "invalid_",
                    "insufficient_",
                )
            )
            for reason in reasons
        ):
            verdict = Verdict.NOT_CERTIFIABLE
        elif runs and all(run.expectancy <= 0 or run.net_return_pct <= 0 for run in runs):
            verdict = Verdict.FAIL
        else:
            verdict = Verdict.WATCH

        return NetEdgeReport(strategy=strategy, verdict=verdict, reasons=tuple(reasons))
