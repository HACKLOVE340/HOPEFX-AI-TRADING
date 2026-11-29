"""RISKSTATE-001b: an invalid equity reading must halt the RiskManager.

DrawdownTracker.update fails CLOSED on NaN/inf/non-positive equity (it returns
total_breach=True), but RiskManager.update_equity discarded that result, so the
manager kept trading on a reading its own tracker refused.
"""

from __future__ import annotations

import math

import pytest

from risk.manager import RiskConfig, RiskManager

BAD = [math.nan, math.inf, -math.inf, -100.0, 0.0]


@pytest.fixture()
def rm(tmp_path, monkeypatch):
    m = RiskManager(RiskConfig(), halt_state_file=tmp_path / "halt.json")
    m.update_equity(100_000.0)
    assert not m.kill_switch_active
    return m


@pytest.mark.parametrize("equity", BAD)
def test_invalid_equity_halts(rm, equity):
    rm.update_equity(equity)
    assert rm.kill_switch_active
    assert "invalid_equity" in (rm._halt_reason or "")


@pytest.mark.parametrize("equity", BAD)
def test_invalid_equity_halts_without_a_tracker(rm, equity):
    rm._dd_tracker = None
    rm.update_equity(equity)
    assert rm.kill_switch_active
    assert "invalid_equity" in (rm._halt_reason or "")


@pytest.mark.parametrize("equity", [math.nan, math.inf])
def test_invalid_equity_does_not_corrupt_state(rm, equity):
    peak = rm._state.peak_equity
    rm.update_equity(equity)
    assert rm._state.peak_equity == peak
    assert math.isfinite(rm._state.account_equity)


def test_tracker_breach_on_valid_equity_halts(rm):
    class _Breach:
        total_breach = True
        daily_breach = False
        total_drawdown_pct = 0.5
        daily_drawdown_pct = 0.0

    class _Tracker:
        current_total_dd = 0.0

        def update(self, equity, balance=None):
            return _Breach()

    rm._dd_tracker = _Tracker()
    rm.update_equity(100_000.0)
    assert rm.kill_switch_active
    assert "drawdown_tracker" in (rm._halt_reason or "")


def test_valid_equity_does_not_halt(rm):
    rm.update_equity(100_500.0)
    assert not rm.kill_switch_active
