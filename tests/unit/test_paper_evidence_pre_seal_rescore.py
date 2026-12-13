"""The pre-seal re-score must never read the sealed test window, and must stay honest.

The committed paper evidence (82 trades) ran over 2023-10-24 to 2026-10-30, about
77% of which is the frozen test split that starts 2024-07-10. The re-score keeps
only trades whose entry and exit bars both fall before that date.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from scripts import rescore_paper_evidence_pre_seal as rescore

REPO = Path(__file__).resolve().parents[2]
REPORT = REPO / "ml" / "saved_models" / "paper_evidence_pre_seal_rescore.json"


def test_no_sealed_bar_is_loaded():
    close = rescore.load_pre_seal_bars(rescore.FROZEN)
    assert close.index.max() < pd.Timestamp("2024-07-10")
    assert pd.Timestamp("2024-07-10") == rescore.SEAL_START


def test_every_rescored_trade_closes_before_the_seal():
    report = rescore.run(None)
    assert report["trades_matched_pre_seal"] > 0
    for t in report["trades"]:
        assert t["entry_bar"] >= "2023-10-24"
        assert t["exit_bar"] < "2024-07-10"
    assert report["new_window"]["sealed_bars_read"] == 0


def test_matching_is_exact_to_the_bars():
    report = rescore.run(None)
    for t in report["trades"]:
        assert abs(t["raw_return"] - t["bar_gross_return"]) < 1e-4


def test_committed_report_matches_a_fresh_run_and_keeps_both_costs():
    committed = json.loads(REPORT.read_text())
    fresh = rescore.run(None)
    assert committed["trades"] == fresh["trades"]
    assert set(committed["results"]) == {"measured_4.106bp", "stress_6bp"}
    for label in committed["results"]:
        c = committed["results"][label]["strategy"]
        f = fresh["results"][label]["strategy"]
        assert abs(c["mean_net_return"] - f["mean_net_return"]) < 1e-12


def test_the_old_ledger_is_not_rewritten():
    old = json.loads((REPO / "ml" / "saved_models" / "paper_evidence.json").read_text())
    assert old["summary"]["n_trades"] == 82
