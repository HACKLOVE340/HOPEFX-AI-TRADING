"""``RiskOrchestrator`` records a hedge, or its close, only from the broker's answer.

``test_hedge_state_matches_reality.py`` fixed the EXCEPTION paths (F81). The
broker's RETURN value was still read loosely (found 2026-11-11):

* ``activate_hedge_mode`` took ``order_id = str(result)`` for any non-dict
  answer, so ``None`` became the order id ``"None"`` and a REJECTED order object
  became a tracked, persisted hedge; a dict that said ``{"status": "rejected",
  "id": ...}`` was recorded too, because only the id was read.
* ``deactivate_hedge_mode`` discarded the close order's answer entirely: a
  ``False``, ``None`` or ``{"status": "rejected"}`` close dropped the short from
  tracking and cleared hedge mode while it stayed open at the venue — the F81
  mirror defect again, through the return value instead of an exception.

The answer is now read with ``brokers.cancel_outcome.interpret_broker_ack``: an
explicit refusal or no answer is a failure; otherwise an order id must be named.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def orchestrator(tmp_path):
    from risk.orchestrator import RiskOrchestrator

    return RiskOrchestrator(state_file=tmp_path / "risk_state.json")


class _Broker:
    def __init__(self, result):
        self.result = result
        self.orders: list[dict] = []

    async def place_order(self, **kwargs):
        self.orders.append(kwargs)
        return self.result


def _rejected_order():
    from brokers.base import Order, OrderSide, OrderStatus, OrderType

    return Order(
        id="REJ-1",
        symbol="XAU_USD",
        side=OrderSide.SELL,
        type=OrderType.MARKET,
        quantity=1000.0,
        status=OrderStatus.REJECTED,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "answer",
    [
        None,
        False,
        {"status": "rejected", "id": "REJ-2", "reason": "INSUFFICIENT_MARGIN"},
        {"success": False, "order_id": "REJ-3"},
        "REJECTED",
    ],
)
async def test_a_refused_or_silent_hedge_is_not_recorded(orchestrator, answer):
    orchestrator._broker = _Broker(answer)

    placed = await orchestrator.activate_hedge_mode("XAU_USD")

    assert placed is False, f"the broker answered {answer!r} and the hedge was reported placed"
    assert orchestrator._hedge_active is False
    assert orchestrator._hedge_positions == []


@pytest.mark.asyncio
async def test_a_rejected_order_object_is_not_recorded(orchestrator):
    orchestrator._broker = _Broker(_rejected_order())

    assert await orchestrator.activate_hedge_mode("XAU_USD") is False
    assert orchestrator._hedge_positions == []


@pytest.mark.asyncio
async def test_an_accepted_order_object_is_recorded_with_its_id(orchestrator):
    order = SimpleNamespace(id="ORD-7", status=SimpleNamespace(value="FILLED"))
    orchestrator._broker = _Broker(order)

    assert await orchestrator.activate_hedge_mode("XAU_USD") is True
    assert orchestrator._hedge_positions[0].order_id == "ORD-7"


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [None, False, {"status": "rejected", "reason": "MARKET_HALTED"}])
async def test_a_refused_close_keeps_the_hedge_tracked(orchestrator, answer):
    broker = _Broker({"id": "ORD-1"})
    orchestrator._broker = broker
    assert await orchestrator.activate_hedge_mode("XAU_USD") is True

    broker.result = answer
    closed = await orchestrator.deactivate_hedge_mode()

    assert closed is False, f"the close answered {answer!r} and hedge mode was reported deactivated"
    assert len(orchestrator._hedge_positions) == 1, "the still-open short was dropped from tracking"
    assert orchestrator._hedge_active is True


@pytest.mark.asyncio
async def test_a_confirmed_close_deactivates(orchestrator):
    broker = _Broker({"id": "ORD-1"})
    orchestrator._broker = broker
    await orchestrator.activate_hedge_mode("XAU_USD")

    broker.result = {"id": "ORD-2", "status": "filled"}

    assert await orchestrator.deactivate_hedge_mode() is True
    assert orchestrator._hedge_positions == []
