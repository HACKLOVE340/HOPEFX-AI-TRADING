"""Broker invocation and acknowledgement semantics, including paper binding."""

import threading
from types import SimpleNamespace

import pytest

from brokers.paper_trading import PaperTradingBroker
from execution.broker_call import call_broker, read_order_answer

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_async_sync_and_sync_returning_awaitable():
    loop_thread = threading.get_ident()

    async def async_method(value):
        assert threading.get_ident() == loop_thread
        return value + 1

    def sync_method(value):
        assert threading.get_ident() != loop_thread
        return value + 2

    def wrapped(value):
        return async_method(value)

    assert await call_broker(async_method, 1) == 2
    assert await call_broker(sync_method, 1) == 3
    assert await call_broker(wrapped, 1) == 2


@pytest.mark.asyncio
async def test_errors_propagate_to_caller():
    def broken():
        raise RuntimeError("broker unavailable")

    with pytest.raises(RuntimeError, match="broker unavailable"):
        await call_broker(broken)


@pytest.mark.asyncio
async def test_paper_bound_method_is_not_relooked_up_after_thread_hop(monkeypatch):
    paper = PaperTradingBroker({})
    calls = []

    def original(self, *args, **kwargs):
        calls.append("original")
        return "paper"

    monkeypatch.setattr(PaperTradingBroker, "place_order", original)
    bound = paper.place_order
    paper.place_order = lambda *args, **kwargs: calls.append("replacement")
    assert await call_broker(bound) == "paper"
    assert calls == ["original"]


@pytest.mark.asyncio
async def test_paper_subclass_keeps_its_consistency_hook():
    class Instrumented(PaperTradingBroker):
        def invoke_consistent(self, method, *args, **kwargs):
            return ("instrumented", method(*args, **kwargs))

        def test_operation(self):
            return "paper"

    broker = Instrumented({})
    assert await call_broker(broker.test_operation) == ("instrumented", "paper")


@pytest.mark.parametrize(
    "answer,order_id,error",
    [
        (None, None, "no answer"),
        (False, None, "refused"),
        ("rejected", None, "refused"),
        ({"status": "rejected", "id": "x"}, None, "refused"),
        ({"status": "cancelled", "id": "x"}, None, "cancelled"),
        ({"status": "pending"}, None, "no order id"),
        ({"status": "pending", "id": "x"}, "x", None),
        (SimpleNamespace(status=SimpleNamespace(value="filled"), order_id="y"), "y", None),
        (SimpleNamespace(status="open", id="z"), "z", None),
    ],
)
def test_read_order_answer_requires_nonrefused_identified_order(answer, order_id, error):
    actual_id, problem = read_order_answer(answer)
    assert actual_id == order_id
    if error is None:
        assert problem is None
    else:
        assert error in problem
