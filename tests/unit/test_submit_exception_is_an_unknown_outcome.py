# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""F0-04J / OMS-AUD-04: an exception after the order was sent is an UNKNOWN outcome.

``ExecutionEngine._submit_and_process`` mapped any exception from the broker call
to ``ExecutionStatus.ERROR``, and ``OrderManagementSystem`` mapped it to
``OrderStatus.REJECTED``. Both read as "nothing happened", but a timeout or a
reset after the venue accepted the order means a position may exist. The engine
now reports ``UNKNOWN`` and latches: it refuses further orders until an operator
clears the latch after reconciling. The OMS moves the order to
``SUBMISSION_UNKNOWN`` (an existing state) and keeps it reconcilable.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest

from tests.unit.test_execution_engine import (  # noqa: F401 -- autouse fixtures, same order-flow setup
    _data_layer_reports_safe,
    _static_price_offline_demo,
)

pytestmark = pytest.mark.unit


def _engine(broker):
    from execution.engine import ExecutionEngine
    from tests.unit.test_execution_engine import _bounded_market_request, _make_risk_manager

    engine = ExecutionEngine(broker, _make_risk_manager())
    # The overridden in-memory broker is deliberately classified as unverified;
    # these tests exercise error outcomes after explicit confirmation.
    engine._live_mode_confirmed = True
    return engine, _bounded_market_request


def _raising_broker():
    from tests.unit.test_execution_engine import _ConnectedPaperBroker

    class _Raising(_ConnectedPaperBroker):
        calls = 0

        def place_order(self, symbol, side, order_type, quantity, price=None, stop_price=None, **kwargs):
            type(self).calls += 1
            raise TimeoutError("read timed out after the request was written")

    return _Raising()


def test_a_submit_exception_is_unknown_not_error():
    from execution.engine import ExecutionStatus

    async def run():
        engine, req = _engine(_raising_broker())
        await engine.start()
        return await engine.execute(req())

    report = asyncio.run(run())
    assert report.status == ExecutionStatus.UNKNOWN
    assert "SUBMISSION_UNKNOWN" in report.message
    assert report.success is False


def test_broker_exception_latch_cannot_be_cleared_without_proven_quiescence():
    from execution.engine import ExecutionStatus

    broker = _raising_broker()

    async def run():
        engine, req = _engine(broker)
        await engine.start()
        first = await engine.execute(req())
        calls_after_first = type(broker).calls
        second = await engine.execute(req())
        calls_after_second = type(broker).calls
        cleared = engine.clear_submission_unknown(first.request_id, operator="ops", reason="reconciled: no order")
        third = await engine.execute(req())
        return first, second, calls_after_first, calls_after_second, cleared, third

    first, second, c1, c2, cleared, third = asyncio.run(run())
    assert first.status == ExecutionStatus.UNKNOWN
    assert second.status == ExecutionStatus.BLOCKED
    assert "SUBMISSION_UNKNOWN" in second.message
    assert c2 == c1, "an order was sent while the previous outcome was unknown"
    assert cleared is False
    assert type(broker).calls == c2, "an unverified worker must not be bypassed"
    assert third.status == ExecutionStatus.BLOCKED


def test_clearing_needs_the_right_request_id_and_an_operator():
    broker = _raising_broker()

    async def run():
        engine, req = _engine(broker)
        await engine.start()
        first = await engine.execute(req())
        wrong = engine.clear_submission_unknown("not-that-one", operator="ops", reason="x")
        anonymous = engine.clear_submission_unknown(first.request_id, operator="", reason="x")
        return wrong, anonymous, engine.submission_unknown is not None

    wrong, anonymous, still = asyncio.run(run())
    assert wrong is False and anonymous is False and still is True


def test_the_oms_marks_a_submit_exception_submission_unknown():
    from execution.oms import Order, OrderLifecycleManager, OrderStatus

    class _Broker:
        async def place_order(self, _payload):
            raise ConnectionResetError("reset after send")

    oms = OrderLifecycleManager(broker=_Broker())
    oms._broker = _Broker()
    order = Order(symbol="XAUUSD", side="BUY", order_type="MARKET", quantity=Decimal("1"))
    order.status = OrderStatus.PENDING_NEW
    oms.orders[order.id] = order
    asyncio.run(oms._async_submit(order))
    assert order.status == OrderStatus.SUBMISSION_UNKNOWN
    assert order.id in oms.active_orders, "an unknown order must stay visible to reconciliation"
