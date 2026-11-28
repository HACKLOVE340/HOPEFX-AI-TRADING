# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
The order path that is actually running must consult a risk gate.

``run.py:372-380`` routes ``PAPER_TRADING=true`` to ``PaperRunner``, whose tick
loop publishes to ``CH_ORDER`` and lands in ``FIXRouter._route``. That method had
one gate — ``if self._halted`` — and then went straight to the broker, with size
taken from the constant ``PAPER_ORDER_UNITS`` (F142).

These tests are about the router's behaviour, not the gate's: that it asks, that
it obeys a refusal, that it uses the size it is given, and that adding a gate did
not displace the kill switch.
"""

from __future__ import annotations

import pytest

from execution.order_gate import AlwaysAllowGate, GateDecision

pytestmark = pytest.mark.unit


class _Gate:
    def __init__(self, decision):
        self.decision = decision
        self.calls: list[dict] = []

    async def check(self, order_request):
        self.calls.append(order_request)
        return self.decision


@pytest.mark.asyncio
async def test_a_refused_order_never_reaches_the_broker(monkeypatch):
    from execution.fix_router import FIXRouter

    gate = _Gate(GateDecision(False, "daily_dd:6.10%"))
    router = FIXRouter(gate=gate)
    sent = []

    async def _never(*args, **kwargs):
        sent.append(args)
        return {"status": "filled"}

    monkeypatch.setattr(router, "_send_paper", _never)
    router._paper_broker = object()

    await router._route({"symbol": "XAUUSD", "direction": "BUY", "units": 1000.0})

    assert gate.calls, "the router did not consult the gate at all"
    assert sent == [], "a risk-refused order was sent to the broker"


@pytest.mark.asyncio
async def test_the_gates_size_replaces_the_fixed_constant(monkeypatch):
    from execution.fix_router import FIXRouter

    router = FIXRouter(gate=_Gate(GateDecision(True, "ok", quantity=37.5)))
    seen: dict = {}

    async def _capture(symbol, direction, units, req):
        seen["units"] = units
        seen["request_units"] = req.get("units")
        return {"status": "filled"}

    async def _noop(fill):
        return None

    monkeypatch.setattr(router, "_send_paper", _capture)
    monkeypatch.setattr(router, "_on_fill", _noop)
    monkeypatch.setattr("execution.fix_router._PAPER_MODE", True)
    router._paper_broker = object()

    await router._route({"symbol": "XAUUSD", "direction": "BUY", "units": 1000.0})

    assert seen["units"] == 37.5, "PAPER_ORDER_UNITS was used instead of the risk-manager size"
    assert seen["request_units"] == 37.5, "the order_request still carried the unsized constant downstream"


@pytest.mark.asyncio
async def test_the_original_request_is_not_mutated(monkeypatch):
    """The caller's dict is shared with the event bus; resizing must not reach
    back into whatever else is holding it."""
    from execution.fix_router import FIXRouter

    router = FIXRouter(gate=_Gate(GateDecision(True, "ok", quantity=37.5)))

    async def _capture(symbol, direction, units, req):
        return {"status": "filled"}

    async def _noop(fill):
        return None

    monkeypatch.setattr(router, "_send_paper", _capture)
    monkeypatch.setattr(router, "_on_fill", _noop)
    monkeypatch.setattr("execution.fix_router._PAPER_MODE", True)
    router._paper_broker = object()

    original = {"symbol": "XAUUSD", "direction": "BUY", "units": 1000.0}
    await router._route(original)

    assert original["units"] == 1000.0, "the router mutated the caller's order_request"


@pytest.mark.asyncio
async def test_the_halt_gate_still_wins():
    """Regression guard: adding a risk gate must not displace the kill switch."""
    from execution.fix_router import FIXRouter

    gate = _Gate(GateDecision(True, "ok", quantity=1.0))
    router = FIXRouter(gate=gate)
    router._halted = True

    await router._route({"symbol": "XAUUSD", "direction": "BUY", "units": 1.0})

    assert gate.calls == [], "the router consulted the gate while halted"


@pytest.mark.asyncio
async def test_a_refusal_is_counted():
    """A refusal nobody can count is invisible in production."""
    from execution.fix_router import FIXRouter

    router = FIXRouter(gate=_Gate(GateDecision(False, "daily_dd")))
    await router._route({"symbol": "XAUUSD", "direction": "BUY", "units": 1.0})
    await router._route({"symbol": "XAUUSD", "direction": "BUY", "units": 1.0})

    assert router._gate_refused_count == 2
    # Distinct from _reject_count, which counts broker rejections — these never
    # reached a broker at all.
    assert router._reject_count == 0
    assert router.metrics()["gate_refused_count"] == 2


def test_a_router_built_with_no_gate_is_refused():
    """A router with no gate must not exist (OD-14).

    This test used to assert that ``FIXRouter()`` silently got
    ``AlwaysAllowGate`` — a gate that warns on every order and allows it. That
    default is what the deployed ``trading`` service (core/main_loop.py) ran
    with, so the assertion described the defect. Allow-all is now available
    only by passing ``AlwaysAllowGate()`` by name.
    """
    from execution.fix_router import FIXRouter, MissingOrderGateError

    with pytest.raises(MissingOrderGateError):
        FIXRouter()
    explicit = AlwaysAllowGate()
    assert FIXRouter(gate=explicit)._gate is explicit


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "paper_broker,paper_error",
    [(None, None), (object(), RuntimeError("paper broker unavailable"))],
    ids=["broker_missing", "paper_send_failed"],
)
async def test_paper_mode_failure_never_falls_through_to_live_adapters(monkeypatch, paper_broker, paper_error):
    """A paper-mode failure is terminal even when fake live routes are ready."""
    from execution.fix_router import FIXRouter

    monkeypatch.setattr("execution.fix_router._PAPER_MODE", True)
    router = FIXRouter(gate=_Gate(GateDecision(True, "ok", quantity=3.0)))
    router._paper_broker = paper_broker
    router._fix_available = True
    router._adapter = object()

    paper_attempts = []
    live_attempts = []
    fills = []
    breaches = []

    async def _paper_send(symbol, direction, units, request):
        paper_attempts.append((symbol, direction, units))
        if paper_error is not None:
            raise paper_error
        return {"type": "fill_confirmation", "source": "paper_trading"}

    async def _fix_send(*_args, **_kwargs):
        live_attempts.append("fix")
        return {"type": "fill_confirmation", "source": "fix"}

    async def _rest_send(*_args, **_kwargs):
        live_attempts.append("oanda_rest")
        return {"type": "fill_confirmation", "source": "oanda_rest_fallback"}

    async def _record_fill(fill):
        fills.append(fill)

    async def _publish_breach(event):
        breaches.append(event)

    monkeypatch.setattr(router, "_send_paper", _paper_send)
    monkeypatch.setattr(router, "_send_fix", _fix_send)
    monkeypatch.setattr(router._fallback, "send", _rest_send)
    monkeypatch.setattr(router, "_on_fill", _record_fill)
    monkeypatch.setattr("execution.fix_router.bus.publish_breach", _publish_breach)

    await router._route({"symbol": "XAU/USD", "direction": "BUY", "units": 3.0})

    assert live_attempts == [], "paper failure reached a live-capable adapter"
    assert fills == [], "a refused paper order was published as a fill"
    assert len(breaches) == 1 and breaches[0]["reason"] == "paper_route_failure"
    assert router.metrics()["paper_refused_count"] == 1
    assert len(paper_attempts) == (0 if paper_broker is None else 1)


@pytest.mark.asyncio
async def test_paper_refusal_stays_terminal_when_breach_delivery_fails(monkeypatch):
    """Failure to report a paper refusal must not turn it into a live order."""
    from execution.fix_router import FIXRouter

    monkeypatch.setattr("execution.fix_router._PAPER_MODE", True)
    router = FIXRouter(gate=_Gate(GateDecision(True, "ok", quantity=1.0)))
    router._paper_broker = None
    live_attempts = []

    async def _rest_send(*_args, **_kwargs):
        live_attempts.append("oanda_rest")
        return {"type": "fill_confirmation", "source": "oanda_rest_fallback"}

    async def _lost_breach(_event):
        raise OSError("breach channel unavailable")

    monkeypatch.setattr(router._fallback, "send", _rest_send)
    monkeypatch.setattr("execution.fix_router.bus.publish_breach", _lost_breach)

    await router._route({"symbol": "XAU/USD", "direction": "BUY", "units": 1.0})

    assert live_attempts == [], "a failed refusal alert enabled the OANDA fallback"
    assert router.metrics()["paper_refused_count"] == 1


@pytest.mark.asyncio
async def test_non_paper_mode_retains_explicit_rest_fallback(monkeypatch):
    """The paper safety fix must not remove the separate non-paper route."""
    from execution.fix_router import FIXRouter

    monkeypatch.setattr("execution.fix_router._PAPER_MODE", False)
    router = FIXRouter(gate=_Gate(GateDecision(True, "ok", quantity=2.0)))
    router._fix_available = False
    fills = []
    rest_calls = []
    fill = {"type": "fill_confirmation", "source": "oanda_rest_fallback"}

    async def _rest_send(symbol, direction, units):
        rest_calls.append((symbol, direction, units))
        return fill

    async def _record_fill(actual_fill):
        fills.append(actual_fill)

    monkeypatch.setattr(router._fallback, "send", _rest_send)
    monkeypatch.setattr(router, "_on_fill", _record_fill)

    await router._route({"symbol": "XAU/USD", "direction": "BUY", "units": 99.0})

    assert rest_calls == [("XAU/USD", "BUY", 2.0)]
    assert fills == [fill]


@pytest.mark.asyncio
async def test_paper_mode_does_not_initialize_live_fix_session(monkeypatch):
    """Paper mode must not establish a live FIX session, even before an order arrives."""
    from execution.fix_router import FIXRouter

    monkeypatch.setattr("execution.fix_router._PAPER_MODE", True)
    monkeypatch.setattr(FIXRouter, "_init_paper_broker", lambda _self: object())
    router = FIXRouter(gate=_Gate(GateDecision(True, "ok", quantity=1.0)))
    fix_initializations = []

    def _init_fix():
        fix_initializations.append("attempted")
        raise AssertionError("paper mode attempted live FIX initialization")

    async def _no_breach_listener():
        return None

    async def _no_order_consumer():
        return None

    monkeypatch.setattr(router, "_init_fix", _init_fix)
    monkeypatch.setattr(router, "_breach_listener", _no_breach_listener)
    monkeypatch.setattr(router, "_order_consumer", _no_order_consumer)

    await router.start()

    assert fix_initializations == []
    assert router._fix_available is False
    assert router._adapter is None
