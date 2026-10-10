"""Trade counts in research reports must be backed by saved returns."""

import json

import numpy as np
import pytest

from backtesting import multi_symbol_backtest as backtest


def test_saved_report_has_every_record_and_is_not_live_model_evidence(tmp_path, monkeypatch):
    monkeypatch.setattr(backtest, "RESULTS_DIR", tmp_path)
    values = [0.002 if n % 2 else -0.001 for n in range(600)]
    monkeypatch.setattr(
        backtest,
        "backtest_symbol",
        lambda *args, **kwargs: {
            "symbol": "XAU/USD",
            "n_trades": len(values),
            "trades": [{"pnl_pct": value} for value in values],
            "sharpe": 1.0,
            "win_rate": 0.5,
        },
    )
    backtest.run_backtest(symbols=[("GC=F", "XAU/USD", 0.01)])
    saved = json.loads((tmp_path / "multi_symbol_report.json").read_text())
    assert saved["pooled"]["n_total_trades"] == len(saved["symbols"][0]["trades"]) == 600
    assert saved["model_sha256"] is None
    assert saved["live_model_evidence"] is False


def test_claimed_count_larger_than_trade_records_is_rejected(monkeypatch):
    monkeypatch.setenv("APP_ENV", "testing")
    report = backtest.compute_pooled_metrics([{"symbol": "XAU/USD", "n_trades": 600, "trades": [{"pnl_pct": 0.01}]}])
    assert report["n_total_trades"] == 0
    assert report["sharpe_gate_passed"] is False


@pytest.mark.parametrize("bad_return", [float("nan"), float("inf")])
def test_nonfinite_trade_is_rejected(bad_return):
    with pytest.raises(ValueError, match="non-finite"):
        backtest.compute_pooled_metrics(
            [{"symbol": "XAU/USD", "n_trades": 2, "trades": [{"pnl_pct": 0.01}, {"pnl_pct": bad_return}]}]
        )


def test_trade_count_alone_does_not_pass_low_sharpe():
    returns = np.array([0.20, -0.19] * 300)
    report = backtest.compute_pooled_metrics(
        [{"symbol": "XAU/USD", "n_trades": 600, "trades": [{"pnl_pct": float(v)} for v in returns]}]
    )
    assert report["n_total_trades"] == 600
    assert report["sharpe_gate_passed"] is False
