"""RISK-GATE-001: a pre-trade check the risk manager cannot measure must refuse.

PreTradeGate passed CVaR when the risk manager had no ``check_cvar_pre_trade``
and passed position state when it had no ``position_state_unknown``. An
unmeasured check is not a passed check.
"""

from __future__ import annotations

import pytest

from risk.manager import RiskManager
from risk.pre_trade_gate import PreTradeGate, TradeBlockedError


class _Bare:
    """A risk manager implementing neither contract."""


def test_cvar_unmeasured_refuses():
    gate = PreTradeGate(_Bare())
    with pytest.raises(TradeBlockedError) as exc:
        gate._check_cvar()
    assert exc.value.reason_code == "CVAR_UNMEASURED"


def test_position_state_unmeasured_refuses():
    gate = PreTradeGate(_Bare())
    with pytest.raises(TradeBlockedError) as exc:
        gate._check_position_state()
    assert exc.value.reason_code == "POSITION_STATE_UNMEASURED"


def test_real_risk_manager_implements_both():
    assert callable(getattr(RiskManager, "position_state_unknown", None))
    assert callable(getattr(RiskManager, "check_cvar_pre_trade", None))
