# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Shared paper quote truth and first-tick mark propagation."""

from __future__ import annotations

import copy
import os
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from brokers.factory import BrokerFactory
from brokers.paper_trading import PaperTradingBroker
from execution.position_tracker import Position, PositionTracker
from hopefx_engine import HopeFXEngine


class TickRecorder:
    def __init__(self):
        self.ticks = {}

    def update_last_tick(self, symbol, tick):
        self.ticks[symbol] = tick


class SharedSnapshot:
    def __init__(self):
        self.payload = {}

    @contextmanager
    def account_lock(self):
        yield

    def load_balance(self):
        return self.payload.get("balance")

    def load_state_on_boot(self):
        return {key: copy.deepcopy(self.payload.get(key, [])) for key in ("orders", "positions", "market_state")}

    def load_paper_trades(self):
        return copy.deepcopy(self.payload.get("trades", []))

    def load_equity_history(self):
        return copy.deepcopy(self.payload.get("equity_history", []))

    def save_account_snapshot(self, **payload):
        self.payload = copy.deepcopy(payload)


class SharedPaperTickBridgeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        env = patch.dict(
            os.environ,
            {"APP_ENV": "test", "API_WORKERS": "1", "PAPER_SLIPPAGE_MODEL": "zero"},
        )
        env.start()
        self.addCleanup(env.stop)
        self.broker = PaperTradingBroker(user_id="tick-bridge", seed=1)
        self.broker._redis_state = None
        self.engine = HopeFXEngine.__new__(HopeFXEngine)
        self.engine.broker_name = "paper"
        self.engine.trading_mode = "paper"
        self.engine._broker = self.broker
        self.engine._risk_manager = None
        self.engine._dl_orchestrator = None
        self.engine._ohlcv_window = {}
        self.engine._current_bar_time = {}
        self.engine._current_bar = {}
        self.engine._execution_engine = TickRecorder()
        self.engine._position_tracker = PositionTracker()
        self.engine._min_bars = 100

    async def test_startup_connects_canonical_paper_broker(self):
        self.assertFalse(self.broker.connected)
        with patch.object(BrokerFactory, "create_broker", return_value=self.broker):
            await self.engine._init_broker()
        self.assertIs(self.engine._broker, self.broker)
        self.assertTrue(self.broker.connected)

    async def test_first_tick_marks_broker_and_position_before_bar_closes(self):
        await self.broker.connect()
        await self.engine._position_tracker.add_position(
            Position(
                id="order-1", symbol="XAU/USD", side="long", quantity=0.01, entry_price=2000.0, current_price=2000.0
            )
        )
        await self.engine._on_tick("XAU/USD", 2009.9, 2010.1, 2010.0)
        self.assertTrue(self.broker.has_live_price("XAU/USD"))
        self.assertEqual(self.broker.market_prices["XAU/USD"], 2010.0)
        self.assertEqual(self.engine._position_tracker.get_position("order-1").current_price, 2010.0)
        self.assertAlmostEqual(self.engine._position_tracker.get_position("order-1").unrealized_pnl, 0.1)
        tick = self.engine._execution_engine.ticks["XAU/USD"]
        self.assertEqual((tick.bid, tick.ask, tick.mid), (2009.9, 2010.1, 2010.0))
        self.assertIsNotNone(tick.timestamp)
        self.assertEqual(len(self.engine._ohlcv_window["XAU_USD"]), 0)

    async def test_seed_table_is_not_promoted_into_a_fresh_quote(self):
        self.assertFalse(self.broker.has_live_price("XAUUSD"))
        self.engine._on_tick = AsyncMock()
        await self.engine._poll_symbol("XAUUSD")
        self.engine._on_tick.assert_not_awaited()
        self.assertFalse(self.broker.has_live_price("XAUUSD"))

    async def test_bad_tick_cannot_touch_mark_cache_or_training_window(self):
        await self.broker.connect()
        for bid, ask, mid in ((float("nan"), 2000.2, 2000.1), (2001.0, 2000.0, 2000.5), (0.0, 2000.0, 1000.0)):
            with self.subTest(bid=bid, ask=ask, mid=mid):
                await self.engine._on_tick("XAU/USD", bid, ask, mid)
                self.assertFalse(self.broker.has_live_price("XAU/USD"))
                self.assertEqual(self.engine._execution_engine.ticks, {})
                self.assertEqual(self.engine._ohlcv_window, {})

    async def test_broker_and_tracker_reflect_mark_then_bracket_close(self):
        await self.broker.connect()
        await self.engine._on_tick("XAU/USD", 1999.9, 2000.1, 2000.0)
        order = await self.broker.place_market_order("XAU/USD", "BUY", 0.01, stop_loss=1990.0, take_profit=2020.0)
        self.assertEqual(len(self.broker.positions), 1)
        await self.engine._position_tracker.add_position(
            Position(
                id=order.id,
                symbol="XAU/USD",
                side="long",
                quantity=order.filled_quantity,
                entry_price=order.average_price,
                current_price=order.average_price,
                stop_loss=1990.0,
                take_profit=2020.0,
            )
        )
        await self.engine._on_tick("XAU/USD", 2009.9, 2010.1, 2010.0)
        account = await self.broker.get_account_info()
        self.assertEqual(account.balance, 10000.0)
        self.assertGreater(account.equity, account.balance)
        self.assertAlmostEqual(
            self.engine._position_tracker.get_position(order.id).unrealized_pnl,
            (2010.0 - order.average_price) * 0.01,
        )
        await self.engine._on_tick("XAU/USD", 2024.9, 2025.1, 2025.0)
        account = await self.broker.get_account_info()
        self.assertEqual(account.positions_count, 0)
        self.assertGreater(account.balance, 10000.0)
        self.assertEqual(len(self.broker._closed_trades), 1)
        self.assertEqual(self.engine._position_tracker.get_all_positions(), [])
        self.assertEqual(self.broker._last_observed_closures, ())

    async def test_disconnected_multiworker_paper_startup_refuses(self):
        self.assertFalse(self.broker.connected)
        with (
            patch.dict(os.environ, {"API_WORKERS": "2"}),
            patch.object(BrokerFactory, "create_broker", return_value=self.broker),
            self.assertRaisesRegex(RuntimeError, "Paper broker connection refused"),
        ):
            await self.engine._init_broker()
        self.assertFalse(self.broker.connected)

    async def test_stale_polled_tick_cannot_be_retimestamped_or_mark_positions(self):
        await self.broker.connect()
        stamp = datetime.now(timezone.utc) - timedelta(minutes=10)
        stale = SimpleNamespace(symbol="XAUUSD", bid=1999.9, ask=2000.1, mid=2000.0, timestamp=stamp)
        self.broker._latest_ticks["XAUUSD"] = stale
        await self.engine._poll_symbol("XAUUSD")
        self.assertFalse(self.broker.has_live_price("XAUUSD"))
        self.assertEqual(self.engine._execution_engine.ticks, {})
        self.assertEqual(self.engine._ohlcv_window, {})

    async def test_stale_enrichment_cannot_launder_old_price_as_fresh(self):
        await self.broker.connect()
        old = datetime.now(timezone.utc) - timedelta(minutes=10)
        dl = SimpleNamespace(
            symbol="XAUUSD",
            bid=2008.9,
            ask=2009.1,
            mid=2009.0,
            spread=0.2,
            timestamp=old,
            is_valid=lambda: True,
        )
        self.engine._dl_orchestrator = SimpleNamespace(get_latest_tick=lambda: dl)
        await self.engine._on_tick("XAU/USD", 1999.9, 2000.1, 2000.0)
        tick = self.engine._execution_engine.ticks["XAU/USD"]
        self.assertEqual((tick.mid, tick.bid, tick.ask), (2000.0, 1999.9, 2000.1))
        self.assertEqual(self.broker.market_prices["XAU/USD"], 2000.0)

    async def test_wrong_symbol_enrichment_cannot_change_paper_mark(self):
        await self.broker.connect()
        dl = SimpleNamespace(
            symbol="XAGUSD",
            bid=2008.9,
            ask=2009.1,
            mid=2009.0,
            spread=0.2,
            timestamp=datetime.now(timezone.utc),
            is_valid=lambda: True,
        )
        self.engine._dl_orchestrator = SimpleNamespace(get_latest_tick=lambda: dl)
        await self.engine._on_tick("XAU/USD", 1999.9, 2000.1, 2000.0)
        self.assertEqual(self.broker.market_prices["XAU/USD"], 2000.0)

    async def test_stale_source_cannot_be_laundered_by_fresh_enrichment(self):
        await self.broker.connect()
        dl = SimpleNamespace(
            symbol="XAUUSD",
            bid=2008.9,
            ask=2009.1,
            mid=2009.0,
            spread=0.2,
            timestamp=datetime.now(timezone.utc),
            is_valid=lambda: True,
        )
        self.engine._dl_orchestrator = SimpleNamespace(get_latest_tick=lambda: dl)
        await self.engine._on_tick(
            "XAU/USD",
            1999.9,
            2000.1,
            2000.0,
            datetime.now(timezone.utc) - timedelta(minutes=10),
        )
        self.assertFalse(self.broker.has_live_price("XAU/USD"))
        self.assertEqual(self.engine._execution_engine.ticks, {})

    async def test_fresh_enrichment_preserves_source_timestamp(self):
        await self.broker.connect()
        stamp = datetime.now(timezone.utc) - timedelta(seconds=30)
        dl = SimpleNamespace(
            symbol="XAUUSD",
            bid=2008.9,
            ask=2009.1,
            mid=2009.0,
            spread=0.2,
            timestamp=stamp,
            is_valid=lambda: True,
        )
        self.engine._dl_orchestrator = SimpleNamespace(get_latest_tick=lambda: dl)
        await self.engine._on_tick("XAU/USD", 1999.9, 2000.1, 2000.0)
        tick = self.engine._execution_engine.ticks["XAU/USD"]
        self.assertEqual((tick.mid, tick.bid, tick.ask), (2009.0, 2008.9, 2009.1))
        self.assertEqual(tick.timestamp, stamp)

    async def test_older_tick_cannot_settle_position_opened_after_newer_tick(self):
        await self.broker.connect()
        now = datetime.now(timezone.utc)
        await self.engine._on_tick("XAU/USD", 1999.9, 2000.1, 2000.0, now)
        await self.broker.place_market_order("XAU/USD", "BUY", 0.01, stop_loss=1990.0, take_profit=2020.0)
        await self.engine._on_tick("XAU/USD", 2024.9, 2025.1, 2025.0, now - timedelta(seconds=1))
        self.assertEqual(len(self.broker.positions), 1)
        self.assertEqual(self.broker.market_prices["XAU/USD"], 2000.0)

    async def test_replayed_equal_timestamp_cannot_settle_new_position(self):
        await self.broker.connect()
        now = datetime.now(timezone.utc)
        await self.engine._on_tick("XAU/USD", 1999.9, 2000.1, 2000.0, now)
        await self.broker.place_market_order("XAU/USD", "BUY", 0.01, stop_loss=1990.0, take_profit=2020.0)
        await self.engine._on_tick("XAU/USD", 2024.9, 2025.1, 2025.0, now)
        self.assertEqual(len(self.broker.positions), 1)

    async def test_cached_enrichment_does_not_mask_newer_protective_quote(self):
        await self.broker.connect()
        dl = SimpleNamespace(
            symbol="XAUUSD",
            bid=2018.9,
            ask=2019.1,
            mid=2019.0,
            spread=0.2,
            timestamp=datetime.now(timezone.utc) - timedelta(seconds=30),
            is_valid=lambda: True,
        )
        self.engine._dl_orchestrator = SimpleNamespace(get_latest_tick=lambda: dl)
        await self.engine._on_tick("XAU/USD", 2018.9, 2019.1, 2019.0)
        await self.broker.place_market_order("XAU/USD", "BUY", 0.01, stop_loss=1990.0, take_profit=2020.0)
        await self.engine._on_tick("XAU/USD", 2024.9, 2025.1, 2025.0)
        self.assertEqual(len(self.broker.positions), 0)

    async def test_brackets_use_executable_liquidation_side(self):
        for opening, price, should_close in (
            ("BUY", (2019.9, 2020.1, 2020.0), False),
            ("BUY", (2020.0, 2020.2, 2020.1), True),
            ("BUY", (1989.9, 1990.1, 1990.0), True),
            ("SELL", (1979.9, 1980.1, 1980.0), False),
            ("SELL", (1979.8, 1980.0, 1979.9), True),
            ("SELL", (2009.9, 2010.1, 2010.0), True),
        ):
            with self.subTest(opening=opening, price=price):
                broker = PaperTradingBroker(user_id=f"bracket-{opening}-{price}", seed=1)
                broker._redis_state = None
                await broker.connect()
                start = SimpleNamespace(
                    symbol="XAU/USD", bid=1999.9, ask=2000.1, mid=2000.0, timestamp=datetime.now(timezone.utc)
                )
                self.assertTrue(broker.observe_tick(start))
                await broker.place_market_order(
                    "XAU/USD",
                    opening,
                    0.01,
                    stop_loss=1990.0 if opening == "BUY" else 2010.0,
                    take_profit=2020.0 if opening == "BUY" else 1980.0,
                )
                next_tick = SimpleNamespace(
                    symbol="XAU/USD",
                    bid=price[0],
                    ask=price[1],
                    mid=price[2],
                    timestamp=datetime.now(timezone.utc) + timedelta(milliseconds=1),
                )
                self.assertTrue(broker.observe_tick(next_tick))
                self.assertEqual(len(broker.positions) == 0, should_close)

    async def test_invalid_falsy_source_timestamp_is_not_retimestamped(self):
        await self.broker.connect()
        for stamp in (0, False):
            with self.subTest(stamp=stamp):
                await self.engine._on_tick("XAU/USD", 1999.9, 2000.1, 2000.0, stamp)
                self.assertFalse(self.broker.has_live_price("XAU/USD"))

    async def test_opposite_side_tracker_exposure_is_not_deleted_by_broker_close(self):
        await self.broker.connect()
        await self.engine._on_tick("XAU/USD", 1999.9, 2000.1, 2000.0)
        await self.broker.place_market_order("XAU/USD", "BUY", 0.01, stop_loss=1990.0, take_profit=2020.0)
        await self.engine._position_tracker.add_position(
            Position(
                id="unrelated-short",
                symbol="XAU/USD",
                side="short",
                quantity=0.01,
                entry_price=2000.0,
                current_price=2000.0,
            )
        )
        await self.engine._on_tick("XAU/USD", 2024.9, 2025.1, 2025.0)
        self.assertEqual(len(self.broker.positions), 0)
        self.assertIsNotNone(self.engine._position_tracker.get_position("unrelated-short"))
        self.assertEqual(len(self.broker._last_observed_closures), 1)

    async def test_same_side_unrelated_tracker_exposure_is_not_deleted(self):
        await self.broker.connect()
        await self.engine._on_tick("XAU/USD", 1999.9, 2000.1, 2000.0)
        order = await self.broker.place_market_order("XAU/USD", "BUY", 0.01, stop_loss=1990.0, take_profit=2020.0)
        await self.engine._position_tracker.add_position(
            Position(
                id="unrelated-long",
                symbol="XAU/USD",
                side="long",
                quantity=0.01,
                entry_price=order.average_price,
                current_price=order.average_price,
            )
        )
        await self.engine._on_tick("XAU/USD", 2024.9, 2025.1, 2025.0)
        self.assertEqual(len(self.broker.positions), 0)
        self.assertIsNotNone(self.engine._position_tracker.get_position("unrelated-long"))
        self.assertEqual(len(self.broker._last_observed_closures), 1)

    async def test_account_query_cannot_apply_bad_external_feed_quote(self):
        await self.broker.connect()
        now = datetime.now(timezone.utc)
        self.assertTrue(
            self.broker.observe_tick(
                SimpleNamespace(symbol="XAU/USD", bid=1999.9, ask=2000.1, mid=2000.0, timestamp=now)
            )
        )
        await self.broker.place_market_order("XAU/USD", "BUY", 0.01, stop_loss=1990.0, take_profit=2020.0)
        invalid = SimpleNamespace(
            symbol="XAGUSD",
            bid=2025.1,
            ask=2024.9,
            mid=2025.0,
            timestamp=now + timedelta(milliseconds=1),
        )
        self.broker.set_price_feed(SimpleNamespace(get_last_price=lambda _symbol: invalid))
        account = await self.broker.get_account_info()
        self.assertEqual(account.positions_count, 1)
        self.assertEqual(self.broker.market_prices["XAU/USD"], 2000.0)

    async def test_account_query_cannot_roll_mark_back_to_stale_feed(self):
        await self.broker.connect()
        now = datetime.now(timezone.utc)
        self.assertTrue(
            self.broker.observe_tick(
                SimpleNamespace(symbol="XAU/USD", bid=1999.9, ask=2000.1, mid=2000.0, timestamp=now)
            )
        )
        await self.broker.place_market_order("XAU/USD", "BUY", 0.01, stop_loss=1990.0, take_profit=2020.0)
        self.broker._latest_ticks.clear()
        stale = SimpleNamespace(
            symbol="XAU/USD",
            bid=2024.9,
            ask=2025.1,
            mid=2025.0,
            timestamp=now - timedelta(minutes=10),
        )
        self.broker.set_price_feed(SimpleNamespace(get_last_price=lambda _symbol: stale))
        account = await self.broker.get_account_info()
        self.assertEqual(account.positions_count, 1)
        self.assertEqual(self.broker.market_prices["XAU/USD"], 2000.0)

    async def test_bad_external_feed_cannot_supply_directional_fill_quote(self):
        await self.broker.connect()
        now = datetime.now(timezone.utc)
        self.assertTrue(
            self.broker.observe_tick(
                SimpleNamespace(symbol="XAU/USD", bid=1999.9, ask=2000.1, mid=2000.0, timestamp=now)
            )
        )
        invalid = SimpleNamespace(
            symbol="XAGUSD",
            bid=1900.9,
            ask=1901.1,
            mid=1901.0,
            timestamp=now + timedelta(milliseconds=1),
        )
        self.broker.set_price_feed(SimpleNamespace(get_last_price=lambda _symbol: invalid))
        order = await self.broker.place_market_order("XAU/USD", "BUY", 0.01)
        self.assertEqual(order.average_price, 2000.1)

    async def test_direct_paper_tick_rejects_boolean_quote(self):
        await self.broker.connect()
        invalid = SimpleNamespace(
            symbol="XAU/USD",
            bid=True,
            ask=2.0,
            mid=1.5,
            timestamp=datetime.now(timezone.utc),
        )
        self.assertFalse(self.broker.observe_tick(invalid))
        self.assertFalse(self.broker.has_live_price("XAU/USD"))

    async def test_query_time_bracket_close_reconciles_on_next_engine_tick(self):
        await self.broker.connect()
        now = datetime.now(timezone.utc)
        await self.engine._on_tick("XAU/USD", 1999.9, 2000.1, 2000.0, now)
        order = await self.broker.place_market_order("XAU/USD", "BUY", 0.01, stop_loss=1990.0, take_profit=2020.0)
        await self.engine._position_tracker.add_position(
            Position(
                id=order.id,
                symbol="XAU/USD",
                side="long",
                quantity=0.01,
                entry_price=order.average_price,
                current_price=order.average_price,
            )
        )
        target = SimpleNamespace(
            symbol="XAU/USD",
            bid=2024.9,
            ask=2025.1,
            mid=2025.0,
            timestamp=now + timedelta(milliseconds=1),
        )
        self.broker.set_price_feed(SimpleNamespace(get_last_price=lambda _symbol: target))
        account = await self.broker.get_account_info()
        self.assertEqual(account.positions_count, 0)
        self.assertIsNotNone(self.engine._position_tracker.get_position(order.id))
        self.broker.set_price_feed(None)
        await self.engine._on_tick(
            "XAU/USD",
            2025.9,
            2026.1,
            2026.0,
            now + timedelta(milliseconds=2),
        )
        self.assertIsNone(self.engine._position_tracker.get_position(order.id))
        self.assertEqual(self.broker._last_observed_closures, ())

    async def test_tracker_close_without_a_position_keeps_closure_pending(self):
        await self.broker.connect()
        now = datetime.now(timezone.utc)
        await self.engine._on_tick("XAU/USD", 1999.9, 2000.1, 2000.0, now)
        order = await self.broker.place_market_order("XAU/USD", "BUY", 0.01, stop_loss=1990.0, take_profit=2020.0)
        await self.engine._position_tracker.add_position(
            Position(
                id=order.id,
                symbol="XAU/USD",
                side="long",
                quantity=0.01,
                entry_price=order.average_price,
                current_price=order.average_price,
            )
        )
        tracker = self.engine._position_tracker
        self.engine._risk_manager = SimpleNamespace(notify_position_closed=unittest.mock.Mock())
        with patch.object(tracker, "close_position", new_callable=AsyncMock, return_value=None):
            await self.engine._on_tick(
                "XAU/USD",
                2024.9,
                2025.1,
                2025.0,
                now + timedelta(milliseconds=1),
            )
        self.assertEqual(len(self.broker._last_observed_closures), 1)
        self.assertIsNotNone(tracker.get_position(order.id))
        self.engine._risk_manager.notify_position_closed.assert_not_called()

    async def test_replaced_tracker_position_cannot_acknowledge_broker_close(self):
        await self.broker.connect()
        now = datetime.now(timezone.utc)
        await self.engine._on_tick("XAU/USD", 1999.9, 2000.1, 2000.0, now)
        order = await self.broker.place_market_order("XAU/USD", "BUY", 0.01, stop_loss=1990.0, take_profit=2020.0)
        await self.engine._position_tracker.add_position(
            Position(
                id=order.id,
                symbol="XAU/USD",
                side="long",
                quantity=0.01,
                entry_price=order.average_price,
                current_price=order.average_price,
            )
        )
        tracker = self.engine._position_tracker
        replacement = Position(
            id=order.id,
            symbol="XAU/USD",
            side="long",
            quantity=0.01,
            entry_price=order.average_price,
            current_price=order.average_price,
        )
        self.engine._risk_manager = SimpleNamespace(notify_position_closed=unittest.mock.Mock())
        original_close = tracker.close_position

        async def replace_before_close(*args, **kwargs):
            tracker.positions[order.id] = replacement
            return await original_close(*args, **kwargs)

        with patch.object(tracker, "close_position", side_effect=replace_before_close):
            await self.engine._on_tick(
                "XAU/USD",
                2024.9,
                2025.1,
                2025.0,
                now + timedelta(milliseconds=1),
            )
        self.assertIs(tracker.get_position(order.id), replacement)
        self.assertEqual(len(self.broker._last_observed_closures), 1)
        self.engine._risk_manager.notify_position_closed.assert_not_called()

    async def test_changed_tracker_exposure_cannot_acknowledge_broker_close(self):
        await self.broker.connect()
        now = datetime.now(timezone.utc)
        await self.engine._on_tick("XAU/USD", 1999.9, 2000.1, 2000.0, now)
        order = await self.broker.place_market_order("XAU/USD", "BUY", 0.01, stop_loss=1990.0, take_profit=2020.0)
        await self.engine._position_tracker.add_position(
            Position(
                id=order.id,
                symbol="XAU/USD",
                side="long",
                quantity=0.01,
                entry_price=order.average_price,
                current_price=order.average_price,
            )
        )
        tracker = self.engine._position_tracker
        original_close = tracker.close_position

        async def alter_before_close(*args, **kwargs):
            tracker.positions[order.id].quantity = 0.02
            return await original_close(*args, **kwargs)

        with patch.object(tracker, "close_position", side_effect=alter_before_close):
            await self.engine._on_tick(
                "XAU/USD",
                2024.9,
                2025.1,
                2025.0,
                now + timedelta(milliseconds=1),
            )
        self.assertIsNotNone(tracker.get_position(order.id))
        self.assertEqual(len(self.broker._last_observed_closures), 1)

    async def test_other_worker_committed_close_reaches_matching_tracker(self):
        store = SharedSnapshot()
        self.broker._redis_state = store
        await self.broker.connect()
        now = datetime.now(timezone.utc)
        await self.engine._on_tick("XAU/USD", 1999.9, 2000.1, 2000.0, now)
        order = await self.broker.place_market_order("XAU/USD", "BUY", 0.01, stop_loss=1990.0, take_profit=2020.0)
        await self.engine._position_tracker.add_position(
            Position(
                id=order.id,
                symbol="XAU/USD",
                side="long",
                quantity=0.01,
                entry_price=order.average_price,
                current_price=order.average_price,
            )
        )
        with patch.object(PaperTradingBroker, "_init_redis_state"):
            other = PaperTradingBroker(user_id="tick-bridge", seed=1)
        other._redis_state = store
        self.assertTrue(await other.connect())
        self.assertTrue(
            other.observe_tick(
                SimpleNamespace(
                    symbol="XAU/USD",
                    bid=2024.9,
                    ask=2025.1,
                    mid=2025.0,
                    timestamp=now + timedelta(milliseconds=1),
                )
            )
        )
        self.assertEqual(len(store.payload["trades"]), 1)
        self.assertEqual(self.broker._last_observed_closures, ())
        self.assertIsNotNone(self.engine._position_tracker.get_position(order.id))

        await self.engine._on_tick(
            "XAU/USD",
            2025.9,
            2026.1,
            2026.0,
            now + timedelta(milliseconds=2),
        )
        self.assertIsNone(self.engine._position_tracker.get_position(order.id))
        self.assertEqual(len(store.payload["trades"]), 1)
