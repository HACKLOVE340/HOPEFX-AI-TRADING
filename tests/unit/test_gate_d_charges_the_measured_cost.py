# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Gate D judges a trade ledger at the MEASURED cost (owner decision 2026-12-12).

Gate D's trade gate (``ml.verify_model.validate_trade_evidence``) trusted
whatever cost the ledger was built with. The committed reconstruction charges
2.5 bps; the paper broker measured 4.1 bps (``ml.trade_costs``). The gate now
tops a ledger up to the measured cost, so a ledger built cheaply is judged as
if it had paid what trades cost. It also always reports the Sharpe at the 6 bps
stress cost, which never changes the verdict.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ml import trade_costs
from ml import verify_model as vm

pytestmark = [pytest.mark.unit]

REPO = Path(__file__).resolve().parents[2]
LEDGER = REPO / "ml" / "saved_models" / "trade_evidence.json"
SHA = "a" * 64


def _ledger(path: Path, *, raw_up: float, raw_down: float, cost: float, n: int = 700) -> Path:
    rows = [
        {
            "id": str(i),
            "raw_return": raw_up if i % 2 else raw_down,
            "cost_return": cost,
            "net_return": (raw_up if i % 2 else raw_down) - cost,
        }
        for i in range(n)
    ]
    path.write_text(
        json.dumps(
            {
                "model_sha256": SHA,
                "evidence_kind": "reconstructed_from_oos_probabilities",
                "annualization_factor": 10,
                "symbols": [{"symbol": "XAUUSD", "trades": rows}],
            }
        )
    )
    return path


def _check(path: Path) -> tuple[bool, str, dict]:
    return vm.validate_trade_evidence(path, SHA, require_realized=False)


class TestTheCommittedLedger:
    def test_it_is_judged_at_the_measured_cost(self) -> None:
        entry = json.loads(LEDGER.read_text())
        _ok, _reason, m = vm.validate_trade_evidence(LEDGER, entry["model_sha256"], require_realized=False)
        assert m["recorded_cost_bps"] == pytest.approx(2.5)
        assert m["charged_cost_bps"] == pytest.approx(trade_costs.measured_cost_bps())
        assert m["sharpe_at_recorded_cost"] == pytest.approx(0.6822, abs=1e-4)
        assert m["sharpe"] == pytest.approx(0.6262, abs=1e-4)
        assert m["sharpe"] < m["sharpe_at_recorded_cost"]

    def test_the_stress_figure_is_reported(self) -> None:
        entry = json.loads(LEDGER.read_text())
        _ok, _reason, m = vm.validate_trade_evidence(LEDGER, entry["model_sha256"], require_realized=False)
        assert m["stress_cost_bps"] == 6.0
        assert m["stress_sharpe"] == pytest.approx(0.5600, abs=1e-4)
        assert m["stress_profitable"] is True


class TestALedgerCannotPassByChargingLess:
    def test_a_free_ledger_scores_what_a_measured_cost_ledger_scores(self, tmp_path: Path) -> None:
        measured = trade_costs.measured_cost_bps() / 10_000.0
        free = _check(_ledger(tmp_path / "free.json", raw_up=0.0025, raw_down=-0.0005, cost=0.0))
        paid = _check(_ledger(tmp_path / "paid.json", raw_up=0.0025, raw_down=-0.0005, cost=measured))
        assert free[2]["sharpe"] == pytest.approx(paid[2]["sharpe"], rel=1e-9)
        assert free[2]["sharpe_at_recorded_cost"] > free[2]["sharpe"]

    def test_an_edge_that_only_exists_at_a_lower_cost_fails(self, tmp_path: Path) -> None:
        """Mean gross 2.5 bps per trade: Sharpe above 1.0 at 1 bp, a loss at 4.1 bps."""
        ok, reason, m = _check(_ledger(tmp_path / "x.json", raw_up=0.0013, raw_down=-0.0008, cost=0.0001))
        assert m["sharpe_at_recorded_cost"] >= 1.0, m
        assert ok is False and m["sharpe"] < 0.0
        assert "4.11 bps" in reason

    def test_a_ledger_that_already_pays_more_is_not_changed(self, tmp_path: Path) -> None:
        _ok, _r, m = _check(_ledger(tmp_path / "x.json", raw_up=0.0025, raw_down=-0.0005, cost=0.0008))
        assert m["sharpe"] == pytest.approx(m["sharpe_at_recorded_cost"], rel=1e-12)
        assert m["charged_cost_bps"] == pytest.approx(8.0)

    def test_no_measured_cost_fails_closed(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(trade_costs, "measured_cost_bps", lambda *a, **k: None)
        ok, reason, _m = _check(_ledger(tmp_path / "x.json", raw_up=0.0025, raw_down=-0.0005, cost=0.0001))
        assert ok is False and "no measured trade cost" in reason


class TestTheStressIsReportedNotGated:
    def test_a_model_that_passes_at_the_measured_cost_and_loses_at_six_bps_still_passes(self, tmp_path: Path) -> None:
        """Mean gross 5.5 bps: profitable at 4.1, a loss at 6."""
        ok, reason, m = _check(_ledger(tmp_path / "x.json", raw_up=0.0011, raw_down=0.0, cost=0.0))
        assert ok is True, reason
        assert m["stress_profitable"] is False and m["stress_sharpe"] < 0.0

    def test_verify_model_prints_the_cost_line(self, capsys: pytest.CaptureFixture[str]) -> None:
        entry = json.loads((REPO / "ml" / "saved_models" / "registry.json").read_text())
        line = vm._cost_line(entry["versions"][entry["active_version"]])
        assert "at 4.11 bps" in line and "stress at 6.00 bps" in line and "not gated" in line
