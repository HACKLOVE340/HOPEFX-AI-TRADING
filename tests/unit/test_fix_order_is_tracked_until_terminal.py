# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A FIX order is tracked until it is terminal, and every fill on it is booked once.

Three defects, found while answering Codex on PR #434:

* **Partial fills.** ``_dispatch_exec_report`` popped the pending future on the
  first report. After a PARTIAL_FILL every later report for that order --
  the rest of the fill -- arrived to an empty slot and was dropped as
  "unsolicited": the venue's position grew and nothing here recorded it.
* **ExecType F.** FIX 4.4 reports executions as ``150=F`` (Trade). The pyfixmsg
  parser read every code outside its enum as NEW, so a 4.4 venue's fill was an
  acknowledgement, the order waited 30 s and the router halted with the fill
  unrecorded.
* **Unrecognised exec types.** Read as NEW, a terminal status the enum does not
  name (expired, done for day, ...) waited the full 30 s before turning into
  outcome-unknown.

Booking rule: each report books the CumQty DELTA since the last booked report,
priced at LastPx (or, without one, the price that AvgPx implies for the delta).
A redelivered report (no new CumQty) books nothing. CumQty falling, LastQty
disagreeing with the delta, or a terminal CumQty that differs from what was
booked is an outcome the router cannot reconcile: it latches unknown and halts.
An order not terminal by the deadline also latches unknown (the router sends
market orders only). Nothing here ever resends over REST.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from execution.order_gate import AlwaysAllowGate

pytestmark = pytest.mark.unit

SOH = "\x01"
CL = "co-track-1"


def _raw(**tags):
    fields = {"35": "8", "11": CL, "37": "V-1", "55": "XAUUSD", "54": "1", **tags}
    return (SOH.join(f"{k}={v}" for k, v in fields.items()) + SOH).encode()


def _partial(cum, last, px, leaves, exec_id, code="1"):
    return _raw(**{"150": code, "39": "1", "14": cum, "32": last, "31": px, "6": px, "151": leaves, "17": exec_id})


def _filled(cum, last, px, avg, exec_id, code="2"):
    return _raw(**{"150": code, "39": "2", "14": cum, "32": last, "31": px, "6": avg, "151": 0, "17": exec_id})


def _deadline(monkeypatch, seconds):
    import execution.fix_adapter as fa
    import execution.fix_router as fr

    monkeypatch.setattr(fa, "FIX_ORDER_DEADLINE_S", seconds, raising=False)
    monkeypatch.setattr(fr, "FIX_ORDER_DEADLINE_S", seconds, raising=False)
    original = asyncio.wait_for

    async def _bounded(awaitable, timeout):
        return await original(awaitable, timeout=min(timeout, seconds) if timeout else seconds)

    monkeypatch.setattr(fa.asyncio, "wait_for", _bounded)


def _router(monkeypatch, wire_messages, deadline=0.5):
    """Live-mode router whose wire send is followed, on the sender thread, by ``wire_messages``."""
    import execution.fix_adapter as fa
    import execution.fix_router as fr
    from execution.fix_adapter import FIXAdapter
    from execution.fix_router import FIXRouter

    monkeypatch.setattr(fa, "_FIX_BACKEND", "quickfix")
    monkeypatch.setattr(fr, "_PAPER_MODE", False)
    _deadline(monkeypatch, deadline)

    router = FIXRouter(gate=AlwaysAllowGate())
    adapter = FIXAdapter()
    adapter._session_id = "test-session"
    router._adapter = adapter
    router._fix_available = True
    out = {"sent": [], "fills": [], "rest": [], "breaches": []}

    def _wire(order):
        out["sent"].append(order.cl_ord_id)
        for raw in wire_messages:  # back to back, before the event loop runs
            adapter._handle_pyfixmsg_message(raw)

    async def _on_fill(fill):
        out["fills"].append(fill)

    async def _rest(symbol, direction, units):
        out["rest"].append((symbol, direction, units))
        return {"type": "fill_confirmation", "source": "oanda_rest_fallback"}

    async def _breach(event):
        out["breaches"].append(event)

    monkeypatch.setattr(adapter, "_send_quickfix", _wire)
    monkeypatch.setattr(router, "_on_fill", _on_fill)
    monkeypatch.setattr(router._fallback, "send", _rest)
    monkeypatch.setattr(fr.bus, "publish_breach", _breach)
    return router, adapter, out


