"""Event triggers must refuse forged depth and repeat delivery safely."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from ai.bus.agent_bus import AgentBus
from ai.bus.triggers import DEPTH_KEY, Trigger, TriggerRegistry
from ai.hub.contracts import AgentMessage
from ai.jobs.priority import AgeingPriorityQueue


@pytest.mark.parametrize("depth", [True, -1, "bad", 1.5])
def test_invalid_recursion_depth_never_enqueues(depth: object) -> None:
    bus, queue = AgentBus(), AgeingPriorityQueue()
    registry = TriggerRegistry(bus, queue)
    registry.register(Trigger(name="review", topic="risk", when=lambda _message: True, task="review"), operator="one")

    bus.publish(AgentMessage(task_id="task", sender="agent", recipient="risk", body={DEPTH_KEY: depth}), operator="one")

    assert queue.pop() is None
    assert registry.fired() == 0
    assert any("depth" in why for _name, why in registry.failures())


@pytest.mark.parametrize("ceiling", [True, 0, -1, 1.5])
def test_invalid_depth_ceiling_is_rejected(ceiling: object) -> None:
    with pytest.raises(ValueError, match="max_depth"):
        Trigger(name="review", topic="risk", when=lambda _message: True, task="review", max_depth=ceiling)


def test_concurrent_replay_enqueues_at_most_once_per_operator() -> None:
    bus, queue = AgentBus(), AgeingPriorityQueue()
    registry = TriggerRegistry(bus, queue)
    trigger = Trigger(name="review", topic="risk", when=lambda _message: True, task="review")
    registry.register(trigger, operator="one")
    registry.register(trigger, operator="two")
    message = AgentMessage(task_id="task", sender="agent", recipient="risk")

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _: bus.publish(message, operator="one"), range(32)))
    bus.publish(message, operator="two")

    assert registry.fired() == 2
    assert {queue.pop().operator, queue.pop().operator} == {"one", "two"}
    assert queue.pop() is None


def test_refused_enqueue_can_be_retried_after_capacity_returns() -> None:
    bus, queue = AgentBus(), AgeingPriorityQueue(max_queued=1)
    registry = TriggerRegistry(bus, queue)
    registry.register(Trigger(name="review", topic="risk", when=lambda _message: True, task="review"), operator="one")
    queue.push("other", priority="primary", operator="one")
    message = AgentMessage(task_id="task", sender="agent", recipient="risk")

    bus.publish(message, operator="one")
    assert registry.fired() == 0
    assert queue.pop().id == "other"
    bus.publish(message, operator="one")
    assert registry.fired() == 1
    assert queue.pop().payload["message_id"] == message.message_id
