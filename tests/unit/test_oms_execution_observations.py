# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Confirmed external execution changes the book without ordering again."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from decimal import Decimal

from execution.oms import OMS, OrderStatus


class TestOMSExecutionObservations(unittest.TestCase):
    def setUp(self):
        self.oms = OMS()
        self.values = {
            "status": "PARTIAL",
            "order_id": "broker-1",
            "symbol": "XAUUSD",
            "side": "BUY",
            "quantity": Decimal("0.01"),
            "filled_quantity": Decimal("0.004"),
            "fill_price": Decimal(2001),
            "request_id": "request-1",
        }

    def record(self, **overrides):
        return self.oms.record_execution_fill(**(self.values | overrides))

    def test_cumulative_updates_do_not_add_quantities_twice(self):
        first = self.record()
        self.record(filled_quantity=Decimal("0.007"), fill_price=Decimal(2002))
        final = self.record(filled_quantity=Decimal("0.01"), fill_price=Decimal(2003))
        self.assertIs(first, final)
        self.assertEqual(final.filled_quantity, Decimal("0.01"))
        self.assertEqual(final.avg_fill_price, Decimal(2003))
        self.assertEqual(final.status, OrderStatus.FILLED)
        self.assertEqual(len(self.oms.orders), 1)
        self.assertEqual(len(self.oms.order_history), 3)
        self.assertEqual(self.oms.get_order_book("XAUUSD")["bids"], [])

    def test_identical_observation_is_idempotent(self):
        first = self.record()
        second = self.record()
        self.assertIs(first, second)
        self.assertEqual(first.filled_quantity, Decimal("0.004"))
        self.assertEqual(len(self.oms.order_history), 1)
        self.assertEqual(len(self.oms.get_order_book("XAUUSD")["bids"]), 1)

    def test_conflicts_cannot_replace_observed_exposure(self):
        first = self.record()
        for changes in (
            {"symbol": "EURUSD"},
            {"side": "SELL"},
            {"request_id": "request-2"},
            {"quantity": Decimal("0.02")},
            {"fill_price": Decimal(2002)},
            {"filled_quantity": Decimal("0.003")},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    self.record(**changes)
                self.assertIs(self.oms.orders["broker-1"], first)
                self.assertEqual(first.filled_quantity, Decimal("0.004"))
                self.assertEqual(first.avg_fill_price, Decimal(2001))
                self.assertEqual(len(self.oms.order_history), 1)

    def test_invalid_measurements_do_not_mutate_empty_book(self):
        for field in ("quantity", "filled_quantity", "fill_price"):
            for value in (
                True,
                1.0,
                Decimal(0),
                Decimal(-1),
                Decimal("NaN"),
                Decimal("Infinity"),
            ):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        self.record(**{field: value})
                    self.assertEqual(self.oms.orders, {})
                    self.assertEqual(self.oms.order_history, [])

    def test_real_overfill_is_recorded_and_flagged(self):
        order = self.record(filled_quantity=Decimal("0.012"))
        self.assertEqual(order.quantity, Decimal("0.01"))
        self.assertEqual(order.filled_quantity, Decimal("0.012"))
        self.assertEqual(order.metadata["overfill_quantity"], "0.002")
        self.assertEqual(order.status, OrderStatus.FILLED)
        self.assertEqual(self.oms.get_order_book("XAUUSD")["bids"], [])

    def test_real_limit_price_breach_is_observed_without_new_exit_orders(self):
        callback_effects = []
        self.oms.register_callback(
            OrderStatus.FILLED, lambda *args: callback_effects.append("exit")
        )
        order = self.record(
            order_type="LIMIT", price=Decimal(2000), filled_quantity=Decimal("0.01")
        )
        self.assertEqual(order.avg_fill_price, Decimal(2001))
        self.assertEqual(order.status, OrderStatus.FILLED)
        self.assertEqual(callback_effects, [])
        self.assertEqual(len(self.oms.orders), 1)

    def test_existing_submission_identity_requires_reconciliation(self):
        original = self.oms.create_order(
            id="broker-1", symbol="XAUUSD", quantity=Decimal("0.01")
        )
        with self.assertRaises(ValueError):
            self.record()
        self.assertIs(self.oms.orders["broker-1"], original)
        self.assertEqual(original.status, OrderStatus.CREATED)
        self.assertEqual(original.filled_quantity, Decimal(0))

    def test_terminal_underfill_does_not_invent_working_remainder(self):
        order = self.record(status="FILLED")
        self.assertEqual(order.filled_quantity, Decimal("0.004"))
        self.assertEqual(order.status, OrderStatus.FILLED)
        self.assertEqual(self.oms.get_order_book("XAUUSD")["bids"], [])
        self.assertTrue(order.metadata["reconciliation_required"])

    def test_status_only_terminal_progression_keeps_measured_quantity(self):
        self.record()
        final = self.record(status="FILLED")
        self.assertEqual(final.filled_quantity, Decimal("0.004"))
        self.assertEqual(final.status, OrderStatus.FILLED)
        self.assertEqual(len(self.oms.order_history), 2)
        self.assertEqual(self.oms.get_order_book("XAUUSD")["bids"], [])

    def test_terminal_observation_cannot_regress_to_partial(self):
        original = self.record(status="FILLED")
        with self.assertRaises(ValueError):
            self.record(status="PARTIAL")
        self.assertEqual(original.status, OrderStatus.FILLED)
        self.assertEqual(len(self.oms.order_history), 1)

    def test_local_delta_fill_cannot_mutate_external_observation(self):
        order = self.record()
        callbacks = []
        self.oms.register_callback(
            OrderStatus.FILLED, lambda *args: callbacks.append("exit")
        )
        self.assertFalse(
            self.oms.fill_order("broker-1", Decimal("0.006"), Decimal(2002))
        )
        self.assertEqual(order.filled_quantity, Decimal("0.004"))
        self.assertEqual(order.avg_fill_price, Decimal(2001))
        self.assertEqual(len(self.oms.order_history), 1)
        self.assertEqual(callbacks, [])

    def test_local_cancel_and_expiry_do_not_fabricate_broker_outcomes(self):
        order = self.record()
        order.expires_at = datetime(2000, 1, 1, tzinfo=timezone.utc)
        self.assertFalse(self.oms.cancel_order(order.id))
        self.oms.expire_orders()
        self.assertEqual(order.status, OrderStatus.PARTIALLY_FILLED)
        self.assertEqual(order.filled_quantity, Decimal("0.004"))
        self.assertEqual(len(self.oms.order_history), 1)
        self.assertEqual(len(self.oms.get_order_book("XAUUSD")["bids"]), 1)

    def test_invalid_status_or_price_preserves_existing_observation(self):
        original = self.record()
        for changes in (
            {"status": "SUBMITTED"},
            {"status": "REJECTED"},
            {"price": Decimal("NaN")},
            {"price": Decimal(0)},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    self.record(**changes)
                self.assertIs(self.oms.orders["broker-1"], original)
                self.assertEqual(original.filled_quantity, Decimal("0.004"))
                self.assertEqual(original.status, OrderStatus.PARTIALLY_FILLED)
                self.assertEqual(len(self.oms.order_history), 1)
