# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Shared paper decisions require measured canonical execution before fills.

The executor is a deterministic boundary double; the engine, request/report
contracts, broker type and persisted fill logger are production implementations.
"""

from __future__ import annotations

import sys
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from brokers.paper_trading import PaperTradingBroker
from execution.engine import ExecutionReport, ExecutionStatus
from execution.oms import OMS, OrderStatus
from execution.position_tracker import PositionTracker
from hopefx_engine import HopeFXEngine
from monitoring.trade_logger import TradeLogger


class ScriptedExecutor:
    def __init__(self, broker, report):
        self._broker = broker
        self.report = report
        self.requests = []
        self.ticks = {"XAUUSD": {"bid": 2000.0, "ask": 2000.3}}

    def update_last_tick(self, symbol, tick):
        self.ticks[symbol] = tick

    async def execute(self, request):
        self.requests.append(request)
        if isinstance(self.report, Exception):
            raise self.report
        return self.report


class TestSharedPaperExecutionTruth(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.engine = HopeFXEngine.__new__(HopeFXEngine)
        self.engine.trading_mode = "paper"
        self.engine.broker_name = "paper"
        self.engine.primary_symbol = "XAUUSD"
        # No network, Redis or model state is needed for this binding boundary.
        self.engine._broker = PaperTradingBroker.__new__(PaperTradingBroker)
        self.engine._position_tracker = PositionTracker()
        self.engine._oms = None
        self.opened = []
        self.engine._risk_manager = SimpleNamespace(
            size_order=lambda decision: SimpleNamespace(quantity=0.01, stop_loss_usd=1990.0, take_profit_usd=2020.0),
            notify_position_opened=self.opened.append,
        )
        self.engine._trade_logger = TradeLogger(Path(self.directory.name))
        self.decision = SimpleNamespace(action="long", confidence=0.9, reason="boundary")

    def executor(self, status=ExecutionStatus.FILLED, **values):
        report = ExecutionReport(
            request_id="request-1",
            status=status,
            order_id="paper-order-1",
            filled_quantity=0.004,
            average_price=2001.0,
        )
        for name, value in values.items():
            setattr(report, name, value)
        executor = ScriptedExecutor(self.engine._broker, report)
        self.engine._execution_engine = executor
        return executor

    async def run_decision(self):
        await self.engine._execute_decision(self.decision, 2000.0, "XAUUSD")

    def assert_no_fill(self):
        self.assertEqual(self.engine._trade_logger.read_fills(), [])
        self.assertEqual(self.opened, [])
        self.assertEqual(self.engine._position_tracker.get_all_positions(), [])

    async def test_unavailable_executor_never_fabricates_a_paper_fill(self):
        self.engine._execution_engine = None
        await self.run_decision()
        self.assert_no_fill()

    async def test_terminal_execution_outcomes_never_become_fills(self):
        for status in (
            ExecutionStatus.PENDING,
            ExecutionStatus.SUBMITTED,
            ExecutionStatus.REJECTED,
            ExecutionStatus.BLOCKED,
            ExecutionStatus.ERROR,
        ):
            with self.subTest(status=status):
                executor = self.executor(status)
                await self.run_decision()
                self.assert_no_fill()
                self.assertEqual(len(executor.requests), 1)

    async def test_execution_exception_never_fabricates_a_paper_fill(self):
        self.engine._execution_engine = ScriptedExecutor(self.engine._broker, RuntimeError("injected refusal"))
        await self.run_decision()
        self.assert_no_fill()

    async def test_partial_fill_uses_actual_measurements_and_preserves_quote(self):
        executor = self.executor(ExecutionStatus.PARTIAL)
        await self.run_decision()
        rows = self.engine._trade_logger.read_fills()
        self.assertEqual(len(rows), 1)
        self.assertEqual(float(rows[0]["lots"]), 0.004)
        self.assertEqual(float(rows[0]["fill_price"]), 2001.0)
        self.assertEqual(self.opened, ["XAUUSD"])
        self.assertEqual(len(executor.requests), 1)
        self.assertEqual(executor.requests[0].stop_loss, 1990.0)
        self.assertEqual(executor.requests[0].take_profit, 2020.0)
        self.assertEqual(executor.ticks["XAUUSD"], {"bid": 2000.0, "ask": 2000.3})
        positions = self.engine._position_tracker.get_all_positions()
        self.assertEqual(len(positions), 1)
        self.assertEqual(positions[0].id, "paper-order-1")
        self.assertEqual(positions[0].quantity, 0.004)
        self.assertEqual(positions[0].entry_price, 2001.0)
        self.assertEqual(positions[0].stop_loss, 1990.0)
        self.assertEqual(positions[0].take_profit, 2020.0)
        await self.engine._position_tracker.update_prices("XAUUSD", 2011.0)
        self.assertAlmostEqual(positions[0].unrealized_pnl, 0.04)

    async def test_malformed_fill_measurements_never_become_persisted_fills(self):
        invalid = [True, None, "0.004", 0.0, -1.0, float("nan"), float("inf")]
        for field in ("filled_quantity", "average_price"):
            for value in invalid:
                with self.subTest(field=field, value=value):
                    self.executor(**{field: value})
                    await self.run_decision()
                    self.assert_no_fill()

    async def test_missing_order_identity_is_unconfirmed(self):
        for values in ({"order_id": None}, {"order_id": ""}):
            with self.subTest(values=values):
                self.executor(**values)
                await self.run_decision()
                self.assert_no_fill()

    async def test_paper_cannot_reach_a_foreign_or_different_broker_binding(self):
        for broker in (
            SimpleNamespace(paper_trading=True),
            PaperTradingBroker.__new__(PaperTradingBroker),
        ):
            with self.subTest(broker=type(broker).__name__):
                executor = self.executor()
                executor._broker = broker
                await self.run_decision()
                self.assert_no_fill()
                self.assertEqual(executor.requests, [])

    async def test_unknown_mode_refuses_execution(self):
        executor = self.executor()
        self.engine.trading_mode = "papre"
        await self.run_decision()
        self.assert_no_fill()
        self.assertEqual(executor.requests, [])

    async def test_paper_opening_fill_is_not_a_winning_outcome(self):
        feedback = []
        learner = ModuleType("core.signal_engine")
        learner.notify_fill = lambda *args, **kwargs: feedback.append(kwargs)
        self.executor()
        with patch.dict(sys.modules, {"core.signal_engine": learner}):
            await self.run_decision()
        self.assertEqual(len(self.engine._trade_logger.read_fills()), 1)
        self.assertEqual(feedback, [])

    async def test_nuclear_paper_signal_cannot_use_a_foreign_broker(self):
        executor = self.executor()
        executor._broker = SimpleNamespace(paper_trading=True)
        switch = ModuleType("kill_switch")
        switch.kill_switch = SimpleNamespace(is_active=lambda: False)
        skill = ModuleType("ml.component_skill")
        skill.component_weight = lambda name: SimpleNamespace(weight=1.0, reason="fixture")
        signal = SimpleNamespace(
            direction="long",
            symbol="XAUUSD",
            confidence=0.9,
            entry_price=2000.0,
            stop_loss=1990.0,
            take_profit=2020.0,
        )
        with patch.dict(sys.modules, {"kill_switch": switch, "ml.component_skill": skill}):
            await self.engine._on_nuclear_signal(signal)
        self.assert_no_fill()
        self.assertEqual(executor.requests, [])

    async def test_live_refusal_and_exception_do_not_retry_directly(self):
        self.engine.trading_mode = "live"
        direct = Mock(side_effect=AssertionError("unexpected direct broker retry"))
        routed = AsyncMock(side_effect=AssertionError("unexpected router retry"))
        self.engine._broker = SimpleNamespace(place_order=direct)
        self.engine._smart_router = SimpleNamespace(route_and_execute=routed)
        for outcome in (
            ExecutionStatus.BLOCKED,
            ExecutionStatus.SUBMITTED,
            RuntimeError("refused"),
        ):
            with self.subTest(outcome=outcome):
                executor = self.executor(outcome if isinstance(outcome, ExecutionStatus) else ExecutionStatus.ERROR)
                if isinstance(outcome, Exception):
                    executor.report = outcome
                await self.run_decision()
                self.assert_no_fill()
                self.assertEqual(len(executor.requests), 1)
                direct.assert_not_called()
                routed.assert_not_called()

    async def test_nuclear_partial_fill_tracks_measured_exposure(self):
        self.executor(ExecutionStatus.PARTIAL)
        await self.run_nuclear()
        rows = self.engine._trade_logger.read_fills()
        self.assertEqual(len(rows), 1)
        self.assertEqual(float(rows[0]["lots"]), 0.004)
        positions = self.engine._position_tracker.get_all_positions()
        self.assertEqual(len(positions), 1)
        self.assertEqual(positions[0].quantity, 0.004)
        self.assertEqual(positions[0].id, "paper-order-1")
        self.assertEqual(self.opened, ["XAUUSD"])

    async def test_nuclear_refusals_and_malformed_reports_do_not_fill(self):
        for status, values in (
            (ExecutionStatus.REJECTED, {}),
            (ExecutionStatus.SUBMITTED, {}),
            (ExecutionStatus.FILLED, {"average_price": float("nan")}),
        ):
            with self.subTest(status=status, values=values):
                executor = self.executor(status, **values)
                await self.run_nuclear()
                self.assert_no_fill()
                self.assertEqual(len(executor.requests), 1)

    async def test_nuclear_active_kill_switch_refuses_submission(self):
        executor = self.executor()
        await self.run_nuclear(kill_active=True)
        self.assert_no_fill()
        self.assertEqual(executor.requests, [])

    async def test_nuclear_unreadable_kill_switch_refuses_submission(self):
        executor = self.executor()
        await self.run_nuclear(kill_error=RuntimeError("state unreadable"))
        self.assert_no_fill()
        self.assertEqual(executor.requests, [])

    async def test_nuclear_zero_skill_refuses_submission(self):
        executor = self.executor()
        await self.run_nuclear(skill_weight=0.0)
        self.assert_no_fill()
        self.assertEqual(executor.requests, [])

    async def run_nuclear(self, kill_active=False, kill_error=None, skill_weight=1.0):
        switch = ModuleType("kill_switch")

        def check_kill():
            if kill_error is not None:
                raise kill_error
            return kill_active

        switch.kill_switch = SimpleNamespace(is_active=check_kill, reason="fixture")
        skill = ModuleType("ml.component_skill")
        skill.component_weight = lambda name: SimpleNamespace(weight=skill_weight, reason="fixture")
        signal = SimpleNamespace(
            direction="long",
            symbol="XAUUSD",
            confidence=0.9,
            entry_price=2000.0,
            stop_loss=1990.0,
            take_profit=2020.0,
        )
        with patch.dict(sys.modules, {"kill_switch": switch, "ml.component_skill": skill}):
            await self.engine._on_nuclear_signal(signal)

    async def test_confirmed_partial_fill_is_measured_in_real_oms(self):
        self.engine._oms = OMS()
        self.executor(ExecutionStatus.PARTIAL)
        await self.run_decision()
        self.assertEqual(list(self.engine._oms.orders), ["paper-order-1"])
        order = self.engine._oms.orders["paper-order-1"]
        self.assertEqual(order.status, OrderStatus.PARTIALLY_FILLED)
        self.assertEqual(order.quantity, Decimal("0.01"))
        self.assertEqual(order.filled_quantity, Decimal("0.004"))
        self.assertEqual(order.avg_fill_price, Decimal("2001.0"))
        self.assertEqual(order.remaining_quantity, Decimal("0.006"))
        self.assertEqual(self.engine._oms.get_order_book("XAUUSD")["bids"][0]["quantity"], 0.006)

    async def test_confirmed_full_fill_never_resubmits_through_oms(self):
        submissions = []

        async def submit(*args, **kwargs):
            submissions.append((args, kwargs))
            return {"status": "filled", "order_id": "duplicate"}

        self.engine._oms = OMS(broker=SimpleNamespace(place_order=submit))
        self.executor(filled_quantity=0.01)
        await self.run_decision()
        self.assertEqual(list(self.engine._oms.orders), ["paper-order-1"])
        order = self.engine._oms.orders["paper-order-1"]
        self.assertEqual(order.status, OrderStatus.FILLED)
        self.assertEqual(order.filled_quantity, Decimal("0.01"))
        self.assertEqual(self.engine._oms.get_order_book("XAUUSD")["bids"], [])
        self.assertEqual(submissions, [])

    async def test_nuclear_confirmed_fill_reaches_real_oms(self):
        self.engine._oms = OMS()
        self.executor(ExecutionStatus.PARTIAL)
        await self.run_nuclear()
        self.assertEqual(list(self.engine._oms.orders), ["paper-order-1"])
        order = self.engine._oms.orders["paper-order-1"]
        self.assertEqual(order.filled_quantity, Decimal("0.004"))
        self.assertEqual(order.status, OrderStatus.PARTIALLY_FILLED)


def test_live_binding_refuses_missing_or_mismatched_canonical_executor():
    engine = HopeFXEngine.__new__(HopeFXEngine)
    engine.trading_mode = "live"
    broker = object()
    engine._broker = broker
    engine._execution_engine = None
    assert engine._execution_binding_is_safe() is False

    engine._execution_engine = SimpleNamespace(_broker=object())
    assert engine._execution_binding_is_safe() is False

    engine._execution_engine = SimpleNamespace(_broker=broker)
    assert engine._execution_binding_is_safe() is True
