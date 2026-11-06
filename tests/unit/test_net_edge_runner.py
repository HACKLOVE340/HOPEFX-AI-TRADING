# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from backtesting.net_edge import Verdict
from backtesting.net_edge_runner import NetEdgeRunSpec, NetEdgeRunner, STRESS_WINDOWS
from strategies.registry import STRATEGY_REGISTRY, UNSUPPORTED

UTC = timezone.utc


def _result(cost_multiplier: float = 1.0):
    return SimpleNamespace(
        total_return=0.08,
        total_trades=80,
        profit_factor=1.35,
        sharpe_ratio=1.1,
        max_drawdown=0.08,
        mc_ruin_probability=0.0,
        metrics={
            "avg_trade_pnl": 25.0,
            "cost_multiplier": cost_multiplier,
            "cost_attribution_complete": True,
            "mark_to_market_drawdown": True,
            "lookahead_protection": "point_in_time+guard",
            "strategy_error_count": 0,
        },
    )


def test_candidate_names_cover_runnable_and_explicitly_unsupported_strategies():
    names = set(NetEdgeRunner.candidate_names())
    assert names == set(STRATEGY_REGISTRY) | set(UNSUPPORTED)


def test_walk_forward_windows_are_chronological_and_purged():
    spec = NetEdgeRunSpec(
        start_date=datetime(2020, 1, 1, tzinfo=UTC),
        end_date=datetime(2021, 1, 1, tzinfo=UTC),
        walk_forward_folds=4,
        purge_days=5,
    )
    windows = NetEdgeRunner(spec).walk_forward_windows()

    assert len(windows) == 4
    assert windows[0][0] == spec.start_date
    assert windows[-1][1] == spec.end_date
    for index, (start, end) in enumerate(windows):
        assert start < end
        if index:
            assert start > windows[index - 1][1]


@pytest.mark.asyncio
async def test_unsupported_candidate_is_not_certifiable_without_fake_flat_run(monkeypatch):
    # UNSUPPORTED is empty now that every registered strategy is bar-driven, so pin
    # the refusal with a synthetic entry (same dict object the runner reads).
    key = "syntheticonly"
    monkeypatch.setitem(UNSUPPORTED, key, "no bar-driven analysis path")
    outcome = await NetEdgeRunner().run_candidate(key)

    assert outcome.report.verdict is Verdict.NOT_CERTIFIABLE
    assert outcome.report.certifiable is False
    assert outcome.report.reasons[0] == "unsupported_backtest_contract"
    assert outcome.oos is None


@pytest.mark.asyncio
async def test_runner_uses_same_protocol_and_exact_cost_multipliers(monkeypatch):
    spec = NetEdgeRunSpec(
        start_date=datetime(2020, 1, 1, tzinfo=UTC),
        end_date=datetime(2021, 1, 1, tzinfo=UTC),
        walk_forward_folds=3,
        purge_days=3,
    )
    runner = NetEdgeRunner(spec)
    calls = []

    async def fake_run_once(strategy_name, start, end, *, cost_multiplier):
        calls.append((strategy_name, start, end, cost_multiplier))
        return _result(cost_multiplier)

    monkeypatch.setattr(runner, "_run_once", fake_run_once)
    strategy = next(iter(STRATEGY_REGISTRY))
    outcome = await runner.run_candidate(strategy)

    assert outcome.report.verdict is Verdict.PASS
    assert outcome.report.certifiable is True
    assert [run.cost_multiplier for run in outcome.cost_stress] == [1.0, 2.0, 3.0]

    expected_calls = 1 + spec.walk_forward_folds + len(STRESS_WINDOWS) + 3
    assert len(calls) == expected_calls
    assert calls[0][1:3] == (spec.start_date, spec.end_date)
    assert calls[-3][1:3] == calls[-2][1:3] == calls[-1][1:3] == (spec.start_date, spec.end_date)
    assert [call[3] for call in calls[-3:]] == [1.0, 2.0, 3.0]


@pytest.mark.asyncio
async def test_execution_failure_is_not_certifiable(monkeypatch):
    runner = NetEdgeRunner()

    async def broken(*args, **kwargs):
        raise RuntimeError("historical data unavailable")

    monkeypatch.setattr(runner, "_run_once", broken)
    strategy = next(iter(STRATEGY_REGISTRY))
    outcome = await runner.run_candidate(strategy)

    assert outcome.report.verdict is Verdict.NOT_CERTIFIABLE
    assert outcome.report.certifiable is False
    assert outcome.report.reasons[0].startswith("execution_failed:RuntimeError:")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"walk_forward_folds": 1},
        {"purge_days": -1},
        {"initial_capital": 0},
        {"cost_multipliers": (1.0, 2.0)},
        {
            "start_date": datetime(2021, 1, 1, tzinfo=UTC),
            "end_date": datetime(2020, 1, 1, tzinfo=UTC),
        },
    ],
)
def test_invalid_run_spec_is_rejected(kwargs):
    with pytest.raises(ValueError):
        NetEdgeRunSpec(**kwargs)


@pytest.mark.asyncio
async def test_runner_keeps_strategy_error_examples_out_of_numeric_metrics(monkeypatch):
    from backtesting import net_edge_runner as module

    class _Engine:
        strategy_errors = ["engine error"]

        def __init__(self, _config):
            pass

        def add_strategy(self, _strategy):
            pass

        async def run(self):
            return SimpleNamespace(metrics={}, strategy_error_examples=[])

    monkeypatch.setattr(module, "build", lambda *_args: object())
    monkeypatch.setattr(module, "BacktestStrategyAdapter", lambda *_args: SimpleNamespace(errors=["adapter error"]))
    monkeypatch.setattr(module, "BacktestEngine", _Engine)

    result = await NetEdgeRunner()._run_once(
        "test_strategy",
        datetime(2020, 1, 1, tzinfo=UTC),
        datetime(2021, 1, 1, tzinfo=UTC),
        cost_multiplier=1.0,
    )

    assert result.metrics["strategy_error_count"] == 2
    assert result.strategy_error_examples == ["engine error", "adapter error"]
