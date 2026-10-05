# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd

from strategies.base import SignalType, StrategyStatus
from strategies.strategy_brain import StrategyBrain


def _bars(n: int = 30):
    return [
        {
            "open": 2000.0 + i,
            "high": 2002.0 + i,
            "low": 1998.0 + i,
            "close": 2001.0 + i,
            "volume": 100.0 + i,
        }
        for i in range(n)
    ]


def test_signal_engine_shape_preserves_real_ohlcv_bar_history():
    from core.signal_engine import _shape_bars

    bars = _bars(5)
    shaped = _shape_bars("XAUUSD", bars)

    assert shaped["bars"] == bars
    assert shaped["bars"][-1]["open"] == bars[-1]["open"]
    assert shaped["bars"][-1]["close"] == bars[-1]["close"]


def test_strategy_brain_uses_real_bar_history_for_dataframe_strategy():
    brain = StrategyBrain(config={"min_strategies_required": 1}, skill_ledger=MagicMock())

    class FrameOnlyStrategy:
        status = StrategyStatus.RUNNING
        config = SimpleNamespace(name="frame_only", symbol="XAUUSD")

        def __init__(self):
            self.seen = None

        def on_bar(self, data):
            raise AssertionError("dict on_bar path must not be used when real bars are available")

        def generate_signal(self, frame):
            assert isinstance(frame, pd.DataFrame)
            self.seen = frame.copy()
            return {"type": "BUY", "confidence": 0.80, "reason": "frame path"}

    strategy = FrameOnlyStrategy()
    signal = brain._signal_from_strategy(strategy, {"bars": _bars(30), "close": 2030.0})

    assert strategy.seen is not None
    assert list(strategy.seen.columns) == ["open", "high", "low", "close", "volume"]
    assert signal is not None
    assert signal.signal_type is SignalType.BUY
    assert signal.price == 2030.0
    assert signal.confidence == 0.80


def test_strategy_brain_does_not_invent_dataframe_when_bar_history_is_missing():
    brain = StrategyBrain(config={"min_strategies_required": 1}, skill_ledger=MagicMock())
    expected = MagicMock()

    strategy = MagicMock()
    strategy.status = StrategyStatus.RUNNING
    strategy.on_bar.return_value = expected

    result = brain._signal_from_strategy(strategy, {"close": 2000.0, "prices": [1999.0, 2000.0]})

    assert result is expected
    strategy.on_bar.assert_called_once()


def test_dataframe_hold_is_not_converted_into_a_trade_signal():
    brain = StrategyBrain(config={"min_strategies_required": 1}, skill_ledger=MagicMock())

    strategy = MagicMock()
    strategy.config = SimpleNamespace(name="frame_only", symbol="XAUUSD")
    strategy.generate_signal.return_value = {"type": "HOLD", "confidence": 0.0}

    result = brain._signal_from_strategy(strategy, {"bars": _bars(30), "close": 2030.0})

    assert result is None


def test_history_dict_strategy_receives_original_ohlcv_bars_without_frame_coercion():
    brain = StrategyBrain(config={"min_strategies_required": 1}, skill_ledger=MagicMock())

    class HistoryDictStrategy:
        status = StrategyStatus.RUNNING
        config = SimpleNamespace(name="history_dict", symbol="XAUUSD")
        input_contract = "history_dict"

        def __init__(self):
            self.seen = None

        def on_bar(self, data):
            raise AssertionError("legacy on_bar path must not be used for a history_dict strategy")

        def analyze(self, data):
            self.seen = data
            return {"ready": True}

        def generate_signal(self, analysis):
            assert analysis == {"ready": True}
            from datetime import datetime, timezone
            from strategies.base import Signal

            return Signal(
                signal_type=SignalType.BUY,
                symbol="XAUUSD",
                price=2030.0,
                timestamp=datetime.now(timezone.utc),
                confidence=0.75,
            )

    strategy = HistoryDictStrategy()
    bars = _bars(50)
    result = brain._signal_from_strategy(
        strategy,
        {"bars": bars, "close": 2030.0, "timestamp": "2026-10-05T22:00:00+00:00"},
    )

    assert result is not None
    assert result.signal_type is SignalType.BUY
    assert strategy.seen is not None
    assert strategy.seen["prices"] == bars
    assert strategy.seen["prices"][-1]["open"] == bars[-1]["open"]
    assert strategy.seen["prices"][-1]["close"] == bars[-1]["close"]


def test_smc_and_its8os_declare_history_dict_live_contract():
    from strategies.its_8_os import ITS8OSStrategy
    from strategies.smc_ict import SMCICTStrategy

    assert SMCICTStrategy.input_contract == "history_dict"
    assert ITS8OSStrategy.input_contract == "history_dict"
