"""FIXAdapter.send_order resolved on the FIRST partial fill (independent review of #434).

``_dispatch_exec_report`` popped the pending future on the first PARTIAL_FILL,
so ``send_order`` returned a 1-of-3 fill and every later report for that order
arrived to an empty slot and was dropped as "unsolicited". FIXRouter now uses
``open_order_stream`` on a real backend, but ``send_order`` is still the path
of ``IBKRFIXBridge.place_order``, ``CMEComexBroker`` and ``route_hook``.

Now a recognised, non-terminal report that carries fills leaves the order
pending; the terminal report resolves it, carrying the order's CumQty as
``filled_qty``. Silence after a partial still ends in the timeout ->
``FIXOrderOutcomeUnknown``. FIXRouter's ExecID seen-set is bounded.
"""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.unit


def _report(cl, exec_type, *, cum, last, px, leaves, ord_status=""):
    from execution.fix_adapter import FIXFillReport, FIXSide

    return FIXFillReport(
        cl_ord_id=cl,
        order_id="V-9",
        exec_type=exec_type,
        symbol="XAUUSD",
        side=FIXSide.BUY,
        filled_qty=last,
        avg_px=px,
        leaves_qty=leaves,
        cum_qty=cum,
        raw={"150": exec_type.value},
        ord_status=ord_status,
    )


def _adapter(monkeypatch, reports):
    import execution.fix_adapter as fa
    from execution.fix_adapter import FIXAdapter

    monkeypatch.setattr(fa, "_FIX_BACKEND", "quickfix")
    original = asyncio.wait_for

    async def _fast(awaitable, timeout):
        return await original(awaitable, timeout=0.3)

    monkeypatch.setattr(fa.asyncio, "wait_for", _fast)
    adapter = FIXAdapter()
    adapter._session_id = "s"

    def _wire(order):
        for build in reports:
            adapter._dispatch_exec_report(build(order.cl_ord_id))

    monkeypatch.setattr(adapter, "_send_quickfix", _wire)
    return adapter


def _order(cl="co-part-1"):
    from execution.fix_adapter import FIXOrder, FIXOrdType, FIXSide

    return FIXOrder(symbol="XAUUSD", side=FIXSide.BUY, quantity=3.0, ord_type=FIXOrdType.MARKET, cl_ord_id=cl)


@pytest.mark.asyncio
async def test_send_order_returns_the_terminal_report_not_the_first_partial(monkeypatch):
    from execution.fix_adapter import FIXExecType

    adapter = _adapter(
        monkeypatch,
        [
            lambda c: _report(c, FIXExecType.PARTIAL_FILL, cum=1.0, last=1.0, px=1950.0, leaves=2.0, ord_status="1"),
            lambda c: _report(c, FIXExecType.PARTIAL_FILL, cum=2.0, last=1.0, px=1950.5, leaves=1.0, ord_status="1"),
            lambda c: _report(c, FIXExecType.FILL, cum=3.0, last=1.0, px=1951.0, leaves=0.0, ord_status="2"),
        ],
    )
    report = await adapter.send_order(_order())
    assert report.exec_type == FIXExecType.FILL
    assert report.cum_qty == 3.0 and report.filled_qty == 3.0
    assert "co-part-1" not in adapter._pending


@pytest.mark.asyncio
async def test_a_partial_then_silence_is_outcome_unknown(monkeypatch):
    from execution.fix_adapter import FIXExecType, FIXOrderOutcomeUnknown

    adapter = _adapter(
        monkeypatch,
        [lambda c: _report(c, FIXExecType.PARTIAL_FILL, cum=1.0, last=1.0, px=1950.0, leaves=2.0, ord_status="1")],
    )
    with pytest.raises(FIXOrderOutcomeUnknown, match="1.0"):
        await adapter.send_order(_order("co-part-2"))
    assert "co-part-2" not in adapter._pending


@pytest.mark.asyncio
async def test_a_single_full_fill_is_unchanged(monkeypatch):
    from execution.fix_adapter import FIXExecType

    adapter = _adapter(monkeypatch, [lambda c: _report(c, FIXExecType.FILL, cum=3.0, last=3.0, px=1950.0, leaves=0.0)])
    report = await adapter.send_order(_order("co-full"))
    assert report.cum_qty == 3.0 and report.filled_qty == 3.0


def test_the_router_exec_id_set_is_bounded(monkeypatch):
    import execution.fix_router as fr
    from execution.order_gate import AlwaysAllowGate

    monkeypatch.setattr(fr, "SEEN_EXEC_IDS_MAX", 5, raising=False)
    router = fr.FIXRouter(gate=AlwaysAllowGate())
    applied = []

    async def _on_fill(fill):
        applied.append(fill["exec_id"])

    monkeypatch.setattr(router, "_on_fill", _on_fill)

    async def go():
        for i in range(12):
            await router._apply_fill({"exec_id": f"E{i}"})
        await router._apply_fill({"exec_id": "E11"})  # a recent redelivery is still dropped

    asyncio.run(go())
    assert applied == [f"E{i}" for i in range(12)]
    assert len(router._seen_exec_ids) <= 5


@pytest.mark.asyncio
async def test_a_reject_after_a_held_partial_is_outcome_unknown_not_a_clean_reject(monkeypatch):
    """A zero-quantity REJECTED after a partial must not discard the partial."""
    from execution.fix_adapter import FIXExecType, FIXOrderOutcomeUnknown, FIXOrderRejected

    adapter = _adapter(
        monkeypatch,
        [
            lambda c: _report(c, FIXExecType.PARTIAL_FILL, cum=1.0, last=1.0, px=1950.0, leaves=2.0, ord_status="1"),
            lambda c: _report(c, FIXExecType.REJECTED, cum=0.0, last=0.0, px=0.0, leaves=0.0, ord_status="8"),
        ],
    )
    with pytest.raises(FIXOrderOutcomeUnknown, match="cum_qty=1.0") as exc:
        await adapter.send_order(_order("co-part-rej"))
    assert not isinstance(exc.value, FIXOrderRejected)
