"""The fixed gold dataset must not be reported as another instrument."""

import pytest

from ai.departments import research
from backtesting import cli_runner


@pytest.mark.parametrize("symbol", ["EURUSD", "BTCUSD", "xauusd", " XAUUSD ", "", None, True, 42, [], {}])
def test_other_symbols_do_not_dispatch_to_runner(monkeypatch, symbol):
    calls = []
    monkeypatch.setattr(cli_runner, "run_backtest", lambda **kwargs: calls.append(kwargs))
    result = research.run_backtest(strategy="ma", symbol=symbol)
    assert result == {"available": False, "reason": "unsupported_symbol"}
    assert calls == []


@pytest.mark.parametrize("symbol", ["XAUUSD", "XAU/USD", "XAU_USD"])
def test_explicit_gold_spellings_reach_runner(monkeypatch, symbol):
    calls = []
    monkeypatch.setattr(cli_runner, "run_backtest", lambda **kwargs: calls.append(kwargs) or {"test_report": True})
    result = research.run_backtest(strategy="ma", symbol=symbol)
    assert result["available"] is True
    assert result["symbol"] == symbol
    assert calls[0]["symbol"] == symbol
    assert calls[0]["data_file"] == "data/XAUUSD_5Y.csv"
