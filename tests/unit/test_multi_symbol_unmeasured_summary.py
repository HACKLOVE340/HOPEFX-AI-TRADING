"""An unmeasured backtest must produce a blocked report instead of crashing."""

import json
import logging

from backtesting import multi_symbol_backtest as multi


def test_failed_symbol_produces_unmeasured_summary(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(multi, "RESULTS_DIR", tmp_path)

    def unavailable(*args, **kwargs):
        raise ImportError("test dependency unavailable")

    monkeypatch.setattr(multi, "backtest_symbol", unavailable)
    with caplog.at_level(logging.INFO, logger=multi.__name__):
        report = multi.run_backtest(smoke=True, symbols=[("TEST", "TEST", 0.01)])
    assert report["n_symbols"] == 0
    assert report["pooled"]["n_total_trades"] == 0
    assert report["pooled"]["pooled_sharpe_se"] is None
    assert report["pooled"]["sharpe_gate_passed"] is False
    saved = json.loads((tmp_path / "multi_symbol_report.json").read_text())
    assert saved["pooled"]["pooled_sharpe_se"] is None
    assert "Sharpe SE       : unmeasured" in caplog.text
    assert "Pooled Sharpe   : unmeasured" in caplog.text


def test_measured_summary_keeps_numeric_values(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(multi, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(multi, "backtest_symbol", lambda *args, **kwargs: {"symbol": "TEST", "n_trades": 3})
    monkeypatch.setattr(
        multi,
        "compute_pooled_metrics",
        lambda results, target_n: {
            "n_total_trades": 3,
            "pooled_sharpe": 1.25,
            "pooled_sharpe_se": 0.2,
            "sharpe_gate_passed": False,
            "message": "not enough trades",
        },
    )
    with caplog.at_level(logging.INFO, logger=multi.__name__):
        report = multi.run_backtest(smoke=True, symbols=[("TEST", "TEST", 0.01)])
    assert report["pooled"]["n_total_trades"] == 3
    assert "Pooled Sharpe   : 1.250" in caplog.text
    assert "Sharpe SE       : 0.200" in caplog.text
