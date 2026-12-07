"""An algo child order whose outcome is unknown stops the algo; it is never resent.

``execution/algo_orders.py`` slices large orders (TWAP / VWAP / Iceberg) and
sends each child through ``broker_submit_fn``. ``AlgoOrder._submit_child`` read
the answer as ``if result and result.get("success")`` and filed everything else
— a timeout, a connection reset, ``None``, ``{"status": "unknown"}`` and even a
verified ``{"status": "filled"}`` without a ``success`` key (the shape
``SmartRouter`` returns) — as ``"rejected"`` / ``"error"`` and carried on. The
quantity was not counted, so ``remaining_quantity`` still held it and the next
slice (Iceberg's refill loop, TWAP's last-slice remainder) SENT IT AGAIN: an
ambiguous child became a duplicate order (found 2026-11-11). A fill with no
executed size was booked at the requested size.

Ambiguity now stops the algo (``AlgoStatus.ERROR``); the child keeps its label
(``"error"`` for an exception, ``"rejected"`` for an unbookable fill, ``"unknown"``
for an unrecognised answer); a fill is booked at
its executed size (``filled_quantity`` or ``quantity``) and ``status: filled`` is
read as a fill. The answer is read with ``brokers.cancel_outcome``.

Note: in this tree ``SmartRouter._submit_child_order`` takes one dict while
``AlgoOrder`` calls the fn with keywords, so the live wiring raises TypeError
before any child is sent (owner decision, CLAUDE.md). These tests use the
declared keyword ``BrokerSubmitFn`` contract.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def _iceberg(submit, total=5.0, peak=5.0):
    from execution.algo_orders import IcebergOrder

    return IcebergOrder(
        symbol="XAUUSD",
        side="BUY",
        total_quantity=total,
        peak_size=peak,
        refill_delay_seconds=0.0,
        broker_submit_fn=submit,
    )


class _Submit:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls: list[dict] = []

    async def __call__(self, **kwargs):
        self.calls.append(kwargs)
        answer = (
            self.answers.pop(0)
            if self.answers
            else {"success": True, "fill_price": 2000.0, "filled_quantity": kwargs["quantity"]}
        )
        if isinstance(answer, BaseException):
            raise answer
        return answer


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("ambiguous", "label"),
    [
        (TimeoutError("venue slow"), "error"),
        (ConnectionError("reset"), "error"),
        (None, "unknown"),
        ({"status": "unknown", "reason": "timeout:primary"}, "unknown"),
    ],
)
async def test_an_ambiguous_child_is_not_resent(ambiguous, label):
    from execution.algo_orders import AlgoStatus

    submit = _Submit(ambiguous)
    order = _iceberg(submit)

    await order.run()

    assert len(submit.calls) == 1, f"the child answered {ambiguous!r} and was sent {len(submit.calls)} times"
    assert order.status is AlgoStatus.ERROR
    assert order.child_orders[0].status == label


@pytest.mark.asyncio
async def test_a_router_style_fill_is_a_fill():
    from execution.algo_orders import AlgoStatus

    submit = _Submit({"status": "filled", "fill_price": 2000.0, "quantity": 5.0, "order_id": "R-1"})
    order = _iceberg(submit)

    await order.run()

    assert len(submit.calls) == 1, "a verified fill was filed as rejected and the slice was sent again"
    assert order.filled_quantity == 5.0
    assert order.status is AlgoStatus.COMPLETED


@pytest.mark.asyncio
async def test_a_fill_is_booked_at_its_executed_size():
    submit = _Submit(
        {"success": True, "fill_price": 2000.0, "filled_quantity": 2.0},
        {"success": True, "fill_price": 2000.0, "filled_quantity": 3.0},
    )
    order = _iceberg(submit)

    await order.run()

    assert [c["quantity"] for c in submit.calls] == [5.0, 3.0]
    assert order.filled_quantity == 5.0


@pytest.mark.asyncio
async def test_a_fill_without_an_executed_size_is_unknown():
    from execution.algo_orders import AlgoStatus

    submit = _Submit({"success": True, "fill_price": 2000.0})
    order = _iceberg(submit)

    await order.run()

    assert len(submit.calls) == 1
    assert order.filled_quantity == 0.0, "a fill with no executed quantity was booked at the requested size"
    assert order.status is AlgoStatus.ERROR


@pytest.mark.asyncio
async def test_an_explicit_refusal_is_rejected_not_unknown():
    submit = _Submit({"success": False, "reason": "MARKET_HALTED"})
    order = _iceberg(submit, total=0.5, peak=5.0)
    order.cancel()  # one pass only: a refused slice is not the subject here

    child = await order._submit_child(0.5)

    assert child.status == "rejected"
