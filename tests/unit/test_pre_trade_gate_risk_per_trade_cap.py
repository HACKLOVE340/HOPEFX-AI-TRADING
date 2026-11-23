# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`PreTradeGate._check_risk_per_trade` refuses a trade whose notional risk is over the cap.

The existing tests in ``test_risk_pre_trade_gate_full.py`` accept either
``RISK_PER_TRADE`` or ``POSITION_SIZE`` as the refusal, so with this check removed
they still passed: the position-size check refused first. Injected on a copied tree
(``scripts/mutation_probe.py``), removing this check passed all 240 pre-trade gate
tests. These tests call the check directly, so no other check can refuse first.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from risk import pre_trade_gate
from risk.pre_trade_gate import GateOrder, PreTradeGate, TradeBlockedError

pytestmark = pytest.mark.unit

EQUITY = 10_000.0


def _gate(equity: float = EQUITY) -> PreTradeGate:
    rm = MagicMock()
    rm.current_equity = equity
    return PreTradeGate(rm)


def _order(quantity: float, price: float, stop_loss: float | None) -> GateOrder:
    return GateOrder(
        symbol="XAUUSD",
        side="BUY",
        quantity=quantity,
        price=price,
        stop_loss=stop_loss,
        take_profit=None,
        strategy_id="test_strategy",
    )


@pytest.fixture(autouse=True)
def _one_percent_cap(monkeypatch):
    monkeypatch.setattr(pre_trade_gate, "_MAX_RISK_PCT_PER_TRADE", 0.01)


def test_risk_over_the_cap_is_refused_with_its_own_reason_code():
    # 1.5 units x |2000 - 1900| = 150 USD of risk, against a cap of 1% of 10,000 = 100 USD.
    gate = _gate()
    with pytest.raises(TradeBlockedError) as exc_info:
        gate._check_risk_per_trade(_order(quantity=1.5, price=2000.0, stop_loss=1900.0))
    assert exc_info.value.reason_code == "RISK_PER_TRADE_CAP"
    assert exc_info.value.checks_failed == ["risk_per_trade_cap"]


def test_risk_exactly_at_the_cap_is_allowed():
    # The refusal is strictly greater-than: 1 unit x 100 USD = 100 USD == cap.
    gate = _gate()
    gate._check_risk_per_trade(_order(quantity=1.0, price=2000.0, stop_loss=1900.0))


def test_without_a_stop_loss_the_full_notional_is_the_risk():
    # 0.1 units x 2000 = 200 USD of notional risk, over the 100 USD cap.
    gate = _gate()
    with pytest.raises(TradeBlockedError) as exc_info:
        gate._check_risk_per_trade(_order(quantity=0.1, price=2000.0, stop_loss=None))
    assert exc_info.value.reason_code == "RISK_PER_TRADE_CAP"


def test_a_small_stop_distance_keeps_a_large_position_under_the_cap():
    # 10 units x |2000 - 1995| = 50 USD of risk, under the cap.
    gate = _gate()
    gate._check_risk_per_trade(_order(quantity=10.0, price=2000.0, stop_loss=1995.0))


def test_no_usable_equity_refuses_the_check():
    # This passed ("cannot check — pass") until an unreadable balance stopped
    # meaning that the 1% cap does not apply.
    rm = MagicMock()
    rm.current_equity = None
    rm.current_balance = None
    rm.initial_balance = None
    with pytest.raises(TradeBlockedError) as exc_info:
        PreTradeGate(rm)._check_risk_per_trade(_order(quantity=100.0, price=2000.0, stop_loss=None))
    assert exc_info.value.reason_code == "BALANCE_UNMEASURED"
