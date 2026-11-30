# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_ab_baseline.py
==============================
Unit tests for ml/ab_baseline.py — the ML-vs-rule-baseline A/B harness.

Covers:
  - rule_baseline_signal returns a clean 0/1 series
  - _trade_sharpe edge cases (< 2 trades, flat returns)
  - _directional_pnl sign convention
  - run_ab produces a well-formed report with all sections on synthetic data
  - _verdict thresholds map to the right message
"""

from __future__ import annotations

import numpy as np
import pytest

from ml.ab_baseline import (
    _directional_pnl,
    _synthetic_ohlcv,
    _trade_sharpe,
    _verdict,
    rule_baseline_signal,
    run_ab,
)


def test_rule_baseline_signal_is_binary() -> None:
    df = _synthetic_ohlcv(n=300)
    sig = rule_baseline_signal(df)
    assert set(np.unique(sig.to_numpy())).issubset({0, 1})
    assert len(sig) == len(df)


def test_trade_sharpe_edge_cases() -> None:
    assert _trade_sharpe(np.array([])) == 0.0
    assert _trade_sharpe(np.array([0.01])) == 0.0  # < 2 trades
    assert _trade_sharpe(np.array([0.01, 0.01, 0.01])) == 0.0  # zero variance
    assert _trade_sharpe(np.array([0.02, -0.01, 0.03, -0.005])) != 0.0


def test_directional_pnl_sign_convention() -> None:
    # pred=1 → long → +ret; pred=0 → short → -ret
    pnl = _directional_pnl(np.array([1, 0]), np.array([0.05, 0.05]))
    assert pnl[0] == pytest.approx(0.05)
    assert pnl[1] == pytest.approx(-0.05)


@pytest.mark.parametrize(
    ("lift", "needle"),
    [
        (0.05, "adds real value"),
        (0.01, "edges out"),
        (0.0, "ties"),
        (-0.02, "UNDERPERFORMS"),
    ],
)
def test_verdict_thresholds(lift: float, needle: str) -> None:
    assert needle in _verdict(0.5, 0.5 + lift, lift)


def test_run_ab_report_shape() -> None:
    df = _synthetic_ohlcv(n=1500)
    report = run_ab(df, horizon=5, oos_years=2.0, n_estimators=80)
    # Sections present
    for key in ("baseline", "ml", "ml_as_filter", "ml_accuracy_lift", "verdict", "oos_bars"):
        assert key in report
    # Accuracies are valid probabilities
    assert 0.0 <= report["baseline"]["accuracy"] <= 1.0
    assert 0.0 <= report["ml"]["accuracy"] <= 1.0
    # Lift is consistent with the two accuracies
    assert report["ml_accuracy_lift"] == pytest.approx(
        report["ml"]["accuracy"] - report["baseline"]["accuracy"], abs=1e-4
    )
    assert report["ml_beats_baseline"] == (report["ml"]["accuracy"] > report["baseline"]["accuracy"])
    assert report["oos_bars"] > 0


def test_run_ab_records_the_purge_and_the_ml_trade_returns() -> None:
    """Gate M's luck-check reads both (owner decision 2026-11-30)."""
    report = run_ab(_synthetic_ohlcv(n=1500), horizon=5, oos_years=2.0, n_estimators=40)
    assert report["leakage"]["purged"] is True
    assert report["leakage"]["purge_bars"] >= report["leakage"]["horizon"] == 5
    assert len(report["ml"]["trade_returns"]) == report["ml"]["trades"]


def test_main_with_a_trial_store_records_one_ab_trial(tmp_path, monkeypatch) -> None:
    import sys

    import ml.ab_baseline as ab
    from ml.experiment_tracker import ExperimentStore

    monkeypatch.setattr(ab, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(ab, "REPORT_PATH", tmp_path / "report.json")
    store = tmp_path / "runs.jsonl"
    monkeypatch.setattr(sys, "argv", ["ab", "--smoke", "--trial-store", str(store)])
    ab.main()
    runs = [r for r in ExperimentStore(store).runs() if r.entrypoint == "ml.ab_baseline"]
    assert len(runs) == 1 and runs[0].finished
    assert {"sharpe", "n_obs", "skew", "kurtosis"} <= set(runs[0].metrics)
    assert (tmp_path / "report.json").exists()


def test_load_csv_reads_a_timestamped_file(tmp_path) -> None:
    from ml.ab_baseline import _load_csv

    p = tmp_path / "bars.csv"
    p.write_text("Date,Open,High,Low,Close,Volume\n2024-01-02,1,2,0.5,1.5,10\n2024-01-03,1.5,2,1,1.8,11\n")
    df = _load_csv(str(p))
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert len(df) == 2 and df.index[0].year == 2024


def test_the_frozen_dataset_passes_and_the_raw_one_is_refused() -> None:
    from pathlib import Path

    from ml.ab_baseline import _refuse_invalid_dataset

    root = Path(__file__).resolve().parents[2]
    _refuse_invalid_dataset(str(root / "data/frozen/XAUUSD_40Y_frozen.csv"))
    with pytest.raises(SystemExit, match="REFUSED"):
        _refuse_invalid_dataset(str(root / "data/XAUUSD_40Y.csv"))


def test_an_end_date_before_every_bar_is_refused(tmp_path, monkeypatch) -> None:
    import sys

    import ml.ab_baseline as ab

    monkeypatch.setattr(ab, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(ab, "REPORT_PATH", tmp_path / "report.json")
    monkeypatch.setattr(sys, "argv", ["ab", "--smoke", "--end-date", "1900-01-01"])
    with pytest.raises(SystemExit, match="nothing to measure"):
        ab.main()
