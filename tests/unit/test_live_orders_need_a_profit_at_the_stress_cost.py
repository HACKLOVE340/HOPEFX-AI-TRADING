# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A live order needs a model that still makes money at the 6 bps stress cost.

Owner request 2026-12-13 ("put that rule into the code"; proposed ADR 0077).
Gate D judges at the measured 4.1 bps and only REPORTS the 6 bps stress. The
separate pre-live rule is enforced by ``ml.verify_model.live_cost_stress_failures``,
which ``api.trading._check_live_deployment_gates`` runs on every real-broker
order. Anything it cannot measure refuses.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ml import trade_costs
from ml import verify_model as vm

pytestmark = [pytest.mark.unit]

REPO = Path(__file__).resolve().parents[2]
SHA = "b" * 64


def _realized_ledger(path: Path, *, raw_up: float, raw_down: float, cost: float, n: int = 700) -> Path:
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
                "evidence_kind": "realized_trades",
                "evidence_plane": "paper_broker",
                "annualization_factor": 10,
                "symbols": [{"symbol": "XAUUSD", "trades": rows}],
            }
        )
    )
    return path


def _stress(path: Path) -> list[str]:
    return vm.live_cost_stress_failures(evidence_path=path, artifact_sha256=SHA)


class TestTheRule:
    def test_a_model_that_loses_at_six_bps_is_refused_even_though_gate_d_passes_it(self, tmp_path: Path) -> None:
        """Mean gross 5.5 bps a trade: Gate D passes it at 4.1 bps, it loses at 6."""
        ledger = _realized_ledger(tmp_path / "t.json", raw_up=0.0011, raw_down=0.0, cost=0.0)
        ok, reason, metrics = vm.validate_trade_evidence(ledger, SHA)
        assert ok is True, reason
        assert metrics["stress_profitable"] is False

        failures = _stress(ledger)
        assert len(failures) == 1
        assert "6.00 bps" in failures[0] and "before it trades live" in failures[0]

    def test_a_model_that_makes_money_at_six_bps_passes(self, tmp_path: Path) -> None:
        ledger = _realized_ledger(tmp_path / "t.json", raw_up=0.0025, raw_down=-0.0005, cost=0.0)
        assert _stress(ledger) == []

    def test_the_stress_cost_is_six_bps(self) -> None:
        assert trade_costs.STRESS_COST_BPS == 6.0


class TestUnmeasuredRefuses:
    def test_no_ledger_refuses(self, tmp_path: Path) -> None:
        failures = _stress(tmp_path / "missing.json")
        assert len(failures) == 1 and "unmeasured" in failures[0]

    def test_a_reconstruction_is_not_realised_fills(self, tmp_path: Path) -> None:
        ledger = _realized_ledger(tmp_path / "t.json", raw_up=0.0025, raw_down=-0.0005, cost=0.0)
        data = json.loads(ledger.read_text())
        data["evidence_kind"] = "reconstructed_from_oos_probabilities"
        ledger.write_text(json.dumps(data))
        failures = _stress(ledger)
        assert len(failures) == 1 and "unmeasured" in failures[0]

    def test_a_ledger_for_another_artifact_refuses(self, tmp_path: Path) -> None:
        ledger = _realized_ledger(tmp_path / "t.json", raw_up=0.0025, raw_down=-0.0005, cost=0.0)
        failures = vm.live_cost_stress_failures(evidence_path=ledger, artifact_sha256="c" * 64)
        assert len(failures) == 1 and "unmeasured" in failures[0]

    def test_no_measured_cost_refuses(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(trade_costs, "measured_cost_bps", lambda *a, **k: None)
        ledger = _realized_ledger(tmp_path / "t.json", raw_up=0.0025, raw_down=-0.0005, cost=0.0)
        failures = _stress(ledger)
        assert len(failures) == 1 and "unmeasured" in failures[0]

    def test_an_unreadable_registry_refuses(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(vm, "_REGISTRY", tmp_path / "no_registry.json")
        failures = vm.live_cost_stress_failures()
        assert len(failures) == 1 and "registry" in failures[0]

    def test_the_committed_model_is_refused(self) -> None:
        """The shipped ledger is a reconstruction, so it cannot clear a live check."""
        assert vm.live_cost_stress_failures() != []


class TestTheLiveOrderGateRunsIt:
    """Through ``api.trading._check_live_deployment_gates`` (needs the web stack)."""

    @pytest.fixture
    def trading(self, monkeypatch: pytest.MonkeyPatch):
        pytest.importorskip("fastapi")
        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "oanda")
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setattr(
            trading_mod,
            "_read_oos_meta",
            lambda: {"ci_mode": False, "sharpe_gate": {"gate_passed": True, "n_trades": 650, "se": 0.05}},
        )
        monkeypatch.setattr(vm, "verify", lambda **_k: [])
        return trading_mod

    def test_a_stress_failure_blocks_a_live_order(self, trading, monkeypatch: pytest.MonkeyPatch) -> None:
        from fastapi import HTTPException

        monkeypatch.setattr(vm, "live_cost_stress_failures", lambda **_k: ["loses money at the 6.00 bps stress"])
        with pytest.raises(HTTPException) as exc:
            trading._check_live_deployment_gates()
        assert exc.value.status_code == 503
        assert "6.00 bps" in exc.value.detail

    def test_a_check_that_cannot_run_blocks_a_live_order(self, trading, monkeypatch: pytest.MonkeyPatch) -> None:
        from fastapi import HTTPException

        def boom(**_k: object) -> list[str]:
            raise OSError("ledger unavailable")

        monkeypatch.setattr(vm, "live_cost_stress_failures", boom)
        with pytest.raises(HTTPException) as exc:
            trading._check_live_deployment_gates()
        assert exc.value.status_code == 503
        assert "stress" in exc.value.detail

    def test_a_passing_stress_check_lets_the_other_gates_decide(self, trading, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[dict[str, object]] = []

        def passing(**kwargs: object) -> list[str]:
            calls.append(kwargs)
            return []

        monkeypatch.setattr(vm, "live_cost_stress_failures", passing)
        assert trading._check_live_deployment_gates() is None  # must not raise
        # The stress check was reached and passed; it did not pass by being skipped.
        assert len(calls) == 1

    def test_paper_orders_are_not_affected(self, trading, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("BROKER_TYPE", "paper")

        def forbidden(**_k: object) -> list[str]:
            pytest.fail("the paper path must not run the live check")

        monkeypatch.setattr(vm, "live_cost_stress_failures", forbidden)
        trading._check_live_deployment_gates()
