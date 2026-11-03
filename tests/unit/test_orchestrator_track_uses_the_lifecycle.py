"""`orchestrator.track()` publishes through `TaskLifecycle`, and only once.

`ai/bus/lifecycle.py` was written to own the legal transitions of a task and,
until this change, published nothing at all: the orchestrator hand-built an
`AgentMessage` and published it itself, so an illegal transition (`succeeded`
after `failed`) was published as two contradictory frames and a re-announcement
looked like a new step.

These cases pin the behaviour that replaced it:

  1. the message is built by the lifecycle, and the bus is called once — the
     duplicate-publish that this fixed is visible here as a call count
  2. a partial advances the sequence; a repeat of the same status does not
  3. a terminal status is terminal: nothing follows it, and saying so raises
     instead of publishing a contradiction
  4. a status the lifecycle does not have is refused by name
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ai.agent import orchestrator
from ai.agent.orchestrator import OrchestrationPlan, Step, track
from ai.bus.graph import TaskGraph

pytestmark = pytest.mark.unit


class Bus:
    """Records what was published, and answers like the real bus does."""

    def __init__(self) -> None:
        self.published: list[object] = []

    def publish(self, message, *, operator: str):  # duck-typed bus
        self.published.append(message)
        return SimpleNamespace(delivered=1, failed=(), fanout="in-process only", rejected="", operator=operator)


def _plan(task_id: str = "task-1") -> OrchestrationPlan:
    return OrchestrationPlan(
        request="reconcile the paper book",
        graph=TaskGraph(),
        steps=(Step(task_id=task_id, department="system_ops", action="service_health"),),
    )


@pytest.fixture(autouse=True)
def _clear_lifecycles():
    yield
    with orchestrator._LIFECYCLES_LOCK:
        orchestrator._LIFECYCLES.clear()


def test_the_lifecycle_publishes_and_the_bus_is_called_once() -> None:
    bus = Bus()
    deliveries: list[dict] = []
    plan = _plan()

    message = track(plan, "task-1", "running", bus=bus, operator="op-a", deliveries=deliveries)

    assert message.status == "running"
    assert len(bus.published) == 1
    assert deliveries == [
        {
            "task_id": "task-1",
            "status": "running",
            "delivered": 1,
            "failed": [],
            "fanout": "in-process only",
            "rejected": "",
        }
    ]


def test_a_partial_advances_the_sequence_and_a_repeat_does_not() -> None:
    bus = Bus()
    plan = _plan()

    track(plan, "task-1", "running", bus=bus, operator="op-b")
    first = track(plan, "task-1", "partial", bus=bus, operator="op-b")
    repeat = track(plan, "task-1", "partial", bus=bus, operator="op-b")

    assert first.body["sequence"] == 1
    # A re-announcement is still published — a reconnecting subscriber needs it —
    # but it is not a new fragment and does not invent a sequence number.
    assert repeat.body.get("sequence") is None
    assert len(bus.published) == 3


def test_a_terminal_status_cannot_be_followed() -> None:
    bus = Bus()
    plan = _plan()

    track(plan, "task-1", "running", bus=bus, operator="op-c")
    track(plan, "task-1", "failed", bus=bus, operator="op-c")

    with pytest.raises(ValueError, match="terminal"):
        track(plan, "task-1", "succeeded", bus=bus, operator="op-c")

    assert len(bus.published) == 2


def test_a_status_the_lifecycle_does_not_have_is_refused_by_name() -> None:
    bus = Bus()
    plan = _plan()

    track(plan, "task-1", "running", bus=bus, operator="op-d")

    with pytest.raises(ValueError, match="not a lifecycle status"):
        track(plan, "task-1", "hibernating", bus=bus, operator="op-d")


def test_an_unknown_task_is_a_key_error_not_a_silent_no_op() -> None:
    with pytest.raises(KeyError, match="no task"):
        track(_plan(), "task-9", "running", bus=Bus(), operator="op-e")
