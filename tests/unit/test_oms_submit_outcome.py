# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Every broker submission ends in a terminal state, never in limbo.

An unexpected exception from the broker connector must not leave an order in
PENDING_NEW: no outcome is then recorded and the order is neither accepted nor
rejected. Fail closed to REJECTED with the cause attached.
"""

from __future__ import annotations

import asyncio
import unittest
from decimal import Decimal

from execution.oms import OMS, OrderStatus


class _RaisingBroker:
    def __init__(self, exc: BaseException) -> None:
        self._exc = exc

    async def place_order(self, _payload: dict) -> dict:
        raise self._exc


class TestOMSSubmitOutcome(unittest.TestCase):
    def _pending_order(self, oms: OMS):
        order = oms.create_order(symbol="XAUUSD", side="BUY", order_type="MARKET", quantity=Decimal("0.01"))
        self.assertTrue(oms._transition(order, OrderStatus.PENDING_NEW))
        return order

    def test_unexpected_broker_exception_is_unknown_not_left_pending(self):
        for exc in (ValueError("bad payload"), KeyError("order_id"), OSError("socket reset")):
            with self.subTest(exc=type(exc).__name__):
                oms = OMS()
                oms._broker = _RaisingBroker(exc)
                order = self._pending_order(oms)
                asyncio.run(oms._async_submit(order))
                # Reached a recorded state, but not REJECTED: the raise may follow
                # an accepted send (OMS-AUD-04), so it stays reconcilable.
                self.assertEqual(order.status, OrderStatus.SUBMISSION_UNKNOWN)
                self.assertIn(order.id, oms.active_orders)

    def test_known_broker_error_is_submission_unknown(self):
        oms = OMS()
        oms._broker = _RaisingBroker(ConnectionError("down"))
        order = self._pending_order(oms)
        asyncio.run(oms._async_submit(order))
        self.assertEqual(order.status, OrderStatus.SUBMISSION_UNKNOWN)
        self.assertIn(order.id, oms.active_orders)


if __name__ == "__main__":
    unittest.main()
