# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A FIX ExecType=NEW acknowledgement must not consume the order's pending future.

Codex P1 on PR #434 (execution/fix_router.py:775). A venue commonly sends
``150=0`` (NEW, nothing filled) before the fill report. ``_dispatch_exec_report``
popped the pending future on that first report and resolved it with the NEW,
the router read a non-fill as ``FIXOrderOutcomeUnknown`` and latched ``_halted``,
and the following FILL was dropped as "unsolicited". The real fill was never
recorded and the router stayed halted until manual reconciliation.

Now a NEW with zero filled and cumulative quantity leaves the order pending;
the next report resolves it. No report after the NEW still ends in the existing
30 s timeout -> ``FIXOrderOutcomeUnknown`` -> halt, with no REST resend.
"""

from __future__ import annotations

import asyncio

import pytest

from execution.order_gate import AlwaysAllowGate

pytestmark = pytest.mark.unit


def _report(cl_ord_id, exec_type, *, cum=0.0, filled=0.0, px=0.0, leaves=2.0, raw=None):
    from execution.fix_adapter import FIXFillReport, FIXSide

    return FIXFillReport(
        cl_ord_id=cl_ord_id,
        order_id="V-1",
        exec_type=exec_type,
        symbol="XAUUSD",
        side=FIXSide.BUY,
        filled_qty=filled,
        avg_px=px,
        leaves_qty=leaves,
        cum_qty=cum,
        raw=raw if raw is not None else {"150": exec_type.value},
    )


def _fast_timeout(monkeypatch):
    import execution.fix_adapter as fa

    original = asyncio.wait_for

    async def _fast(awaitable, timeout):
        return await original(awaitable, timeout=0.2)

    monkeypatch.setattr(fa.asyncio, "wait_for", _fast)


def _router(monkeypatch, reports_after_send):
    """A live-mode router whose wire send is followed by ``reports_after_send``."""
    import execution.fix_adapter as fa
    import execution.fix_router as fr
    from execution.fix_adapter import FIXAdapter
    from execution.fix_router import FIXRouter

    monkeypatch.setattr(fa, "_FIX_BACKEND", "quickfix")
    monkeypatch.setattr(fr, "_PAPER_MODE", False)
    _fast_timeout(monkeypatch)

    router = FIXRouter(gate=AlwaysAllowGate())
    adapter = FIXAdapter()
    adapter._session_id = "test-session"
    router._adapter = adapter
    router._fix_available = True

    sent, fills, rest, breaches = [], [], [], []

    def _wire(order):
        sent.append(order.cl_ord_id)
        for build in reports_after_send:
            adapter._dispatch_exec_report(build(order.cl_ord_id))

    async def _on_fill(fill):
        fills.append(fill)

    async def _rest(symbol, direction, units):
        rest.append((symbol, direction, units))
        return {"type": "fill_confirmation", "source": "oanda_rest_fallback"}

    async def _breach(event):
        breaches.append(event)

    monkeypatch.setattr(adapter, "_send_quickfix", _wire)
    monkeypatch.setattr(router, "_on_fill", _on_fill)
    monkeypatch.setattr(router._fallback, "send", _rest)
    monkeypatch.setattr(fr.bus, "publish_breach", _breach)
    return router, adapter, sent, fills, rest, breaches


_REQUEST = {"client_order_id": "co-new-1", "symbol": "XAU/USD", "direction": "BUY", "units": 2.0}


@pytest.mark.asyncio
async def test_a_new_ack_then_a_fill_books_the_fill_and_does_not_halt(monkeypatch):
    from execution.fix_adapter import FIXExecType

    router, adapter, sent, fills, rest, breaches = _router(
        monkeypatch,
        [
            lambda c: _report(c, FIXExecType.NEW),
            lambda c: _report(c, FIXExecType.FILL, cum=2.0, filled=2.0, px=1950.25, leaves=0.0),
        ],
    )
    await router._route(dict(_REQUEST))

    assert sent == ["co-new-1"], "the injection did not reach the wire send"
    assert len(fills) == 1, f"the fill after the NEW ack was lost: fills={fills} breaches={breaches}"
    assert fills[0]["exec_type"] == "FILL" and fills[0]["units"] == 2.0 and fills[0]["price"] == 1950.25
    assert not router._halted
    assert rest == []
    assert "co-new-1" not in adapter._pending


@pytest.mark.asyncio
async def test_a_new_ack_then_silence_is_still_outcome_unknown_and_halts(monkeypatch):
    from execution.fix_adapter import FIXExecType

    router, adapter, sent, fills, rest, breaches = _router(monkeypatch, [lambda c: _report(c, FIXExecType.NEW)])
    await router._route(dict(_REQUEST))

    assert sent == ["co-new-1"]
    assert fills == []
    assert rest == [], "an acknowledged FIX order must never be resent over REST"
    assert router._halted
    assert router.metrics()["unknown_fix_order_ids"] == ["co-new-1"]
    assert breaches and breaches[-1]["reason"] == "fix_order_outcome_unknown"
    assert "co-new-1" not in adapter._pending, "the pending slot leaked after the timeout"


@pytest.mark.asyncio
async def test_a_new_ack_then_a_zero_fill_rejection_is_a_rejection(monkeypatch):
    from execution.fix_adapter import FIXExecType, FIXOrder, FIXOrderRejected, FIXSide

    router, adapter, *_ = _router(
        monkeypatch,
        [
            lambda c: _report(c, FIXExecType.NEW),
            lambda c: _report(c, FIXExecType.REJECTED, leaves=0.0),
        ],
    )
    with pytest.raises(FIXOrderRejected):
        await adapter.send_order(FIXOrder(symbol="XAUUSD", side=FIXSide.BUY, quantity=2.0, cl_ord_id="co-rej"))


@pytest.mark.asyncio
async def test_a_new_report_carrying_a_quantity_is_not_treated_as_a_bare_ack(monkeypatch):
    """A NEW that claims cumulative quantity is contradictory; it resolves and
    the router reads it as outcome unknown (halt), not as a pending ack."""
    from execution.fix_adapter import FIXExecType

    router, adapter, sent, fills, rest, breaches = _router(
        monkeypatch, [lambda c: _report(c, FIXExecType.NEW, cum=1.0, filled=1.0, px=1950.0, leaves=1.0)]
    )
    await router._route(dict(_REQUEST))

    assert fills == [] and rest == []
    assert router._halted
    assert router.metrics()["unknown_fix_order_ids"] == ["co-new-1"]