def _request():
    return {"client_order_id": CL, "symbol": "XAU/USD", "direction": "BUY", "units": 2.0}


def _booked(out):
    return [(f["units"], f["price"]) for f in out["fills"]]


# ── partial fills ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_partial_then_the_rest_books_both_fills(monkeypatch):
    router, adapter, out = _router(
        monkeypatch,
        [_partial(0.5, 0.5, 1950.0, 1.5, "X1"), _filled(2.0, 1.5, 1951.0, 1950.75, "X2")],
    )
    await router._route(_request())
    assert out["sent"] == [CL], "the injection did not reach the wire send"
    assert _booked(out) == [(0.5, 1950.0), (1.5, 1951.0)], out
    assert sum(u for u, _ in _booked(out)) == 2.0
    assert not router._halted
    assert out["rest"] == []
    assert CL not in adapter._pending


@pytest.mark.asyncio
async def test_a_redelivered_partial_is_booked_once(monkeypatch):
    p = _partial(0.5, 0.5, 1950.0, 1.5, "X1")
    router, _, out = _router(monkeypatch, [p, p, _filled(2.0, 1.5, 1951.0, 1950.75, "X2")])
    await router._route(_request())
    assert _booked(out) == [(0.5, 1950.0), (1.5, 1951.0)]
    assert not router._halted


@pytest.mark.asyncio
async def test_without_last_px_the_delta_is_priced_from_avg_px(monkeypatch):
    first = _raw(**{"150": "1", "39": "1", "14": 1.0, "32": 1.0, "6": 1950.0, "151": 1.0, "17": "X1"})
    second = _raw(**{"150": "2", "39": "2", "14": 2.0, "32": 1.0, "6": 1951.0, "151": 0, "17": "X2"})
    router, _, out = _router(monkeypatch, [first, second])
    await router._route(_request())
    assert [u for u, _ in _booked(out)] == [1.0, 1.0]
    assert [round(p, 6) for _, p in _booked(out)] == [1950.0, 1952.0]


@pytest.mark.asyncio
async def test_a_partial_then_silence_books_the_partial_then_halts_without_resending(monkeypatch):
    router, _, out = _router(monkeypatch, [_partial(0.5, 0.5, 1950.0, 1.5, "X1")], deadline=0.3)
    await router._route(_request())
    assert _booked(out) == [(0.5, 1950.0)], "the known partial must be booked before the halt"
    assert router._halted
    assert router.metrics()["unknown_fix_order_ids"] == [CL]
    assert out["rest"] == []


@pytest.mark.asyncio
async def test_a_partial_then_a_cancel_of_the_rest_is_terminal_and_reconciled(monkeypatch):
    cancel = _raw(**{"150": "4", "39": "4", "14": 0.5, "32": 0, "6": 1950.0, "151": 0, "17": "X2"})
    router, _, out = _router(monkeypatch, [_partial(0.5, 0.5, 1950.0, 1.5, "X1"), cancel])
    await router._route(_request())
    assert _booked(out) == [(0.5, 1950.0)]
    assert not router._halted
    assert out["rest"] == []


@pytest.mark.parametrize(
    "second",
    [
        # CumQty fell
        _filled(0.4, 0.0, 1951.0, 1950.0, "X2"),
        # LastQty (1.0) disagrees with the CumQty delta (1.5)
        _filled(2.0, 1.0, 1951.0, 1950.75, "X2"),
    ],
    ids=["cum-falls", "last-qty-disagrees"],
)
@pytest.mark.asyncio
async def test_a_report_that_does_not_reconcile_halts_after_booking_what_was_proven(monkeypatch, second):
    router, _, out = _router(monkeypatch, [_partial(0.5, 0.5, 1950.0, 1.5, "X1"), second])
    await router._route(_request())
    assert _booked(out) == [(0.5, 1950.0)]
    assert router._halted
    assert out["rest"] == []


