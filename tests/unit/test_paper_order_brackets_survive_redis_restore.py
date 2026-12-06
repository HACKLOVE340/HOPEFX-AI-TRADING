# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A paper order's bracket record survives the Redis snapshot round-trip.

``PaperTradingBroker.place_order`` records on the order whether the caller
asked for a stop loss / take profit (``brackets_requested``) and whether the
broker applied it (``brackets_applied``). With Redis configured, every account
operation runs through ``invoke_consistent``, which restores the book from the
Redis snapshot before the operation — so a field the snapshot does not carry is
lost the moment anything else touches the account.

Found by hosted CI (which has a real ``redis:7`` service on localhost):
``test_mcc_orders_carry_a_stop_loss.py::TestThePaperBrokerStoresTheStop`` read
``brackets_requested=False`` on an order that was sent with a stop and whose
position carried it, because ``get_positions`` restored the order from a
snapshot without the two fields. Locally, with no Redis, the same test passed.
"""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.unit


def _broker(redis, namespace):
    from brokers.paper_trading import PaperTradingBroker
    from execution.redis_state import RedisStateStore

    broker = PaperTradingBroker(
        config={"initial_balance": 100_000, "slippage_model": "zero"},
        user_id="alice",
        namespace=namespace,
    )
    broker._redis_state = RedisStateStore(redis, namespace=namespace, state_ttl=None)
    asyncio.run(broker.connect())
    broker.update_market_price("XAUUSD", 2000)
    return broker


@pytest.mark.parametrize(
    ("stop_loss", "take_profit", "requested"),
    [(1980.0, None, True), (None, 2050.0, True), (1980.0, 2050.0, True), (None, None, False)],
)
def test_the_bracket_record_survives_a_restore(stop_loss, take_profit, requested):
    fakeredis = pytest.importorskip("fakeredis")
    from brokers.base import OrderSide, OrderType

    redis = fakeredis.FakeStrictRedis()
    broker = _broker(redis, f"brackets-{requested}-{stop_loss}-{take_profit}")

    order = broker.invoke_consistent(
        "place_order",
        "XAUUSD",
        OrderSide.BUY,
        OrderType.MARKET,
        1.0,
        stop_loss=stop_loss,
        take_profit=take_profit,
    )
    assert order.brackets_requested is requested
    assert order.brackets_applied is True

    # Any further account operation restores the book from the snapshot.
    broker.invoke_consistent("get_positions")
    restored = broker.orders[order.id]
    assert restored is not order, "the order was not restored from Redis, so this test proved nothing"
    assert restored.brackets_requested is requested
    assert restored.brackets_applied is True


def test_a_new_broker_instance_sees_the_bracket_record():
    fakeredis = pytest.importorskip("fakeredis")
    from brokers.base import OrderSide, OrderType

    redis = fakeredis.FakeStrictRedis()
    first = _broker(redis, "brackets-restart")
    order = first.invoke_consistent("place_order", "XAUUSD", OrderSide.SELL, OrderType.MARKET, 1.0, stop_loss=2020.0)

    second = _broker(redis, "brackets-restart")
    restored = second.orders[order.id]
    assert restored.brackets_requested is True
    assert restored.brackets_applied is True


def test_a_legacy_record_without_the_fields_restores_as_not_recorded():
    """An order saved before the fields existed must not be invented as protected."""
    fakeredis = pytest.importorskip("fakeredis")
    from brokers.base import OrderSide, OrderType

    redis = fakeredis.FakeStrictRedis()
    first = _broker(redis, "brackets-legacy")
    order = first.invoke_consistent("place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0, stop_loss=1980.0)

    # Rewrite the stored order as an older snapshot wrote it: no bracket fields.
    import json

    key = f"{first._redis_state._order_prefix}{order.id}"
    raw = json.loads(redis.get(key))
    assert raw.get("brackets_requested") is True, "the snapshot did not carry the field this test removes"
    raw.pop("brackets_requested")
    raw.pop("brackets_applied", None)
    redis.set(key, json.dumps(raw))

    second = _broker(redis, "brackets-legacy")
    restored = second.orders[order.id]
    assert restored.brackets_requested is False
    assert restored.brackets_applied is False
