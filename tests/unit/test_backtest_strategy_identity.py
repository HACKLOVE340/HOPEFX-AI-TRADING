"""A backtest must not report an unrequested fallback strategy as measured."""

import pandas as pd
import pytest

from ai.departments import research
from backtesting import cli_runner


@pytest.mark.parametrize("strategy", ["bogus", "MA", " ma ", "ML", None, 1, True, [], {}])
def test_cli_rejects_unsupported_strategy_before_loading_data(monkeypatch, strategy):
    loads = []
    monkeypatch.setattr(cli_runner, "load_ohlcv_csv", lambda path: loads.append(path))
    with pytest.raises(ValueError, match="unsupported strategy"):
        cli_runner.run_backtest(strategy=strategy)
    assert loads == []


@pytest.mark.parametrize("strategy", ["bogus", "MA", " ma ", "ML", None, 1, True, [], {}])
def test_research_wrapper_refuses_unsupported_strategy_without_runner(monkeypatch, strategy):
    calls = []
    monkeypatch.setattr(cli_runner, "run_backtest", lambda **kwargs: calls.append(kwargs))
    result = research.run_backtest(strategy=strategy)
    assert result["available"] is False
    assert result["reason"] == "unsupported_strategy"
    assert not calls


@pytest.mark.parametrize("strategy", ["", "  "])
def test_research_wrapper_requires_nonempty_strategy(monkeypatch, strategy):
    calls = []
    monkeypatch.setattr(cli_runner, "run_backtest", lambda **kwargs: calls.append(kwargs))
    assert research.run_backtest(strategy=strategy)["reason"] == "strategy_required"
    assert not calls


@pytest.mark.parametrize("strategy,expected", [("ma", "MA"), ("ml", "ML")])
def test_supported_strategy_reaches_its_corresponding_constructor(monkeypatch, strategy, expected):
    used = []
    frame = pd.DataFrame({"close": [1.0]}, index=pd.DatetimeIndex(["2024-01-01"]))
    monkeypatch.setattr(cli_runner, "load_ohlcv_csv", lambda path: frame)

    class MA:
        def __init__(self, symbol, **kwargs):
            used.append(("MA", {"symbol": symbol, **kwargs}))

    class ML:
        def __init__(self, df, symbol, **kwargs):
            assert df is frame
            used.append(("ML", {"symbol": symbol, **kwargs}))

    class Engine:
        def __init__(self, **kwargs):
            pass

        def set_data_handler(self, handler):
            pass

        def set_strategy(self, instance, symbols):
            assert type(instance) is (MA if expected == "MA" else ML)
            assert symbols == ["XAU/USD"]

        def run(self, **kwargs):
            return "metrics"

    monkeypatch.setattr(cli_runner, "MACrossoverStrategy", MA)
    monkeypatch.setattr(cli_runner, "MLInferenceStrategy", ML)
    monkeypatch.setattr(cli_runner, "BacktestEngine", Engine)
    result = research.run_backtest(strategy=strategy, symbol="XAU/USD")
    assert result["available"] is True, result
    assert result["strategy"] == strategy
    assert result["report"] == "metrics"
    assert [item[0] for item in used] == [expected]
