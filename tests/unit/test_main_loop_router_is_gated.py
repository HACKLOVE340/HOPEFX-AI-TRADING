# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
The deployed ``trading`` service must route orders through a risk gate and obey
the kill switch.

``python -m core.main_loop`` is the command of the ``trading`` service in
docker-compose.yml and the helm chart. ``MainLoop.__init__`` built
``FIXRouter()`` with no gate, and ``FIXRouter`` silently substituted
``AlwaysAllowGate`` — so every ``order_request`` on ``hopefx:order`` was routed
with the publisher's own ``units`` and no RiskManager. F142 was fixed for
``PaperRunner`` and left open on the entrypoint that is actually deployed.

Separately, the router's breach listener matched only on ``reason``. A real
kill-switch activation publishes ``{"type": "kill_switch", "reason": "<the
operator's text>"}``, so a normal activation did not halt the router, and the
router never read the switch's state at all.

Owner decision OD-14: a router without a gate refuses; allow-all is acceptable
only when a caller passes ``AlwaysAllowGate()`` explicitly.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

pytestmark = pytest.mark.unit


def _main_loop_with_inert_subsystems():
    """Build MainLoop with every sub-system mocked EXCEPT the router and its gate."""
    import core.main_loop as ml_mod

    inert = MagicMock()
    with patch.multiple(
        ml_mod,
        MarketIngest=MagicMock(return_value=inert),
        NewsCalendarFeed=MagicMock(return_value=inert),
        StrategyEngine=MagicMock(return_value=inert),
        Gatekeeper=MagicMock(return_value=inert),
        FaultGuard=MagicMock(return_value=inert),
    ):
        return ml_mod.MainLoop()


class _AllowGate:
    """A gate that approves with a size, so only the kill switch can refuse."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def check(self, order_request):
        from execution.order_gate import GateDecision

        self.calls.append(order_request)
        return GateDecision(True, "ok", quantity=1.0)


def _arm_every_route(router, monkeypatch) -> list[str]:
    """Make paper, FIX and OANDA REST all ready, and record any send on any of them."""
    sent: list[str] = []

    async def _paper(*a, **k):
        sent.append("paper")
        return {"type": "fill_confirmation"}

    async def _fix(*a, **k):
        sent.append("fix")
        return {"type": "fill_confirmation"}

    async def _rest(*a, **k):
        sent.append("rest")
        return {"type": "fill_confirmation"}

    async def _no_fill(fill):
        return None

    monkeypatch.setattr(router, "_send_paper", _paper)
    monkeypatch.setattr(router, "_send_fix", _fix)
    monkeypatch.setattr(router._fallback, "send", _rest)
    monkeypatch.setattr(router, "_on_fill", _no_fill)
    router._paper_broker = object()
    router._fix_available = True
    router._adapter = SimpleNamespace(circuit_breaker=SimpleNamespace(is_open=False))
    return sent


_ORDER = {"type": "order_request", "symbol": "XAUUSD", "direction": "BUY", "units": 1000.0}


# ── (1) no gate is a refusal, not an allow-all ────────────────────────────────


def test_a_router_without_a_gate_refuses_to_exist():
    from execution.fix_router import FIXRouter, MissingOrderGateError

    with pytest.raises(MissingOrderGateError, match="gate"):
        FIXRouter()


def test_an_explicit_allow_all_gate_is_still_possible():
    """OD-14 keeps allow-all available, but only when a caller asks for it by name."""
    from execution.fix_router import FIXRouter
    from execution.order_gate import AlwaysAllowGate

    gate = AlwaysAllowGate()
    assert FIXRouter(gate=gate)._gate is gate


# ── (2) the deployed entrypoint wires a real gate ─────────────────────────────


def test_main_loop_builds_its_router_with_the_risk_manager_gate():
    from execution.order_gate import AlwaysAllowGate, RiskManagerGate
    from risk.manager import RiskManager

    loop = _main_loop_with_inert_subsystems()

    assert not isinstance(loop._router._gate, AlwaysAllowGate), (
        "the trading service routes every order with no risk gate (F142 on the deployed entrypoint)"
    )
    assert isinstance(loop._router._gate, RiskManagerGate)
    assert isinstance(loop._router._gate._rm, RiskManager)


def test_main_loop_fails_to_start_when_the_risk_manager_cannot_be_built():
    """Fail closed: no risk manager means no router, never an allow-all fallback."""
    import core.main_loop as ml_mod

    built = MagicMock()
    with (
        patch("risk.manager.RiskManager", side_effect=RuntimeError("risk config unreadable")),
        patch.object(ml_mod, "FIXRouter", built),
        pytest.raises(RuntimeError, match="risk config unreadable"),
    ):
        _main_loop_with_inert_subsystems()
    built.assert_not_called()


# ── (3) a refusal from the wired gate sends nothing on any route ──────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("paper_mode", [True, False], ids=["paper", "fix_then_rest"])
async def test_an_order_the_main_loop_gate_refuses_reaches_no_route(monkeypatch, paper_mode):
    """Through the router MainLoop actually builds, with RiskManager.assess refusing.

    Patched on the class, before MainLoop is built, so the test does not depend
    on the gate's internals: on the pre-fix tree MainLoop's router held
    AlwaysAllowGate, never asked the RiskManager, and the order was sent.
    """
    monkeypatch.setattr(
        "risk.manager.RiskManager.assess",
        lambda self, _req: SimpleNamespace(approved=False, reason="daily_dd:6.10%", sizing=None),
    )
    loop = _main_loop_with_inert_subsystems()
    router = loop._router
    monkeypatch.setattr("execution.fix_router._PAPER_MODE", paper_mode)
    sent = _arm_every_route(router, monkeypatch)

    await router._route(dict(_ORDER))

    assert sent == [], f"a risk-refused order was sent on: {sent}"
    assert router._gate_refused_count == 1


# ── (4) a real kill-switch activation halts the router ────────────────────────


def _captured_kill_switch_breach(monkeypatch) -> dict:
    """The message a real KillSwitch activation puts on hopefx:breach."""
    import core.event_bus as eb
    import kill_switch as ks_mod

    captured: list[dict] = []

    async def _publish(channel, message):
        captured.append({"channel": channel, "message": message})

    monkeypatch.setattr(eb.bus, "publish", _publish)
    monkeypatch.setattr("core.outbox.write_outbox_event_standalone", lambda **k: None, raising=False)

    import asyncio

    ks = ks_mod.KillSwitch.__new__(ks_mod.KillSwitch)
    ks._event_bus = None

    async def _emit():
        ks._publish_event("manual activation")
        await asyncio.sleep(0)  # let the scheduled publish_breach task run
        await asyncio.sleep(0)

    asyncio.run(_emit())
    breach = [c["message"] for c in captured if c["channel"] == eb.CH_BREACH]
    assert breach, "the kill switch published nothing on hopefx:breach; the harness is not live"
    return breach[0]


def test_the_real_kill_switch_message_halts_the_router(monkeypatch):
    import asyncio

    from execution.fix_router import FIXRouter

    message = _captured_kill_switch_breach(monkeypatch)
    assert message["type"] == "kill_switch"
    assert message["reason"] == "manual activation"

    router = FIXRouter(gate=_AllowGate())
    router._running = True

    async def _subscribe(*_channels):
        yield message

    monkeypatch.setattr("execution.fix_router.bus.subscribe", _subscribe)
    asyncio.run(router._breach_listener())

    assert router._halted, "a normal kill-switch activation did not halt the router"


@pytest.mark.asyncio
async def test_a_kill_switch_breach_halts_whatever_its_reason_text(monkeypatch):
    from execution.fix_router import FIXRouter

    router = FIXRouter(gate=_AllowGate())
    router._running = True

    async def _subscribe(*_channels):
        yield {"type": "kill_switch", "reason": "operator: spread blowout on XAUUSD"}

    monkeypatch.setattr("execution.fix_router.bus.subscribe", _subscribe)
    await router._breach_listener()

    assert router._halted


@pytest.mark.asyncio
async def test_an_unrelated_breach_does_not_halt_the_router(monkeypatch):
    """Positive control: the listener must not halt on every breach message."""
    from execution.fix_router import FIXRouter

    router = FIXRouter(gate=_AllowGate())
    router._running = True

    async def _subscribe(*_channels):
        yield {"type": "breach", "reason": "paper_quote_refused"}

    monkeypatch.setattr("execution.fix_router.bus.subscribe", _subscribe)
    await router._breach_listener()

    assert not router._halted


# ── (5)/(6) the router reads the kill switch before every order ───────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("paper_mode", [True, False], ids=["paper", "fix_then_rest"])
async def test_an_active_kill_switch_refuses_an_order_the_gate_allows(monkeypatch, paper_mode):
    from execution.fix_router import FIXRouter
    from kill_switch import kill_switch

    gate = _AllowGate()
    router = FIXRouter(gate=gate)
    monkeypatch.setattr("execution.fix_router._PAPER_MODE", paper_mode)
    sent = _arm_every_route(router, monkeypatch)

    # The canonical process-wide switch, set active without its side effects
    # (flag file, outbox, Redis); conftest resets it after the test.
    kill_switch._active = True
    kill_switch._reason = "manual activation"

    await router._route(dict(_ORDER))

    assert sent == [], f"an order was sent on {sent} while the kill switch was active"
    assert router.metrics()["kill_switch_refused_count"] == 1


class _RaisingSwitch:
    def is_active(self):
        raise RuntimeError("state store unreadable")


#: (case id, what get_kill_switch() returns, the refusal reason that must decide).
#: Each case is built so that exactly ONE branch of _kill_switch_refusal can
#: refuse it — review found the first version passed with the `is None` branch
#: or the isinstance check deleted, because a truthy "no" was refused as
#: active and a None switch was refused through the AttributeError handler.
_UNREADABLE_SWITCHES = [
    ("raises", _RaisingSwitch(), "kill_switch_unreadable"),
    ("switch_is_none", None, "kill_switch_unavailable"),
    # Falsy non-bools: without the isinstance check these read as "inactive".
    ("state_is_zero", SimpleNamespace(is_active=lambda: 0), "kill_switch_unreadable"),
    ("state_is_none", SimpleNamespace(is_active=lambda: None), "kill_switch_unreadable"),
    ("state_is_empty_str", SimpleNamespace(is_active=lambda: ""), "kill_switch_unreadable"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "switch,reason",
    [(s, r) for _id, s, r in _UNREADABLE_SWITCHES],
    ids=[i for i, _s, _r in _UNREADABLE_SWITCHES],
)
async def test_an_unreadable_kill_switch_refuses_the_order(monkeypatch, switch, reason):
    import kill_switch as ks_mod
    from execution.fix_router import FIXRouter

    monkeypatch.setattr(ks_mod, "get_kill_switch", lambda: switch)

    # The branch that decides, named — not merely "something refused".
    assert FIXRouter._kill_switch_refusal() == reason

    router = FIXRouter(gate=_AllowGate())
    monkeypatch.setattr("execution.fix_router._PAPER_MODE", True)
    sent = _arm_every_route(router, monkeypatch)

    await router._route(dict(_ORDER))

    assert sent == [], f"an order was sent on {sent} with the kill switch state unknown"
    assert router.metrics()["kill_switch_refused_count"] == 1


@pytest.mark.asyncio
async def test_an_inactive_kill_switch_lets_an_allowed_order_route(monkeypatch):
    """Positive control: the check must not refuse everything."""
    from execution.fix_router import FIXRouter

    gate = _AllowGate()
    router = FIXRouter(gate=gate)
    monkeypatch.setattr("execution.fix_router._PAPER_MODE", True)
    sent = _arm_every_route(router, monkeypatch)

    await router._route(dict(_ORDER))

    assert sent == ["paper"]
    assert gate.calls, "the gate was not consulted"
    assert router.metrics()["kill_switch_refused_count"] == 0


# ── the headline consequence, through the REAL RiskManager.assess ─────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("paper_mode", [True, False], ids=["paper", "fix_then_rest"])
async def test_the_default_trading_service_refuses_a_gatekeeper_order(monkeypatch, paper_mode):
    """At default config the wired gate refuses everything: pin it.

    Built through MainLoop, with nothing patched on the RiskManager. The order
    has exactly the keys risk/gatekeeper.py::_on_bus_signal publishes — no
    ``units``. With no data orchestrator on the RiskManager, data quality is
    unmeasured, and assess() must refuse. If a later change makes this order
    pass, that change has to say why here.

    Side effects neutralised: APP_ENV=test (set explicitly, not only by
    conftest) makes RiskManager skip installing SIGTERM/SIGINT handlers, and is
    asserted below; its halt-state file defaults to None, so nothing is read
    or written on disk.
    """
    import signal

    monkeypatch.setenv("APP_ENV", "test")
    before = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}

    loop = _main_loop_with_inert_subsystems()
    router = loop._router
    assert type(router._gate._rm).assess.__module__ == "risk.manager", "assess() is not the real one"
    assert {s: signal.getsignal(s) for s in before} == before, "RiskManager() installed signal handlers"

    monkeypatch.setattr("execution.fix_router._PAPER_MODE", paper_mode)
    sent = _arm_every_route(router, monkeypatch)

    seen: list = []
    real_check = router._gate.check

    async def _spy(order_request):
        decision = await real_check(order_request)
        seen.append(decision)
        return decision

    monkeypatch.setattr(router._gate, "check", _spy)

    gatekeeper_order = {
        "type": "order_request",
        "symbol": "XAU/USD",
        "direction": "BUY",
        "confidence": 0.9,
        "mid": 2400.0,
        "timestamp": "2026-11-22T00:00:00+00:00",
        "signal_ref": 1,
    }
    await router._route(gatekeeper_order)

    assert sent == [], f"a default-config order was sent on {sent}"
    assert router._gate_refused_count == 1
    assert len(seen) == 1 and not seen[0].allowed
    assert "data_quality" in seen[0].reason and "unmeasured" in seen[0].reason, seen[0].reason


# ── a stop that arrives DURING routing still stops the next send ──────────────


def _ready_fix_router(monkeypatch, fix_error):
    """Non-paper router whose FIX attempt runs `during` and then raises `fix_error`."""
    from execution.fix_router import FIXRouter

    router = FIXRouter(gate=_AllowGate())
    monkeypatch.setattr("execution.fix_router._PAPER_MODE", False)
    sent = _arm_every_route(router, monkeypatch)
    return router, sent


def _fix_attempt_that(monkeypatch, router, sent, during, fix_error):
    async def _fix(*a, **k):
        sent.append("fix")
        during()  # the breach / activation lands while FIX is being awaited
        raise fix_error

    monkeypatch.setattr(router, "_send_fix", _fix)


def _fix_errors():
    from execution.fix_adapter import FIXOrderNotSent, FIXOrderRejected

    return [
        FIXOrderNotSent("cl-1", "no session"),
        FIXOrderRejected("cl-1", "rejected outright", cum_qty=0.0),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("err_idx", [0, 1], ids=["not_sent", "zero_fill_rejected"])
async def test_a_halt_during_the_fix_attempt_blocks_the_rest_fallback(monkeypatch, err_idx):
    router, sent = _ready_fix_router(monkeypatch, None)

    def _halt():
        router._halted = True

    _fix_attempt_that(monkeypatch, router, sent, _halt, _fix_errors()[err_idx])

    await router._route(dict(_ORDER))

    assert sent == ["fix"], f"the router halted mid-route but still sent on {sent}"


@pytest.mark.asyncio
@pytest.mark.parametrize("err_idx", [0, 1], ids=["not_sent", "zero_fill_rejected"])
async def test_a_kill_switch_activated_during_the_fix_attempt_blocks_the_rest_fallback(monkeypatch, err_idx):
    from kill_switch import kill_switch

    router, sent = _ready_fix_router(monkeypatch, None)

    def _activate():
        kill_switch._active = True
        kill_switch._reason = "manual activation"

    _fix_attempt_that(monkeypatch, router, sent, _activate, _fix_errors()[err_idx])

    await router._route(dict(_ORDER))

    assert sent == ["fix"], f"the kill switch went active mid-route but the router still sent on {sent}"
    assert router.metrics()["kill_switch_refused_count"] == 1


@pytest.mark.asyncio
async def test_the_rest_fallback_still_runs_when_nothing_stopped(monkeypatch):
    """Positive control: the re-check must not disable the zero-fill fallback."""
    router, sent = _ready_fix_router(monkeypatch, None)
    _fix_attempt_that(monkeypatch, router, sent, lambda: None, _fix_errors()[0])

    await router._route(dict(_ORDER))

    assert sent == ["fix", "rest"]


@pytest.mark.asyncio
@pytest.mark.parametrize("paper_mode", [True, False], ids=["paper", "fix"])
@pytest.mark.parametrize("stop", ["halt", "kill_switch"])
async def test_a_stop_during_the_gate_check_blocks_the_first_send(monkeypatch, paper_mode, stop):
    """The gate is awaited too; a breach can land while it runs."""
    from execution.fix_router import FIXRouter
    from execution.order_gate import GateDecision
    from kill_switch import kill_switch

    class _StoppingGate:
        async def check(self, order_request):
            if stop == "halt":
                router._halted = True
            else:
                kill_switch._active = True
            return GateDecision(True, "ok", quantity=1.0)

    router = FIXRouter(gate=_StoppingGate())
    monkeypatch.setattr("execution.fix_router._PAPER_MODE", paper_mode)
    sent = _arm_every_route(router, monkeypatch)

    await router._route(dict(_ORDER))

    assert sent == [], f"a stop raised during the gate check did not stop the send on {sent}"
