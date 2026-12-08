"""FIXRouter's ExecID dedupe was process-global (independent review of #439).

FIX requires an ExecID to be unique only per trading day (and venues scope it
per order in practice), so a later order that reused an ExecID had its fill
silently dropped as a "duplicate" -- unbooked, and the router did not halt.
The key is now (ClOrdID, ExecID), still bounded. A replay of an evicted ID still
books nothing: by then its order's stream is closed and the adapter drops the
report as unsolicited.
"""

from __future__ import annotations

import asyncio

import pytest

from execution.order_gate import AlwaysAllowGate

pytestmark = pytest.mark.unit

SOH = "\x01"


def _router(monkeypatch):
    import execution.fix_router as fr

    router = fr.FIXRouter(gate=AlwaysAllowGate())
    booked = []

    async def _on_fill(fill):
        booked.append((fill.get("cl_ord_id"), fill.get("exec_id")))

    monkeypatch.setattr(router, "_on_fill", _on_fill)
    return router, booked


def test_a_reused_exec_id_on_another_order_is_booked(monkeypatch):
    router, booked = _router(monkeypatch)

    async def go():
        await router._apply_fill({"cl_ord_id": "A", "exec_id": "E1"})
        await router._apply_fill({"cl_ord_id": "B", "exec_id": "E1"})
        await router._apply_fill({"cl_ord_id": "A", "exec_id": "E1"})  # a true redelivery

    asyncio.run(go())
    assert booked == [("A", "E1"), ("B", "E1")]


def _raw(cl, exec_id):
    fields = {
        "35": "8", "11": cl, "37": "V-" + cl, "55": "XAUUSD", "54": "1", "150": "2", "39": "2",
        "14": 1, "32": 1, "31": 1950.0, "6": 1950.0, "151": 0, "17": exec_id,
    }  # fmt: skip
    return (SOH.join(f"{k}={v}" for k, v in fields.items()) + SOH).encode()


def test_an_evicted_exec_id_replayed_after_its_order_closed_books_nothing(monkeypatch):
    import execution.fix_adapter as fa
    import execution.fix_router as fr
    from execution.fix_adapter import FIXAdapter

    monkeypatch.setattr(fa, "_FIX_BACKEND", "quickfix")
    monkeypatch.setattr(fr, "_PAPER_MODE", False)
    monkeypatch.setattr(fr, "SEEN_EXEC_IDS_MAX", 1, raising=False)
    router = fr.FIXRouter(gate=AlwaysAllowGate())
    adapter = FIXAdapter()
    adapter._session_id = "s"
    router._adapter = adapter
    router._fix_available = True
    fills = []

    def _wire(order):
        adapter._handle_pyfixmsg_message(_raw(order.cl_ord_id, "X-" + order.cl_ord_id))

    async def _on_fill(fill):
        fills.append(fill["cl_ord_id"])

    monkeypatch.setattr(adapter, "_send_quickfix", _wire)
    monkeypatch.setattr(router, "_on_fill", _on_fill)

    async def go():
        for cl in ("ord-1", "ord-2"):
            await router._route({"client_order_id": cl, "symbol": "XAU/USD", "direction": "BUY", "units": 1.0})
        adapter._handle_pyfixmsg_message(_raw("ord-1", "X-ord-1"))  # replay of the evicted id
        await asyncio.sleep(0.05)

    asyncio.run(go())
    assert fills == ["ord-1", "ord-2"]
    assert len(router._seen_exec_ids) == 1
