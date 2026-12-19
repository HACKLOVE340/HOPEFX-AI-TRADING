"""The research tool must not pass arbitrary file paths to its CSV loader."""

import os
from pathlib import Path

import pytest

from ai.departments import research

DEFAULT = "data/XAUUSD_5Y.csv"


@pytest.mark.parametrize(
    "path",
    [
        "/etc/passwd",
        "../../secrets.csv",
        "data/../secrets.csv",
        "data/other.csv",
        "data/XAUUSD_5Y.csv/..",
        "data/XAUUSD_5Y.CSV",
        "",
        None,
        True,
        42,
        Path("data/XAUUSD_5Y.csv"),
        "data/XAUUSD_5Y.csv\x00.csv",
    ],
)
def test_caller_selected_paths_are_refused_without_invoking_runner(monkeypatch, path):
    import backtesting.cli_runner as runner

    calls = []
    monkeypatch.setattr(runner, "run_backtest", lambda **kwargs: calls.append(kwargs))
    result = research.run_backtest(strategy="ma", data_file=path)
    assert result["available"] is False
    assert result["reason"] == "unsupported_data_file"
    assert calls == []
    assert repr(path) not in result["reason"]


def test_default_and_explicit_fixed_dataset_reach_runner(monkeypatch):
    import backtesting.cli_runner as runner

    calls = []
    monkeypatch.setattr(runner, "run_backtest", lambda **kwargs: calls.append(kwargs) or {"ok": True})
    assert research.run_backtest(strategy="ma")["available"] is True
    assert research.run_backtest(strategy="ma", data_file=DEFAULT)["available"] is True
    assert [call["data_file"] for call in calls] == [DEFAULT, DEFAULT]


def test_absolute_path_to_fixed_dataset_is_not_an_alternate_spelling(monkeypatch):
    import backtesting.cli_runner as runner

    calls = []
    monkeypatch.setattr(runner, "run_backtest", lambda **kwargs: calls.append(kwargs))
    result = research.run_backtest(strategy="ma", data_file=os.path.abspath(DEFAULT))
    assert result["reason"] == "unsupported_data_file"
    assert not calls
