# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A nuclear signal reaches the standing-limit gate and the executor with the sized quantity.

``hopefx_engine.HopeFXEngine._on_nuclear_signal`` passed ``sized.lots`` to
``core.live_order_gate.engine_order_refusal``. ``risk.manager.SizedOrder`` has no
``lots`` field, so every nuclear signal routed through the ExecutionEngine raised
AttributeError and was dropped before the gate or the executor saw it. The
risk manager here returns a real ``SizedOrder``, so a field it does not have
fails this test, and the test asserts the gate and the request both carry
``SizedOrder.quantity``.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from brokers.paper_trading import PaperTradingBroker
from execution.engine import ExecutionReport, ExecutionStatus
from execution.position_tracker import PositionTracker
from hopefx_engine import HopeFXEngine
from monitoring.trade_logger import TradeLogger
from risk.manager import SizedOrder

SIZED_QUANTITY = 0.37


def _sized_order() -> SizedOrder:
    return SizedOrder(
        order_id="sized-1",
        symbol="XAUUSD",
        direction="long",
        quantity=SIZED_QUANTITY,
        notional_usd=740.0,
        kelly_f=1.0,
        quality_f=1.0,
        sentiment_f=1.0,
        impact_f=1.0,
        dd_f=1.0,
        stop_loss_usd=1990.0,
        take_profit_usd=2020.0,
        risk_usd=3.7,
        lineage_id="lineage-1",
    )


class _Executor:
    def __init__(self, broker):
        self._broker = broker
        self.broker = broker
        self.requests = []

    async def execute(self, request):
        self.requests.append(request)
        return ExecutionReport(
            request_id="request-1",
            status=ExecutionStatus.FILLED,
            order_id="paper-order-1",
            filled_quantity=request.quantity,
            average_price=2001.0,
        )


class TestNuclearOrderCarriesTheSizedQuantity(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.engine = HopeFXEngine.__new__(HopeFXEngine)
        self.engine.trading_mode = "paper"
        self.engine.broker_name = "paper"
        self.engine.primary_symbol = "XAUUSD"
        self.engine._broker = PaperTradingBroker.__new__(PaperTradingBroker)
        self.engine._position_tracker = PositionTracker()
        self.engine._oms = None
        self.engine._risk_manager = SimpleNamespace(
            size_order=lambda decision: _sized_order(),
            notify_position_opened=lambda symbol: None,
        )
        self.engine._trade_logger = TradeLogger(Path(directory.name))
        self.executor = _Executor(self.engine._broker)
        self.engine._execution_engine = self.executor

    async def test_gate_and_request_receive_sized_quantity(self):
        gate_calls = []

        async def recording_gate(**kwargs):
            gate_calls.append(kwargs)  # None returned: no refusal

        switch = ModuleType("kill_switch")
        switch.kill_switch = SimpleNamespace(is_active=lambda: False, reason="fixture")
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
        with (
            patch.dict(sys.modules, {"kill_switch": switch, "ml.component_skill": skill}),
            patch("core.live_order_gate.engine_order_refusal", recording_gate),
        ):
            await self.engine._on_nuclear_signal(signal)

        self.assertEqual(len(gate_calls), 1, "the standing-limit gate was never reached")
        self.assertEqual(gate_calls[0]["quantity"], SIZED_QUANTITY)
        self.assertEqual(len(self.executor.requests), 1, "the executor was never reached")
        self.assertEqual(self.executor.requests[0].quantity, SIZED_QUANTITY)
        self.assertEqual(len(self.engine._trade_logger.read_fills()), 1)


if __name__ == "__main__":
    unittest.main()
