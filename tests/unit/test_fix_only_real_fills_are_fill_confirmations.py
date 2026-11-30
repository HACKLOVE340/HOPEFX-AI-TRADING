"""WP-E (FIX-001/002): every FIX report became a fill_confirmation, and ExecID was dropped.

`FIXRouter._send_fix` turned whatever report `send_order` resolved with into
`{"type": "fill_confirmation", ...}` -- a NEW ack, a zero-quantity report or a
CANCELLED one included -- and kept neither ExecID (17) nor ExecRefID (19), so a
redelivered execution could be applied twice.
"""

from __future__ import annotations

import asyncio

import pytest

from execution.fix_adapter import FIXExecType, FIXFillReport, FIXOrderOutcomeUnknown, FIXSide

pytestmark = pytest.mark.unit


def _report(exec_type, cum=1.0, px=2000.0, exec_id="E1", exec_ref_id=""):
    return FIXFillReport(
        cl_ord_id="C1",
        order_id="O1",
        exec_type=exec_type,
        symbol="XAUUSD",
        side=FIXSide.BUY,
        filled_qty=cum,
        avg_px=px,
        leaves_qty=0.0,
        cum_qty=cum,
        exec_id=exec_id,
        exec_ref_id=exec_ref_id,
    )


class _Adapter:
    def __init__(self, report):
        self.report = report

    async def send_order(self, order):
        return self.report


def _router(report):
    from execution.fix_router import FIXRouter
    from execution.order_gate import AlwaysAllowGate

    r = FIXRouter(gate=AlwaysAllowGate())
    r._adapter = _Adapter(report)
    return r


def _send(router):
    return asyncio.run(router._send_fix("XAUUSD", "long", 1.0, {"mid": 2000.0}))


def test_a_real_fill_carries_exec_id_and_exec_ref_id():
    fill = _send(_router(_report(FIXExecType.FILL, exec_id="E9", exec_ref_id="E8")))
    assert fill["type"] == "fill_confirmation"
    assert fill["exec_id"] == "E9" and fill["exec_ref_id"] == "E8"


def test_a_partial_fill_is_a_fill_marked_partial():
    fill = _send(_router(_report(FIXExecType.PARTIAL_FILL, cum=0.4)))
    assert fill["type"] == "fill_confirmation" and fill["partial"] is True and fill["units"] == 0.4


@pytest.mark.parametrize(
    "report",
    [
        _report(FIXExecType.NEW),
        _report(FIXExecType.FILL, cum=0.0),
        _report(FIXExecType.FILL, px=0.0),
        _report(FIXExecType.CANCELLED, cum=0.0),
    ],
)
def test_anything_else_is_outcome_unknown_not_a_fill(report):
    with pytest.raises(FIXOrderOutcomeUnknown):
        _send(_router(report))


def test_a_redelivered_exec_id_is_applied_once(monkeypatch):
    router = _router(_report(FIXExecType.FILL, exec_id="DUP"))
    seen = []

    async def on_fill(fill):
        seen.append(fill)

    monkeypatch.setattr(router, "_on_fill", on_fill)
    asyncio.run(router._apply_fill(_send(router)))
    asyncio.run(router._apply_fill(_send(router)))
    assert len(seen) == 1
