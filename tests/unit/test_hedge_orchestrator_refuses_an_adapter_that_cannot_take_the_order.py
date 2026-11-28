"""``RiskOrchestrator`` refuses a hedge before calling an adapter that cannot take it.

``activate_hedge_mode`` and ``deactivate_hedge_mode`` call
``broker.place_order(symbol=, units=, order_type=, label=)`` (signed units, no
side). No adapter the engine can inject accepts that call (measured
2026-11-24): every ``BrokerFactory`` class and ``OANDAStream`` require a
``side`` (and BaseBroker adapters a ``quantity``), and ``MT5Bridge`` has no
``place_order`` at all. So every real activation called the venue adapter and
failed with a bare ``TypeError`` / ``AttributeError`` -- indistinguishable,
after the fact, from a ``TypeError`` raised inside a broker AFTER it had sent
the order.

The call is not translated to the adapters' signatures on purpose:
``hedge_units`` (default 1000) would be 1000 oz on OANDA, against
``MAX_LIVE_POSITION_SIZE`` of 1 oz, and this path runs no kill switch, risk
manager, approval token or decision ledger. The orchestrator now checks the
adapter's DECLARED signature before calling it and refuses with a reason that
names the adapter and the capability it lacks; the broker is never invoked.
"""

from __future__ import annotations

import inspect

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def orchestrator(tmp_path):
    from risk.orchestrator import RiskOrchestrator

    return RiskOrchestrator(state_file=tmp_path / "risk_state.json")


@pytest.fixture
def alerts(monkeypatch):
    sent: list[tuple] = []
    import notifications

    monkeypatch.setattr(notifications, "send_alert_nowait", lambda *a, **k: sent.append(a), raising=False)
    return sent


def _stub_with_real_signature(cls):
    """An object whose ``place_order`` has ``cls.place_order``'s real signature.

    It records that it was invoked, then binds the arguments exactly as the
    real method would, so a call the real adapter cannot take raises the same
    ``TypeError`` it would.
    """
    real = cls.place_order
    calls: list[tuple] = []

    async def place_order(self, *args, **kwargs):
        calls.append((args, kwargs))
        inspect.signature(real).bind(self, *args, **kwargs)
        return {"id": "SHOULD-NOT-BE-REACHED"}

    place_order.__signature__ = inspect.signature(real)
    stub = type(f"{cls.__name__}Stub", (), {"place_order": place_order})()
    return stub, calls


def _real_adapter_classes():
    from brokers.factory import BrokerFactory
    from brokers.oanda_stream import OANDAStream

    BrokerFactory.list_brokers()
    classes = {c for c in BrokerFactory._brokers.values() if hasattr(c, "place_order")}
    classes.add(OANDAStream)
    return sorted(classes, key=lambda c: c.__name__)


class _NoPlaceOrder:
    """Like ``brokers.mt5_bridge.MT5Bridge``: it sends through ``send_order``."""

    def send_order(self, order):  # pragma: no cover - must never be reached
        raise AssertionError("send_order must not be reached")


def _last_failure(orchestrator, event_type):
    events = [e for e in orchestrator._history if e.get("type", e.get("event_type")) == event_type]
    assert events, f"no {event_type} event was recorded"
    return events[-1]


@pytest.mark.asyncio
@pytest.mark.parametrize("cls", _real_adapter_classes(), ids=lambda c: c.__name__)
async def test_activation_refuses_a_real_adapter_without_calling_it(orchestrator, alerts, cls):
    stub, calls = _stub_with_real_signature(cls)
    orchestrator._broker = stub

    placed = await orchestrator.activate_hedge_mode("XAU_USD")

    assert placed is False
    assert calls == [], f"{cls.__name__}.place_order was invoked with a call it cannot take"
    assert orchestrator._hedge_active is False, "a refused hedge latched hedge mode"
    assert orchestrator._hedge_positions == []
    failure = str(_last_failure(orchestrator, "activate_hedge_failed"))
    assert f"{cls.__name__}Stub" in failure, failure
    assert "label=" in failure and "units=" in failure, failure
    assert alerts, "the refusal was not escalated"


@pytest.mark.asyncio
async def test_activation_refuses_an_adapter_with_no_place_order(orchestrator, alerts):
    orchestrator._broker = _NoPlaceOrder()

    assert await orchestrator.activate_hedge_mode("XAU_USD") is False
    failure = str(_last_failure(orchestrator, "activate_hedge_failed"))
    assert "_NoPlaceOrder" in failure and "has no place_order" in failure, failure
    assert "AttributeError" not in failure, failure
    assert orchestrator._hedge_active is False
    assert alerts


@pytest.mark.asyncio
async def test_a_refused_activation_can_be_retried(orchestrator, alerts):
    from brokers.oanda_stream import OANDAStream

    stub, _calls = _stub_with_real_signature(OANDAStream)
    orchestrator._broker = stub
    assert await orchestrator.activate_hedge_mode("XAU_USD") is False

    class _Accepts:
        async def place_order(self, symbol, units, order_type, label):
            return {"id": "ORD-9"}

    orchestrator._broker = _Accepts()
    assert await orchestrator.activate_hedge_mode("XAU_USD") is True
    assert orchestrator._hedge_positions[0].order_id == "ORD-9"


@pytest.mark.asyncio
async def test_close_refuses_an_adapter_that_cannot_take_it_and_keeps_tracking(orchestrator, alerts):
    from brokers.oanda_stream import OANDAStream

    class _Accepts:
        async def place_order(self, **kwargs):
            return {"id": "ORD-1"}

    orchestrator._broker = _Accepts()
    assert await orchestrator.activate_hedge_mode("XAU_USD") is True

    stub, calls = _stub_with_real_signature(OANDAStream)
    orchestrator._broker = stub
    closed = await orchestrator.deactivate_hedge_mode()

    assert closed is False
    assert calls == [], "the close was sent to an adapter that cannot take it"
    assert len(orchestrator._hedge_positions) == 1, "the still-open hedge was dropped from tracking"
    assert orchestrator._hedge_active is True
    assert any("OANDAStreamStub" in str(a) for a in alerts), alerts


def test_no_shipped_adapter_accepts_the_hedge_call():
    """Pins the measured state: if an adapter ever accepts it, read this module again."""
    from risk.orchestrator import hedge_order_problem

    for cls in _real_adapter_classes():
        bare = cls.__new__(cls)
        assert hedge_order_problem(getattr(bare, "place_order", None), cls.__name__) is not None, (
            f"{cls.__name__} now accepts the hedge call"
        )
