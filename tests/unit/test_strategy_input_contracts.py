from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

pytestmark = pytest.mark.unit


def _frame(n: int = 60) -> pd.DataFrame:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return pd.DataFrame(
        [
            {
                "timestamp": start + timedelta(hours=i),
                "open": 2000.0 + i,
                "high": 2002.0 + i,
                "low": 1998.0 + i,
                "close": 2001.0 + i,
                "volume": 100.0 + i,
            }
            for i in range(n)
        ]
    )


def test_all_registered_builtin_strategies_have_supported_input_contract():
    from strategies.registry import STRATEGY_REGISTRY

    supported = {"ohlcv_frame", "bar_dict", "history_dict", "candles_history"}
    assert {
        name: getattr(cls, "input_contract", None)
        for name, cls in STRATEGY_REGISTRY.items()
        if getattr(cls, "input_contract", None) not in supported
    } == {}


@pytest.mark.parametrize("name", ["macrossover", "smcict", "its8os"])
def test_structured_strategies_are_backtest_reachable(name: str):
    from backtesting.strategy_adapter import BacktestStrategyAdapter
    from strategies.registry import build

    strategy = build(name, "XAUUSD")
    adapter = BacktestStrategyAdapter(strategy, "XAUUSD")
    frame = _frame()

    for end in range(2, len(frame) + 1):
        history = frame.iloc[:end]
        adapter.generate_signals(
            timestamp=history["timestamp"].iloc[-1],
            prices={"XAUUSD": float(history["close"].iloc[-1])},
            data={"XAUUSD": frame},
        )

    assert adapter.errors == []