# ── ExecType F (FIX 4.4 Trade) ────────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_fix44_trade_report_is_booked_as_a_fill(monkeypatch):
    router, _, out = _router(monkeypatch, [_filled(2.0, 2.0, 1950.5, 1950.5, "T1", code="F")])
    await router._route(_request())
    assert _booked(out) == [(2.0, 1950.5)], out
    assert out["fills"][0]["exec_type"] == "TRADE"
    assert not router._halted


@pytest.mark.asyncio
async def test_fix44_trades_on_one_order_follow_ord_status_to_terminal(monkeypatch):
    router, _, out = _router(
        monkeypatch,
        [_partial(1.0, 1.0, 1950.0, 1.0, "T1", code="F"), _filled(2.0, 1.0, 1952.0, 1951.0, "T2", code="F")],
    )
    await router._route(_request())
    assert _booked(out) == [(1.0, 1950.0), (1.0, 1952.0)]
    assert not router._halted


def test_both_parsers_share_one_exec_type_classifier():
    from execution.fix_adapter import FIXExecType, classify_exec_type

    assert classify_exec_type("F") == (FIXExecType.TRADE, True)
    assert classify_exec_type("A") == (FIXExecType.PENDING_NEW, True)
    assert classify_exec_type("2") == (FIXExecType.FILL, True)
    assert classify_exec_type("C") == (FIXExecType.NEW, False)
    import inspect

    import execution.fix_adapter as fa

    src = inspect.getsource(fa._QuickfixApp._extract_exec_report_fields)
    assert "classify_exec_type" in src and "FIXExecType(exec_type_f" not in src


# ── acknowledgements and unrecognised codes ───────────────────────────────


@pytest.mark.asyncio
async def test_a_pending_new_ack_keeps_waiting_for_the_fill(monkeypatch):
    ack = _raw(**{"150": "A", "39": "A", "14": 0, "32": 0, "6": 0, "151": 2.0, "17": "A1"})
    router, _, out = _router(monkeypatch, [ack, _filled(2.0, 2.0, 1950.0, 1950.0, "X1")])
    await router._route(_request())
    assert _booked(out) == [(2.0, 1950.0)]
    assert not router._halted


@pytest.mark.parametrize("code", ["C", "3", "E", "Z"])
@pytest.mark.asyncio
async def test_an_unrecognised_exec_type_is_outcome_unknown_at_once(monkeypatch, code):
    msg = _raw(**{"150": code, "39": "C", "14": 0, "32": 0, "6": 0, "151": 0, "17": "U1"})
    router, adapter, out = _router(monkeypatch, [msg], deadline=5.0)
    t0 = time.monotonic()
    await router._route(_request())
    elapsed = time.monotonic() - t0
    assert elapsed < 2.0, f"waited {elapsed:.1f}s for a status it cannot read"
    assert out["fills"] == [] and out["rest"] == []
    assert router._halted
    assert router.metrics()["unknown_fix_order_ids"] == [CL]
    assert CL not in adapter._pending


@pytest.mark.asyncio
async def test_send_order_resolves_an_unrecognised_exec_type_at_once(monkeypatch):
    """Callers on the single-report path (IBKR bridge, CME, route_hook) get the same answer."""
    import execution.fix_adapter as fa
    from execution.fix_adapter import FIXAdapter, FIXOrder, FIXOrderOutcomeUnknown, FIXSide

    monkeypatch.setattr(fa, "_FIX_BACKEND", "quickfix")
    adapter = FIXAdapter()
    adapter._session_id = "s"
    monkeypatch.setattr(
        adapter,
        "_send_quickfix",
        lambda order: adapter._handle_pyfixmsg_message(_raw(**{"11": order.cl_ord_id, "150": "C", "39": "C"})),
    )
    t0 = time.monotonic()
    with pytest.raises(FIXOrderOutcomeUnknown):
        await adapter.send_order(FIXOrder(symbol="XAUUSD", side=FIXSide.BUY, quantity=1.0, cl_ord_id="u-2"))
    assert time.monotonic() - t0 < 2.0
