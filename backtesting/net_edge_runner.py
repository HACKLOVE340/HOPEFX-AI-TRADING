# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Canonical apples-to-apples Net Edge runner for registered strategies."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from backtesting.engine_config import BacktestConfig, BacktestEngine, BacktestResult
from backtesting.net_edge import EdgeRun, NetEdgeEvaluator, NetEdgeReport, Verdict
from backtesting.strategy_adapter import BacktestStrategyAdapter
from strategies.registry import STRATEGY_REGISTRY, UNSUPPORTED, build, normalise

UTC = timezone.utc

STRESS_WINDOWS: tuple[tuple[str, datetime, datetime], ...] = (
    ("covid_crash_2020", datetime(2020, 2, 20, tzinfo=UTC), datetime(2020, 4, 30, tzinfo=UTC)),
    ("gold_flash_crash_2021", datetime(2021, 8, 9, tzinfo=UTC), datetime(2021, 8, 13, tzinfo=UTC)),
    ("fed_rate_shock_2022", datetime(2022, 3, 1, tzinfo=UTC), datetime(2022, 6, 30, tzinfo=UTC)),
    ("ukraine_gold_spike_2022", datetime(2022, 2, 24, tzinfo=UTC), datetime(2022, 3, 15, tzinfo=UTC)),
    ("svb_banking_crisis_2023", datetime(2023, 3, 8, tzinfo=UTC), datetime(2023, 3, 31, tzinfo=UTC)),
    ("normal_2019", datetime(2019, 6, 1, tzinfo=UTC), datetime(2019, 8, 31, tzinfo=UTC)),
)


@dataclass(frozen=True)
class NetEdgeRunSpec:
    symbol: str = "XAUUSD"
    start_date: datetime = datetime(2018, 3, 26, tzinfo=UTC)
    end_date: datetime = datetime(2026, 3, 18, tzinfo=UTC)
    initial_capital: float = 100_000.0
    timeframe: str = "1d"
    walk_forward_folds: int = 5
    purge_days: int = 5
    cost_multipliers: tuple[float, ...] = (1.0, 2.0, 3.0)
    slippage_model: str = "almgren_chriss"

    def __post_init__(self) -> None:
        if self.start_date >= self.end_date:
            raise ValueError("start_date must be before end_date")
        if self.initial_capital <= 0:
            raise ValueError("initial_capital must be positive")
        if self.walk_forward_folds < 2:
            raise ValueError("walk_forward_folds must be at least 2")
        if self.purge_days < 0:
            raise ValueError("purge_days cannot be negative")
        if self.cost_multipliers != (1.0, 2.0, 3.0):
            raise ValueError("canonical Net Edge runs require exactly 1x, 2x, and 3x costs")


