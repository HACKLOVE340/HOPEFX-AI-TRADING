"""The default engine STP must not trust caller-provided account labels."""

import pytest

from execution.engine import ExecutionEngine, ExecutionRequest


@pytest.mark.parametrize(
    "first_account,first_metadata,second_account,second_metadata",
    [
        ("same", {"account_id": "a"}, "same", {"account_id": "b"}),
        ("a", {}, "b", {"account_id": "b"}),
        ("a", {}, "b", {}),
    ],
)
def test_crossing_orders_are_blocked_even_when_account_labels_differ(
    first_account, first_metadata, second_account, second_metadata
):
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._stp = None
    first = ExecutionRequest(
        symbol="XAUUSD",
        side="BUY",
        quantity=1,
        order_type="LIMIT",
        price=2000,
        account_id=first_account,
        metadata=first_metadata,
    )
    second = ExecutionRequest(
        symbol="XAUUSD",
        side="SELL",
        quantity=1,
        order_type="LIMIT",
        price=2000,
        account_id=second_account,
        metadata=second_metadata,
    )
    assert engine._check_self_trade(first) is None
    reason = engine._check_self_trade(second)
    assert reason is not None and "SELF_TRADE_PREVENTION" in reason
