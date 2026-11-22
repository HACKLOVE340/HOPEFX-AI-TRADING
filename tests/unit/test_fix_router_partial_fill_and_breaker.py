# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The FIX route's two live-money refusals, each pinned by a test that can fail.

* A venue that rejects an order *after a partial fill* has taken exposure. The router
  must latch that outcome as unknown and must not send the OANDA REST fallback, or the
  full size goes out a second time. Removing that check passed every FIX router test.
* An open FIX circuit breaker must route to the REST fallback without touching the FIX
  wire. Forcing the breaker check to "open" passed every FIX router test as well.

Each test checks the mock wire and the fallback, not only the return value.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from execution.order_gate import AlwaysAllowGate

pytestmark = pytest.mark.unit


def _router(monkeypatch):
    import execution.fix_adapter as fix_adapter_module
    import execution.fix_router as fix_router_module
    from execution.fix_adapter import FIXAdapter
    from execution.fix_router import FIXRouter

    monkeypatch.setattr(fix_adapter_module, "_FIX_BACKEND", "quickfix")
    monkeypatch.setattr(fix_router_module, "_PAPER_MODE", False)
    router = FIXRouter(gate=AlwaysAllowGate())
    router._adapter = FIXAdapter()
    router._adapter._session_id = "test-session"
    router._fix_available = True
    rest_calls: list = []

    async def _rest_send(symbol, direction, units):
        rest_calls.append((symbol, direction, units))
        return {"type": "fill_confirmation", "source": "oanda_rest_fallback"}

    async def _no_fill(_fill):
        return None

    monkeypatch.setattr(router._fallback, "send", _rest_send)
    monkeypatch.setattr(router, "_on_fill", _no_fill)
    return router, rest_calls


_REQUEST = {
    "client_order_id": "client-order-88",
    "symbol": "XAU/USD",
    "direction": "BUY",
    "units": 2.0,
}


@pytest.mark.asyncio
async def test_a_rejection_after_a_partial_fill_never_falls_back_to_rest(monkeypatch):
    from execution.fix_adapter import FIXOrderRejected

    router, rest_calls = _router(monkeypatch)
    sent: list = []

    async def _partially_filled_then_rejected(symbol, direction, units, order_request):
        sent.append(order_request["client_order_id"])
        raise FIXOrderRejected("client-order-88", "partial fill then reject", cum_qty=0.5)

    monkeypatch.setattr(router, "_send_fix", _partially_filled_then_rejected)
    await router._route(dict(_REQUEST))

    assert sent == ["client-order-88"], "the FIX send was not reached"
    assert rest_calls == [], "a partly filled order was re-sent in full over OANDA REST"
    assert router.metrics()["fix_outcome_unknown_count"] == 1
    assert router._halted, "an unresolved partial fill must halt the router"


@pytest.mark.asyncio
async def test_a_rejection_with_no_fill_still_uses_the_rest_fallback(monkeypatch):
    """The contrast case: with zero filled quantity the fallback is the intended route."""
    from execution.fix_adapter import FIXOrderRejected

    router, rest_calls = _router(monkeypatch)

    async def _rejected_with_nothing_filled(symbol, direction, units, order_request):
        raise FIXOrderRejected("client-order-88", "rejected outright", cum_qty=0.0)

    monkeypatch.setattr(router, "_send_fix", _rejected_with_nothing_filled)
    await router._route(dict(_REQUEST))

    assert len(rest_calls) == 1, "a zero-fill rejection should use the REST fallback"
    assert router.metrics()["fix_outcome_unknown_count"] == 0


@pytest.mark.asyncio
async def test_an_open_fix_breaker_routes_to_rest_without_sending_fix(monkeypatch):
    router, rest_calls = _router(monkeypatch)
    monkeypatch.setattr(router._adapter, "circuit_breaker", SimpleNamespace(is_open=True))
    fix_sent: list = []

    async def _must_not_send(symbol, direction, units, order_request):
        fix_sent.append(order_request["client_order_id"])
        raise AssertionError("an open FIX breaker must not put an order on the FIX wire")

    monkeypatch.setattr(router, "_send_fix", _must_not_send)
    await router._route(dict(_REQUEST))

    assert fix_sent == []
    assert len(rest_calls) == 1
