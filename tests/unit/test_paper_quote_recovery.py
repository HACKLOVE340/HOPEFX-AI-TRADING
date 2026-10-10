# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Accepted quote evidence must survive account restore without becoming fresh.

The snapshot adapter replaces only unavailable Redis I/O. Broker acceptance,
fills, brackets, accounting, recovery and rollback execute production methods.
These tests do not certify a Redis server or a distributed lease.
"""

from __future__ import annotations

import asyncio
import copy
import os
import sys
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch

from brokers.paper_trading import PaperTradingBroker, StalePriceError
from execution.redis_state import RedisStateStore


class SnapshotAdapter:
    def __init__(self):
        self.payload = {}
        self.fail_commit = False
        self.commits = 0

    @contextmanager
    def account_lock(self):
        yield

    def load_balance(self):
        return self.payload.get("balance")

    def load_state_on_boot(self):
        result = {name: copy.deepcopy(self.payload.get(name, [])) for name in ("orders", "positions")}
        if "market_state" in self.payload:
            result["market_state"] = copy.deepcopy(self.payload["market_state"])
        return result

    def load_paper_trades(self):
        return copy.deepcopy(self.payload.get("trades", []))

    def load_equity_history(self):
        return copy.deepcopy(self.payload.get("equity_history", []))

    def save_account_snapshot(self, **payload):
        if self.fail_commit:
            raise OSError("injected snapshot write failure")
        self.payload = copy.deepcopy(payload)
        self.commits += 1


class PaperQuoteRecoveryTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(
            os.environ,
            {
                "APP_ENV": "test",
                "API_WORKERS": "1",
                "PAPER_SLIPPAGE_MODEL": "zero",
                "PAPER_RAISE_ON_STALE": "true",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        redis_init = patch.object(PaperTradingBroker, "_init_redis_state")
        redis_init.start()
        self.addCleanup(redis_init.stop)
        self.store = SnapshotAdapter()

    def broker(self):
        broker = PaperTradingBroker(user_id="recovery", seed=1)
        broker._redis_state = self.store
        return broker

    def connect(self, broker):
        self.assertTrue(asyncio.run(broker.connect()))

    def tick(self, mid=2000.0, stamp=None):
        return SimpleNamespace(
            symbol="XAUUSD",
            bid=mid - 0.1,
            ask=mid + 0.1,
            mid=mid,
            timestamp=stamp if stamp is not None else datetime.now(timezone.utc),
        )

    def open_long(self, broker):
        return asyncio.run(broker.place_market_order("XAUUSD", "BUY", 0.01, stop_loss=1990.0, take_profit=2020.0))

    def test_new_worker_can_fill_only_from_preserved_accepted_quote(self):
        first = self.broker()
        self.connect(first)
        stamp = datetime.now(timezone.utc) - timedelta(seconds=10)
        self.assertTrue(first.observe_tick(self.tick(stamp=stamp)))
        second = self.broker()
        self.connect(second)
        self.assertTrue(second.has_live_price("XAUUSD"))
        self.assertAlmostEqual(second._price_timestamps["XAUUSD"], stamp.timestamp(), places=6)
        order = self.open_long(second)
        self.assertAlmostEqual(order.average_price, 2000.1, places=8)

    def test_new_worker_cannot_settle_bracket_using_older_quote(self):
        first = self.broker()
        self.connect(first)
        stamp = datetime.now(timezone.utc)
        self.assertTrue(first.observe_tick(self.tick(stamp=stamp)))
        self.open_long(first)
        second = self.broker()
        self.connect(second)
        self.assertFalse(second.observe_tick(self.tick(2025.0, stamp - timedelta(seconds=1))))
        self.assertEqual(len(second.positions), 1)
        self.assertEqual(second._closed_trades, [])
        self.assertAlmostEqual(second.market_prices["XAUUSD"], 2000.0, places=8)

    def test_failed_tick_commit_restores_quote_and_drops_phantom_close(self):
        broker = self.broker()
        self.connect(broker)
        stamp = datetime.now(timezone.utc)
        self.assertTrue(broker.observe_tick(self.tick(stamp=stamp)))
        self.open_long(broker)
        self.store.fail_commit = True
        with self.assertRaisesRegex(OSError, "injected snapshot"):
            broker.observe_tick(self.tick(2025.0, stamp + timedelta(milliseconds=1)))
        self.assertEqual(len(broker.positions), 1)
        self.assertEqual(broker._closed_trades, [])
        self.assertEqual(broker._last_observed_closures, ())
        self.assertAlmostEqual(broker.market_prices["XAUUSD"], 2000.0, places=8)
        self.assertAlmostEqual(broker._price_timestamps["XAUUSD"], stamp.timestamp(), places=6)

    def test_corrupt_quote_metadata_refuses_restore_and_snapshot_write(self):
        broker = self.broker()
        self.connect(broker)
        self.assertTrue(broker.observe_tick(self.tick()))
        commits = self.store.commits
        self.store.payload["market_state"] = [
            {
                "symbol": "XAUUSD",
                "mid": 2000.0,
                "timestamp": True,
                "bid": 1999.9,
                "ask": 2000.1,
            }
        ]
        restored = self.broker()
        self.assertFalse(asyncio.run(restored.connect()))
        with self.assertRaisesRegex(RuntimeError, "restore incomplete"):
            restored.invoke_consistent("get_positions")
        self.assertEqual(self.store.commits, commits)

    def test_stale_restored_quote_cannot_be_refreshed_by_restore(self):
        first = self.broker()
        self.connect(first)
        self.assertTrue(first.observe_tick(self.tick()))
        old = datetime.now(timezone.utc) - timedelta(minutes=10)
        self.store.payload["market_state"] = [
            {
                "symbol": "XAUUSD",
                "mid": 2000.0,
                "timestamp": old.timestamp(),
                "bid": 1999.9,
                "ask": 2000.1,
            }
        ]
        second = self.broker()
        self.connect(second)
        self.assertFalse(second.has_live_price("XAUUSD"))
        self.assertIn("XAUUSD", second._price_timestamps)
        self.assertAlmostEqual(second._price_timestamps["XAUUSD"], old.timestamp(), places=6)
        with self.assertRaises(StalePriceError):
            self.open_long(second)
        self.assertEqual(second.positions, {})

    def test_legacy_snapshot_does_not_restore_seed_as_accepted_quote(self):
        self.store.payload = {"balance": 10000.0, "orders": [], "positions": []}
        broker = self.broker()
        self.connect(broker)
        self.assertFalse(broker.has_live_price("XAUUSD"))
        with self.assertRaises(StalePriceError):
            self.open_long(broker)
        self.assertEqual(broker.orders, {})

    def test_explicit_scalar_mark_is_preserved_without_inventing_bid_ask(self):
        first = self.broker()
        self.connect(first)
        first.update_market_price("XAUUSD", 2010.0)
        second = self.broker()
        self.connect(second)
        self.assertAlmostEqual(second.market_prices["XAUUSD"], 2010.0, places=8)
        self.assertEqual(second._latest_ticks, {})

    def test_empty_durable_quote_state_clears_a_warm_worker_cache(self):
        broker = self.broker()
        self.connect(broker)
        self.assertTrue(broker.observe_tick(self.tick()))
        self.store.payload["market_state"] = []
        broker.invoke_consistent("get_positions")
        self.assertFalse(broker.has_live_price("XAUUSD"))
        self.assertEqual(broker._latest_ticks, {})

    def test_corrupt_quote_state_cannot_leave_warm_quotes_visible(self):
        broker = self.broker()
        self.connect(broker)
        self.assertTrue(broker.observe_tick(self.tick()))
        self.store.payload["market_state"] = [None]
        with self.assertRaisesRegex(RuntimeError, "restore incomplete"):
            broker.invoke_consistent("get_positions")
        self.assertFalse(broker.has_live_price("XAUUSD"))

    def test_unreadable_market_snapshot_clears_warm_quote_evidence(self):
        broker = self.broker()
        self.connect(broker)
        self.assertTrue(broker.observe_tick(self.tick()))
        with (
            patch.object(self.store, "load_state_on_boot", side_effect=ValueError("bad snapshot JSON")),
            self.assertRaisesRegex(RuntimeError, "restore incomplete"),
        ):
            broker.invoke_consistent("get_positions")
        self.assertFalse(broker.has_live_price("XAUUSD"))

    def test_failed_acknowledgement_retains_prior_pending_closure(self):
        broker = self.broker()
        self.connect(broker)
        stamp = datetime.now(timezone.utc)
        self.assertTrue(broker.observe_tick(self.tick(stamp=stamp)))
        self.open_long(broker)
        self.assertTrue(broker.observe_tick(self.tick(2025.0, stamp + timedelta(milliseconds=1))))
        identity = broker._last_observed_closures[0].trade_id
        self.store.fail_commit = True
        with self.assertRaisesRegex(OSError, "injected snapshot"):
            broker.acknowledge_observed_closures({identity})
        self.assertEqual([item.trade_id for item in broker._last_observed_closures], [identity])

    def test_redis_snapshot_serialization_preserves_quote_evidence_for_new_worker(self):
        # Replace network I/O, retaining the real RedisStateStore serializer.
        values, pending = {}, []
        client, pipe, lock = MagicMock(), MagicMock(), MagicMock()
        lease = b"quote-recovery-test-lease"
        lock.local.token = lease
        lock.acquire.return_value = True
        client.lock.return_value = lock
        client.pipeline.return_value.__enter__.return_value = pipe
        client.get.side_effect = values.get
        client.smembers.return_value = set()
        client.hvals.return_value = []
        client.lrange.return_value = []
        pipe.get.return_value = lease
        pipe.smembers.return_value = set()
        pipe.set.side_effect = lambda key, value, **_kwargs: pending.append((key, value))
        pipe.execute.side_effect = lambda: (values.update(pending), pending.clear())
        # Redis is optional for this unit boundary check; no server is emulated.
        exceptions = ModuleType("redis.exceptions")
        exceptions.WatchError = type("WatchError", (Exception,), {})
        with patch.dict(sys.modules, {"redis.exceptions": exceptions}):
            first = self.broker()
            first._redis_state = RedisStateStore(client, namespace="wire", state_ttl=None)
            self.connect(first)
            stamp = datetime.now(timezone.utc) - timedelta(seconds=10)
            self.assertTrue(first.observe_tick(self.tick(stamp=stamp)))
            second = self.broker()
            second._redis_state = RedisStateStore(client, namespace="wire", state_ttl=None)
            self.connect(second)
            self.assertTrue(second.has_live_price("XAUUSD"))
            self.assertAlmostEqual(second._latest_ticks["XAUUSD"].ask, 2000.1, places=8)
            self.assertAlmostEqual(second._latest_ticks["XAUUSD"].timestamp.timestamp(), stamp.timestamp(), places=6)
