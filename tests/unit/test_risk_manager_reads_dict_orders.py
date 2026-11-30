"""K2: RiskManager.assess / size_order read dict orders with getattr.

A dict has no attributes, so `{"symbol": "EURUSD", "direction": "short", ...}`
was assessed as XAU_USD, long, confidence 0.0 whatever its keys said. Now a
Mapping is read by key -- side through core.side.normalise_side -- and an order
with no symbol or no recognisable side is refused, never defaulted.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def _rm():
    from risk.manager import RiskManager

    return RiskManager(initial_balance=100_000.0)


def test_a_dict_order_is_assessed_for_its_own_symbol_and_side():
    a = _rm().assess({"symbol": "EURUSD", "direction": "short", "confidence": 0.9, "probability": 0.8})
    assert a.symbol == "EURUSD"
    assert a.direction == "short"


@pytest.mark.parametrize("side_key", ["side", "action"])
def test_side_and_action_keys_are_read_too(side_key):
    a = _rm().assess({"symbol": "EURUSD", side_key: "SELL", "confidence": 0.9})
    assert a.direction == "short"


@pytest.mark.parametrize(
    "order",
    [
        {"direction": "long", "confidence": 0.9},  # no symbol
        {"symbol": "XAUUSD", "confidence": 0.9},  # no side
        {"symbol": "XAUUSD", "direction": "sideways"},
        {"symbol": "XAUUSD", "direction": "long", "side": "SELL"},  # conflict
    ],
)
def test_an_undescribable_dict_order_is_refused(order):
    rm = _rm()
    a = rm.assess(order)
    assert a.approved is False and a.reason.startswith("order_unreadable")
    sized = rm.size_order(order)
    assert sized.quantity == 0 and "order_unreadable" in sized.reason


def test_size_order_reads_the_dict_keys():
    sized = _rm().size_order({"symbol": "EURUSD", "direction": "short", "confidence": 0.9, "probability": 0.8})
    assert sized.symbol == "EURUSD" and sized.direction == "short"
