# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A child order's broker reply is believed only when it is a real fill.

`AlgoOrder._submit_child` is where an execution algorithm learns what the broker
did. Before these tests, removing each of its refusals left every test in the
execution files green: a zero fill price, a zero filled quantity, a rejection
recorded as a fill, and a child below the minimum size all went unchallenged.
These tests inject exactly those replies.
"""

from __future__ import annotations

import pytest

from execution.algo_orders import ALGO_MIN_CHILD_SIZE, TWAPOrder

pytestmark = pytest.mark.unit


def _broker(reply=None, *, raises: BaseException | None = None):
    calls: list[dict] = []

    async def submit(**kwargs):
        calls.append(kwargs)
        if raises is not None:
            raise raises
        return reply

    submit.calls = calls  # type: ignore[attr-defined]
    return submit


def _order(broker) -> TWAPOrder:
    return TWAPOrder(
        symbol="XAUUSD",
        side="BUY",
        total_quantity=10.0,
        duration_seconds=60.0,
        num_slices=10,
        broker_submit_fn=broker,
    )


async def test_a_real_fill_is_recorded_on_the_order():
    order = _order(_broker({"success": True, "fill_price": 2000.0, "filled_quantity": 1.0}))
    child = await order._submit_child(1.0)
    assert child is not None
    assert child.status == "filled"
    assert order.filled_quantity == pytest.approx(1.0)
    assert order.avg_fill_price == pytest.approx(2000.0)


async def test_a_zero_fill_price_is_refused_and_not_recorded():
    order = _order(_broker({"success": True, "fill_price": 0.0, "filled_quantity": 1.0}))
    child = await order._submit_child(1.0)
    assert child.status == "rejected"
    assert order.filled_quantity == 0.0


async def test_a_zero_filled_quantity_is_refused_and_not_recorded():
    order = _order(_broker({"success": True, "fill_price": 2000.0, "filled_quantity": 0.0}))
    child = await order._submit_child(1.0)
    assert child.status == "rejected"
    assert order.filled_quantity == 0.0


async def test_a_rejection_is_not_recorded_as_a_fill_even_with_a_price():
    # The broker said no. A price in the reply must not turn that into a fill.
    order = _order(_broker({"success": False, "fill_price": 2000.0, "filled_quantity": 1.0}))
    child = await order._submit_child(1.0)
    assert child.status == "rejected"
    assert order.filled_quantity == 0.0


async def test_a_child_below_the_minimum_size_is_never_sent():
    broker = _broker({"success": True, "fill_price": 2000.0, "filled_quantity": 1.0})
    order = _order(broker)
    child = await order._submit_child(ALGO_MIN_CHILD_SIZE / 10)
    assert child is None
    assert broker.calls == []


async def test_a_broker_error_marks_the_child_and_records_nothing():
    order = _order(_broker(raises=ConnectionError("broker down")))
    child = await order._submit_child(1.0)
    assert child.status == "error"
    assert order.filled_quantity == 0.0
