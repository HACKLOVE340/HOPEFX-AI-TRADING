"""Market and stop orders have no executable limit price for STP."""

import pytest

from execution.engine import ExecutionEngine, ExecutionRequest


def _request(side, order_type, price):
    kwargs = {"symbol": "XAUUSD", "side": side, "quantity": 1, "order_type": order_type, "price": price}
    if order_type == "STOP":
        kwargs["stop_price"] = 2000
    return ExecutionRequest(**kwargs)


@pytest.mark.parametrize("unbounded_type", ["MARKET", "STOP"])
@pytest.mark.parametrize("unbounded_first", [True, False])
@pytest.mark.parametrize("unbounded_side", ["BUY", "SELL"])
def test_market_and_stop_are_conservative_regardless_of_indicative_price(
    unbounded_type, unbounded_first, unbounded_side
):
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._stp = None
    other = "SELL" if unbounded_side == "BUY" else "BUY"
    # The indicative price would make the pair appear not to cross if
    # mistakenly treated as a limit price.
    indicative = 1900 if unbounded_side == "BUY" else 2100
    unbounded = _request(unbounded_side, unbounded_type, indicative)
    limit = _request(other, "LIMIT", 2000)
    first, second = (unbounded, limit) if unbounded_first else (limit, unbounded)
    assert engine._check_self_trade(first) is None
    reason = engine._check_self_trade(second)
    assert reason is not None and "SELF_TRADE_PREVENTION" in reason


def test_non_crossing_limit_orders_remain_distinct():
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._stp = None
    assert engine._check_self_trade(_request("BUY", "LIMIT", 1900)) is None
    assert engine._check_self_trade(_request("SELL", "LIMIT", 2100)) is None


@pytest.mark.parametrize("side", ["BUY", "SELL"])
def test_unpriced_market_order_conflicts_with_opposing_market_order(side):
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._stp = None
    other = "SELL" if side == "BUY" else "BUY"
    assert engine._check_self_trade(_request(side, "MARKET", None)) is None
    reason = engine._check_self_trade(_request(other, "MARKET", None))
    assert reason is not None and "SELF_TRADE_PREVENTION" in reason