@dataclass
class CandidateNetEdgeOutcome:
    strategy: str
    report: NetEdgeReport
    oos: EdgeRun | None = None
    walk_forward: tuple[EdgeRun, ...] = ()
    stress: tuple[EdgeRun, ...] = ()
    cost_stress: tuple[EdgeRun, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        def _edge(run: EdgeRun) -> dict[str, Any]:
            return {
                "label": run.label,
                "net_return_pct": run.net_return_pct,
                "trades": run.trades,
                "expectancy": run.expectancy,
                "profit_factor": run.profit_factor,
                "sharpe": run.sharpe,
                "max_drawdown_pct": run.max_drawdown_pct,
                "ruin_probability": run.ruin_probability,
                "cost_multiplier": run.cost_multiplier,
                "cost_attribution_complete": run.cost_attribution_complete,
                "mark_to_market_drawdown": run.mark_to_market_drawdown,
                "lookahead_protected": run.lookahead_protected,
                "strategy_errors": list(run.strategy_errors),
            }

        return {
            "strategy": self.strategy,
            "verdict": self.report.verdict.value,
            "certifiable": self.report.certifiable,
            "reasons": list(self.report.reasons),
            "oos": _edge(self.oos) if self.oos else None,
            "walk_forward": [_edge(run) for run in self.walk_forward],
            "stress": [_edge(run) for run in self.stress],
            "cost_stress": [_edge(run) for run in self.cost_stress],
        }


class NetEdgeRunner:
    """Run every candidate under one immutable evidence protocol."""

    def __init__(self, spec: NetEdgeRunSpec | None = None, evaluator: NetEdgeEvaluator | None = None) -> None:
        self.spec = spec or NetEdgeRunSpec()
        self.evaluator = evaluator or NetEdgeEvaluator()

    @staticmethod
    def candidate_names() -> tuple[str, ...]:
        return tuple(sorted(set(STRATEGY_REGISTRY) | set(UNSUPPORTED)))

    def walk_forward_windows(self) -> tuple[tuple[datetime, datetime], ...]:
        total = self.spec.end_date - self.spec.start_date
        step = total / self.spec.walk_forward_folds
        purge = timedelta(days=self.spec.purge_days)
        windows: list[tuple[datetime, datetime]] = []
        for index in range(self.spec.walk_forward_folds):
            raw_start = self.spec.start_date + step * index
            raw_end = self.spec.start_date + step * (index + 1)
            start = raw_start + (purge if index > 0 else timedelta(0))
            if start >= raw_end:
                raise ValueError("purge_days leaves an empty walk-forward fold")
            windows.append((start, raw_end))
        return tuple(windows)

    async def _run_once(
        self,
        strategy_name: str,
        start: datetime,
        end: datetime,
        *,
        cost_multiplier: float,
    ) -> BacktestResult:
        strategy = build(strategy_name, self.spec.symbol, self.spec.timeframe)
        adapter = BacktestStrategyAdapter(strategy, self.spec.symbol)
        config = BacktestConfig(
            start_date=start,
            end_date=end,
            symbols=[self.spec.symbol],
            ticker=self.spec.symbol,
            initial_capital=self.spec.initial_capital,
            timeframe=self.spec.timeframe,
            bars_per_day=1.0 if self.spec.timeframe.lower() in {"1d", "d", "daily"} else 24.0,
            use_unified_costs=True,
            slippage_model=self.spec.slippage_model,
            cost_multiplier=cost_multiplier,
        )
        engine = BacktestEngine(config)
        engine.add_strategy(adapter)
        result = await engine.run()

        # Adapter errors are intentionally captured rather than raised. Feed them
        # back into the canonical result metadata so certification cannot ignore
        # partial strategy execution.
        combined_errors = list(engine.strategy_errors) + list(adapter.errors)
        result.metrics["strategy_error_count"] = len(combined_errors)
        if combined_errors:
            result.metrics["strategy_error_examples"] = combined_errors[:5]
        return result

    async def run_candidate(self, strategy_name: str) -> CandidateNetEdgeOutcome:
        key = normalise(strategy_name)
        if key in UNSUPPORTED:
            report = NetEdgeReport(
                strategy=key,
                verdict=Verdict.NOT_CERTIFIABLE,
                reasons=("unsupported_backtest_contract", UNSUPPORTED[key]),
            )
            return CandidateNetEdgeOutcome(strategy=key, report=report)

        if key not in STRATEGY_REGISTRY:
            report = NetEdgeReport(
                strategy=key,
                verdict=Verdict.NOT_CERTIFIABLE,
                reasons=("unknown_strategy",),
            )
            return CandidateNetEdgeOutcome(strategy=key, report=report)

        try:
            oos_result = await self._run_once(
                key,
                self.spec.start_date,
                self.spec.end_date,
                cost_multiplier=1.0,
            )

            wf_results = [
                await self._run_once(key, start, end, cost_multiplier=1.0)
                for start, end in self.walk_forward_windows()
            ]

            stress_results = [
                (label, await self._run_once(key, start, end, cost_multiplier=1.0))
                for label, start, end in STRESS_WINDOWS
            ]

            cost_results = [
                await self._run_once(
                    key,
                    self.spec.start_date,
                    self.spec.end_date,
                    cost_multiplier=multiplier,
                )
                for multiplier in self.spec.cost_multipliers
            ]
        except Exception as exc:
            report = NetEdgeReport(
                strategy=key,
                verdict=Verdict.NOT_CERTIFIABLE,
                reasons=(f"execution_failed:{type(exc).__name__}:{exc}",),
            )
            return CandidateNetEdgeOutcome(strategy=key, report=report)

        oos = EdgeRun.from_backtest_result("oos", oos_result)
        walk_forward = tuple(
            EdgeRun.from_backtest_result(f"wf_{index + 1}", result)
            for index, result in enumerate(wf_results)
        )
        stress = tuple(
            EdgeRun.from_backtest_result(label, result)
            for label, result in stress_results
        )
        cost_stress = tuple(
            EdgeRun.from_backtest_result(f"cost_{multiplier:g}x", result)
            for multiplier, result in zip(self.spec.cost_multipliers, cost_results, strict=True)
        )

        report = self.evaluator.evaluate(
            key,
            oos=oos,
            walk_forward=walk_forward,
            stress=stress,
            cost_stress=cost_stress,
        )
        return CandidateNetEdgeOutcome(
            strategy=key,
            report=report,
            oos=oos,
            walk_forward=walk_forward,
            stress=stress,
            cost_stress=cost_stress,
        )

    async def run_all(self, candidates: Iterable[str] | None = None) -> tuple[CandidateNetEdgeOutcome, ...]:
        names = tuple(candidates) if candidates is not None else self.candidate_names()
        # Sequential by design: all candidates share the same historical data
        # service and should not create an artificial I/O/load advantage.
        return tuple([await self.run_candidate(name) for name in names])
