"""Unconfirmed STP actions must not allow a potentially crossing order."""

from unittest.mock import MagicMock

import pytest

from execution.engine import ExecutionEngine, ExecutionRequest


def _request(side):
    return ExecutionRequest(symbol="XAUUSD", side=side, quantity=1, order_type="LIMIT", price=2000)


def test_default_stp_blocks_cross_instead_of_claiming_to_cancel_resting_order():
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._stp = None
    assert engine._check_self_trade(_request("BUY")) is None
    reason = engine._check_self_trade(_request("SELL"))
    assert reason is not None and "SELF_TRADE_PREVENTION" in reason
    assert len(engine._stp.resting_orders["XAUUSD"]) == 1


@pytest.mark.parametrize("action", ["cancel", "cancel_both", "reject", "decrement", "unknown"])
def test_every_detected_action_blocks_without_registering_new_order(action):
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._stp = MagicMock()
    engine._stp.check_self_trade.return_value = {"action": action, "allow_new": True}
    reason = engine._check_self_trade(_request("BUY"))
    assert reason is not None and "SELF_TRADE_PREVENTION" in reason
    engine._stp.add_resting_order.assert_not_called()
