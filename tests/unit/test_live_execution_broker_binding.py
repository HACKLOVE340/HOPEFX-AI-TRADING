"""A canonical live executor must use the broker the root engine checks."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from tests.unit.test_router_policy_denial_is_terminal import _Canonical, _engine, _Router, _Spy

pytestmark = pytest.mark.unit


def _run(engine):
    decision = SimpleNamespace(action="long", confidence=0.9, reason="test", decision_id="binding-decision")
    asyncio.run(engine._execute_decision(decision, price=1.0, symbol="XAUUSD"))


@pytest.mark.parametrize("binding", ["different", "missing", "no_root_broker"])
def test_live_canonical_executor_refuses_an_unbound_or_different_broker(binding):
    root_broker = _Spy()
    engine = _engine(_Router({"status": "rejected", "reason": "no_brokers_available"}), root_broker)
    executor = _Canonical(None)
    if binding == "different":
        executor._broker = _Spy()
    elif binding == "no_root_broker":
        engine._broker = None
        executor._broker = _Spy()
    engine._execution_engine = executor
    _run(engine)
    assert executor.calls == 0
    assert root_broker.orders == []
    assert engine._smart_router.calls == 0


def test_live_canonical_gate_checks_actual_bound_broker(monkeypatch):
    import core.live_order_gate

    broker = _Spy()
    engine = _engine(_Router({"status": "rejected", "reason": "no_brokers_available"}), broker)
    executor = _Canonical(None)
    executor._broker = broker
    # A conflicting public attribute must not substitute for the broker execute() uses.
    executor.broker = _Spy()
    engine._execution_engine = executor
    checked = []

    async def refuse(**kwargs):
        checked.append(kwargs["brokers"])
        return "refused"

    monkeypatch.setattr(core.live_order_gate, "engine_order_refusal", refuse)
    _run(engine)
    assert checked == [broker]
    assert executor.calls == 0


def test_live_canonical_refuses_broker_rebinding_during_standing_limit_check(monkeypatch):
    import core.live_order_gate

    broker = _Spy()
    engine = _engine(_Router({"status": "rejected", "reason": "no_brokers_available"}), broker)
    executor = _Canonical(None)
    executor._broker = broker
    engine._execution_engine = executor
    checked = []

    async def rebind(**kwargs):
        checked.append(kwargs["brokers"])
        executor._broker = _Spy()

    monkeypatch.setattr(core.live_order_gate, "engine_order_refusal", rebind)
    _run(engine)
    assert checked == [broker]
    assert executor.calls == 0
