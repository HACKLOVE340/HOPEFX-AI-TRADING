# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""An unsupported order lookup must not make a healthy venue look unavailable."""

from __future__ import annotations

import unittest
from typing import cast

from brokers.base import BrokerConnector
from brokers.manager import BrokerCapabilityError, BrokerManager


class _OrderlessBroker:
    def is_connected(self) -> bool:
        return True


class _UnimplementedBroker(_OrderlessBroker):
    def get_order(self, order_id: str) -> None:
        raise NotImplementedError("order lookup pending venue verification")


class _NoncallableBroker(_OrderlessBroker):
    get_order = None


class _FailingBroker(_OrderlessBroker):
    def get_order(self, order_id: str) -> None:
        raise OSError("venue unavailable")


class TestBrokerOrderCapability(unittest.TestCase):
    def test_unsupported_lookup_does_not_trip_failover(self) -> None:
        # Six requests cross the manager's five-failure failover threshold.
        for broker in (_OrderlessBroker(), _NoncallableBroker(), _UnimplementedBroker()):
            with self.subTest(broker=type(broker).__name__):
                manager = BrokerManager(primary_broker_name="oanda")
                manager.register("oanda", cast(BrokerConnector, broker))
                manager.register("paper", cast(BrokerConnector, _OrderlessBroker()))
                manager.set_active("oanda")
                for _ in range(6):
                    try:
                        manager.get_order("123")
                    except BrokerCapabilityError as exc:
                        self.assertRegex(str(exc), "oanda.*get_order")
                    except (AttributeError, NotImplementedError) as exc:
                        self.fail(f"capability gap leaked as a broker failure: {exc}")
                    else:
                        self.fail("unsupported lookup reported success")
                self.assertEqual(manager._consecutive_failures["oanda"], 0)
                self.assertIsNone(manager._last_errors["oanda"])
                self.assertEqual(manager.get_active_broker_name(), "oanda")

    def test_real_lookup_failure_still_counts_against_venue(self) -> None:
        manager = BrokerManager(primary_broker_name="oanda")
        manager.register("oanda", cast(BrokerConnector, _FailingBroker()))
        manager.set_active("oanda")
        with self.assertRaisesRegex(OSError, "venue unavailable"):
            manager.get_order("123")
        self.assertEqual(manager._consecutive_failures["oanda"], 1)


if __name__ == "__main__":
    unittest.main()
