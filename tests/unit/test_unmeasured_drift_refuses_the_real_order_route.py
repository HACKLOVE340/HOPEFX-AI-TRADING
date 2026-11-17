# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""OD-04 held through the gate a real order actually passes through.

Testing `RiskManager.validate_trade` proves the POLICY. It does not prove the
policy is REACHED: `PreTradeGate.check` runs twelve checks in a fail-fast
sequence, and `validate_trade` is the eighth. A refusal produced correctly but
swallowed, or never asked for because an earlier check raised, would leave the
policy true, unit-tested, and inert — the exact failure mode this audit keeps
finding.

So these drive `PreTradeGate.check` with a `GateOrder`, the object
`TradeExecutor` and `brain` construct, and assert the order is blocked with the
drift reason named.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def manager():
    from risk.manager import RiskManager

    m = RiskManager()
    m._config.max_open_positions = 5
    m._state.account_equity = 100_000.0
    m._state.open_positions = 0
    for attr in ("_halt", "_trading_halted"):
        if hasattr(m, attr):
            setattr(m, attr, False)
    return m


@pytest.fixture(autouse=True)
def _paper(monkeypatch):
    for var in ("FEATURE_LIVE_TRADING", "OANDA_ENVIRONMENT", "OANDA_PRACTICE", "TRADING_MODE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("BROKER_TYPE", "paper")


def _detector(monkeypatch, status: str):
    detector = MagicMock()
    detector.get_all_drift.return_value = {
        "drift_reports": [{"model": "XAU_USD_xgb", "status": status}],
        "total": 1,
    }
    detector.get_drift_report.return_value = {"model": "XAU_USD_xgb", "status": status}
    import risk.manager as rm

    monkeypatch.setattr(rm, "_DRIFT_HOOKS", {"detector": lambda: detector})
    return detector


def _gate(manager):
    from risk.pre_trade_gate import PreTradeGate

    return PreTradeGate(manager)


def _order():
    from risk.pre_trade_gate import GateOrder

    # Sized to pass every OTHER gate, so a refusal here can only be the drift
    # policy. A 1.0 lot with no stop tripped the 1% risk cap first, which would
    # have made these tests pass for the wrong reason.
    return GateOrder(
        symbol="XAUUSD", side="BUY", quantity=0.05, price=2000.0, stop_loss=1998.0
    )


def test_live_blocks_an_unmeasured_model_at_the_gate(manager, monkeypatch):
    from risk.pre_trade_gate import TradeBlockedError

    monkeypatch.setenv("FEATURE_LIVE_TRADING", "true")
    _detector(monkeypatch, "warming_up")

    with pytest.raises(TradeBlockedError) as caught:
        _gate(manager).check(_order())

    assert "model_drift" in str(caught.value), caught.value


def test_paper_passes_the_same_unmeasured_state_through_the_gate(manager, monkeypatch):
    _detector(monkeypatch, "warming_up")
    result = _gate(manager).check(_order())
    assert result is not None


def test_detected_drift_blocks_the_gate_in_paper_too(manager, monkeypatch):
    from risk.pre_trade_gate import TradeBlockedError

    _detector(monkeypatch, "drift_detected")
    with pytest.raises(TradeBlockedError) as caught:
        _gate(manager).check(_order())
    assert "model_drift" in str(caught.value), caught.value


def test_a_stable_live_model_passes_the_gate(manager, monkeypatch):
    monkeypatch.setenv("FEATURE_LIVE_TRADING", "true")
    _detector(monkeypatch, "stable")
    assert _gate(manager).check(_order()) is not None


def test_the_drift_check_is_listed_among_those_that_passed(manager, monkeypatch):
    """A pass must be attributable, not merely the absence of an exception."""
    _detector(monkeypatch, "stable")
    result = _gate(manager).check(_order())
    passed = getattr(result, "checks_passed", result)
    assert any("validate_trade" in str(name) or "drift" in str(name) for name in passed)
