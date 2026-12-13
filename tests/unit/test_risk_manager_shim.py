# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0
"""
tests/unit/test_risk_manager_shim.py
Coverage tests for risk/risk_manager.py — the backwards-compat shim.
"""

from __future__ import annotations

import logging
import sys
import types

import pytest

from risk.risk_manager import RiskManager


class _RecordingSwitch:
    """Stands in for the process-wide kill switch so a test never engages it."""

    def __init__(self) -> None:
        self.activations: list[str] = []

    def is_active(self) -> bool:
        return bool(self.activations)

    def activate(self, reason: str = "") -> None:
        self.activations.append(reason)


@pytest.fixture(autouse=True)
def global_switch(monkeypatch):
    """`_halt_trading` fires `kill_switch.get_kill_switch()`; isolate it."""
    switch = _RecordingSwitch()
    fake = types.ModuleType("kill_switch")
    fake.get_kill_switch = lambda: switch  # type: ignore[attr-defined]
    fake.kill_switch = switch  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "kill_switch", fake)
    return switch


class TestRiskManagerShim:
    def test_instantiation(self):
        rm = RiskManager()
        assert rm is not None

    def test_activate_kill_switch(self, global_switch):
        rm = RiskManager()
        assert rm.activate_kill_switch("test reason") is None
        status = rm.get_status()
        assert status["halt"] is True
        assert status["halt_reason"] == "test reason"
        assert rm._trading_halted is True
        # The halt reaches the process-wide switch, tagged as the manager's.
        assert global_switch.activations == ["risk_manager:test reason"]

    def test_activate_kill_switch_default_reason(self, global_switch):
        rm = RiskManager()
        rm.activate_kill_switch()
        assert rm.get_status()["halt"] is True
        assert rm.get_status()["halt_reason"] == "manual"
        assert global_switch.activations == ["risk_manager:manual"]

    def test_deactivate_kill_switch(self, tmp_path):
        state_file = tmp_path / "halt_state.json"
        rm = RiskManager(halt_state_file=state_file)
        rm.activate_kill_switch("halt")
        assert state_file.exists(), "a halt must survive a restart"
        rm.deactivate_kill_switch("reset")
        status = rm.get_status()
        assert status["halt"] is False
        assert status["halt_reason"] == ""
        assert rm._trading_halted is False
        assert not state_file.exists(), "a resume clears the persisted halt"

    def test_deactivate_default_reason(self, caplog):
        rm = RiskManager()
        rm.activate_kill_switch("halt")
        with caplog.at_level(logging.INFO, logger="risk.risk_manager"):
            rm.deactivate_kill_switch()
        assert rm.get_status()["halt"] is False
        assert rm.get_status()["halt_reason"] == ""
        assert "Kill switch deactivated via RiskManager: manual reset" in caplog.text

    def test_activate_propagates_to_app_module(self, monkeypatch):
        """Covers the sys.modules app propagation branch."""
        import sys

        class FakeKS:
            activated = False

            def activate(self, reason=""):
                self.activated = True

        class FakeApp:
            kill_switch = FakeKS()

        monkeypatch.setitem(sys.modules, "app", FakeApp())
        rm = RiskManager()
        rm.activate_kill_switch("propagate test")
        assert FakeApp.kill_switch.activated

    def test_activate_no_app_module(self, monkeypatch, global_switch):
        """Covers the branch where app module is not in sys.modules."""
        import sys

        monkeypatch.delitem(sys.modules, "app", raising=False)
        monkeypatch.delitem(sys.modules, "run", raising=False)
        rm = RiskManager()
        assert rm.activate_kill_switch("no app") is None
        # With no app loaded the manager still halts itself and the module switch.
        assert rm.get_status()["halt"] is True
        assert rm.get_status()["halt_reason"] == "no app"
        assert global_switch.activations == ["risk_manager:no app"]

    def test_is_subclass_of_base(self):
        from risk.manager import RiskManager as Base

        assert issubclass(RiskManager, Base)
