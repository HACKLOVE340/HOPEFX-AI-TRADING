from __future__ import annotations

from datetime import datetime

import pandas as pd
import pytest

pytestmark = pytest.mark.unit


class UnsupportedStrategy:
    input_contract = "mystery"
    name = "unsupported"

    def generate_signal(self, _value):
        return None


def test_unsupported_strategy_contract_fails_instead_of_becoming_zero_trades():
    from backtesting.strategy_adapter import BacktestStrategyAdapter, StrategyAdapterError

    frame = pd.DataFrame(
        [
            {"timestamp": datetime(2026, 1, 1), "open": 1, "high": 2, "low": 0, "close": 1, "volume": 1},
            {"timestamp": datetime(2026, 1, 2), "open": 1, "high": 2, "low": 0, "close": 1, "volume": 1},
        ]
    )
    adapter = BacktestStrategyAdapter(UnsupportedStrategy(), "XAUUSD")

    with pytest.raises(StrategyAdapterError, match="unsupported input_contract"):
        adapter.generate_signals(
            frame["timestamp"].iloc[-1],
            {"XAUUSD": 1.0},
            {"XAUUSD": frame},
        )
