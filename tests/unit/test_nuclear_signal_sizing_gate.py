"""Nuclear execution must gate exactly the quantity that would be submitted."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import core.live_order_gate
import kill_switch
from execution.engine import ExecutionReport, ExecutionStatus
from ml import component_skill
from tests.unit.test_router_policy_denial_is_terminal import _Canonical, _engine, _Spy


def test_nuclear_gate_receives_sized_quantity_and_refusal_prevents_execution(monkeypatch):
    monkeypatch.setattr(kill_switch, "kill_switch", SimpleNamespace(is_active=lambda: False))
    monkeypatch.setattr(
        component_skill,
        "component_weight",
        lambda name, component=None: component_skill.ComponentWeight(name, 0.1, True, "test"),
    )
    gate = AsyncMock(return_value="refused")
    monkeypatch.setattr(core.live_order_gate, "engine_order_refusal", gate)
    engine = _engine(None, _Spy())
    engine.primary_symbol = "XAUUSD"
    engine._execution_engine = _Canonical(ExecutionReport(request_id="n", status=ExecutionStatus.SUBMITTED))
    engine._execution_engine._broker = engine._broker
    signal = SimpleNamespace(direction="long", symbol="XAUUSD", confidence=0.9, entry_price=1.0)

    asyncio.run(engine._on_nuclear_signal(signal))

    assert gate.await_args.kwargs["quantity"] == 1.0
    assert engine._execution_engine.calls == 0


def test_nuclear_refuses_broker_rebinding_during_gate(monkeypatch):
    monkeypatch.setattr(kill_switch, "kill_switch", SimpleNamespace(is_active=lambda: False))
    monkeypatch.setattr(
        component_skill,
        "component_weight",
        lambda name, component=None: component_skill.ComponentWeight(name, 0.1, True, "test"),
    )
    broker = _Spy()
    engine = _engine(None, broker)
    engine.primary_symbol = "XAUUSD"
    executor = _Canonical(ExecutionReport(request_id="n", status=ExecutionStatus.SUBMITTED))
    executor._broker = broker
    engine._execution_engine = executor
    checked = []

    async def change_binding(**kwargs):
        checked.append(kwargs["brokers"])
        executor._broker = _Spy()

    monkeypatch.setattr(core.live_order_gate, "engine_order_refusal", change_binding)
    signal = SimpleNamespace(direction="long", symbol="XAUUSD", confidence=0.9, entry_price=1.0)
    asyncio.run(engine._on_nuclear_signal(signal))
    assert checked == [broker]
    assert executor.calls == 0
