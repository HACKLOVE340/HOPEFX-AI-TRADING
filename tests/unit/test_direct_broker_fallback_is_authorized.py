# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""F0-04G: the direct-broker fallback runs the same authorization check as the router.

``hopefx_engine._execute_decision`` falls back to ``broker.place_order`` when
SmartRouter answers ``no_brokers_available``. ``enforce_order_authorization``
(risk-approval token + decision id) ran only inside
``SmartRouter._execute_with_fallback``, AFTER the router's early
``no_brokers_available`` return, so the direct order skipped it: with
``HOPEFX_INVARIANT_MODE=enforce`` an order with no token reached the broker.
The router request also never carried the token, so in enforce mode the routed
path refused every order while the direct path placed them.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _isolated_kill_switch_file(tmp_path, monkeypatch):
    """Earlier tests' persisted halts must not decide these authorization cases."""
    monkeypatch.setenv("KILL_SWITCH_FLAG_FILE", str(tmp_path / "kill-switch.flag"))


class _Spy:
    def __init__(self) -> None:
        self.orders: list[dict] = []

    def get_positions(self):
        return []

    def place_order(self, **kwargs):
        self.orders.append(kwargs)
        return {"status": "filled", "fill_price": 1.0, "filled_quantity": 1.0, "order_id": "X"}


class _Router:
    def __init__(self, result):
        self.result = result
        self.requests: list[dict] = []

    async def route_and_execute(self, request):
        self.requests.append(request)
        return self.result


def _engine(router, broker, token):
    from hopefx_engine import HopeFXEngine

    e = HopeFXEngine.__new__(HopeFXEngine)
    e._execution_engine = None
    e._smart_router = router
    e._broker = broker
    e.trading_mode = "live"
    e.broker_name = "spy"
    e._risk_manager = SimpleNamespace(
        size_order=lambda d: SimpleNamespace(
            quantity=1.0,
            stop_loss_usd=0.9,
            take_profit_usd=1.1,
            reject_reason=None,
            risk_approval_token=token,
        ),
        notify_position_opened=lambda *a, **k: None,
        notify_position_closed=lambda *a, **k: None,
    )
    e._trade_logger = SimpleNamespace(log_fill=lambda *a, **k: None)
    e._position_tracker = None
    e._oms = None
    e._order_listeners = []
    return e


def _run(engine, decision_id="dec-1"):
    decision = SimpleNamespace(action="long", confidence=0.9, reason="t", decision_id=decision_id)
    asyncio.run(engine._execute_decision(decision, price=1.0, symbol="XAUUSD"))


NO_VENUE = {"status": "rejected", "reason": "no_brokers_available", "broker": "none"}


@pytest.fixture
def enforce(monkeypatch):
    """Enforce mode, with the token sizing would have registered (RISK-AUD-04)."""
    from risk import approval_tokens

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", "enforce")
    approval_tokens.reset_for_testing()
    approval_tokens.issue("rat-1", "XAUUSD", "long", 1.0)
    yield
    approval_tokens.reset_for_testing()


def test_an_unauthorized_order_does_not_go_direct_in_enforce_mode(enforce):
    broker = _Spy()
    _run(_engine(_Router(NO_VENUE), broker, token=None))
    assert broker.orders == [], "an order with no risk-approval token reached the broker on the direct path"


def test_an_order_without_a_decision_id_does_not_go_direct(enforce):
    broker = _Spy()
    _run(_engine(_Router(NO_VENUE), broker, token="rat-1"), decision_id=None)
    assert broker.orders == []


def test_an_authorized_order_still_goes_direct(enforce):
    broker = _Spy()
    _run(_engine(_Router(NO_VENUE), broker, token="rat-1"))
    assert len(broker.orders) == 1


def test_the_router_request_carries_the_token_and_decision(enforce):
    router = _Router(NO_VENUE)
    _run(_engine(router, _Spy(), token="rat-1"))
    assert router.requests[0]["risk_approval_token"] == "rat-1"
    assert router.requests[0]["decision_id"] == "dec-1"


def test_an_authorization_check_that_raises_refuses(monkeypatch):
    import invariants.enforcement as enf

    def boom(_order):
        raise RuntimeError("checker unavailable")

    monkeypatch.setattr(enf, "enforce_order_authorization", boom)
    broker = _Spy()
    _run(_engine(_Router(NO_VENUE), broker, token="rat-1"))
    assert broker.orders == []


@pytest.mark.parametrize("mode", ["off", "monitor"])
def test_direct_live_fallback_refuses_when_authorization_is_not_enforced(monkeypatch, mode):
    from risk import approval_tokens

    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    monkeypatch.delenv("HOPEFX_INVARIANT_ENFORCE_KINDS", raising=False)
    approval_tokens.reset_for_testing()
    assert approval_tokens.issue("rat-1", "XAUUSD", "long", 1.0)
    broker = _Spy()
    _run(_engine(_Router(NO_VENUE), broker, token="rat-1"))
    assert broker.orders == []
    approval_tokens.reset_for_testing()


def test_direct_live_fallback_refuses_a_fail_open_checker_error(monkeypatch):
    from invariants import enforcement

    monkeypatch.setattr(
        enforcement,
        "enforce_order_authorization",
        lambda *_args, **_kwargs: enforcement.EnforcementResult(
            allowed=True, should_halt=False, mode="enforce", reason="checker_error"
        ),
    )
    broker = _Spy()
    _run(_engine(_Router(NO_VENUE), broker, token="rat-1"))
    assert broker.orders == []


def test_direct_live_fallback_refuses_a_real_swallowed_checker_error(monkeypatch, enforce):
    from risk import approval_tokens

    monkeypatch.delenv("HOPEFX_INVARIANT_FAIL_CLOSED", raising=False)

    def unavailable(*_args, **_kwargs):
        raise RuntimeError("token registry failed")

    monkeypatch.setattr(approval_tokens, "consume", unavailable)
    broker = _Spy()
    _run(_engine(_Router(NO_VENUE), broker, token="rat-1"))
    assert broker.orders == []
