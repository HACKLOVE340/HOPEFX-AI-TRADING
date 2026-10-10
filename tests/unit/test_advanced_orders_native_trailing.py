"""Native broker trailing stops in AdvancedOrderManager.submit_trailing_stop.

When the broker can hold the trail itself, the order is placed there and tagged
with the broker's id. When the broker refuses, the order must not be lost: it
falls back to in-memory trailing and says so in `native_broker_support`.
"""

from __future__ import annotations

import pytest

from execution.advanced_orders import AdvancedOrderManager


class _NativeTrailBroker:
    """Broker that can hold a trailing stop natively.

    The adapter detects native support from `place_trailing_stop` and reads the
    broker's `order_id` from the returned mapping.
    """

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[dict] = []

    async def place_trailing_stop(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("broker rejected trailing stop")
        return {"order_id": "trail-native-1"}


@pytest.mark.asyncio
async def test_native_trailing_stop_is_placed_at_the_broker():
    broker = _NativeTrailBroker()
    manager = AdvancedOrderManager()
    await manager.start(broker=broker)
    order_id = await manager.submit_trailing_stop("pos-1", "XAU/USD", "SELL", 1.0, 50.0)
    order = manager.get_order(order_id)

    assert order is not None
    assert order["native_broker_support"] is True
    assert order["broker_order_id"] == "trail-native-1"
    assert order["state"] == "active"
    assert broker.calls, "the broker must receive the trailing stop"


@pytest.mark.asyncio
async def test_refused_native_trailing_stop_falls_back_to_in_memory():
    broker = _NativeTrailBroker(fail=True)
    manager = AdvancedOrderManager()
    await manager.start(broker=broker)
    manager._latest_prices["XAU/USD"] = 2350.0
    order_id = await manager.submit_trailing_stop("pos-1", "XAU/USD", "BUY", 1.0, 50.0)
    order = manager.get_order(order_id)

    # Not lost: still active, tracked in memory, and honest that the broker did not hold it.
    assert order is not None
    assert order["state"] == "active"
    assert order["native_broker_support"] is False
    assert order["lowest_price"] == 2350.0
