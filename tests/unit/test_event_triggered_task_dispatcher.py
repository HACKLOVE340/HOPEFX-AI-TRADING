# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Failing-first proof for general event-triggered task execution."""

from __future__ import annotations

from dataclasses import dataclass

from ai.jobs.priority import AgeingPriorityQueue


@dataclass
class FakeRunner:
    calls: list

    def submit(self, **kwargs):
        self.calls.append(kwargs)
        return f"job-{len(self.calls)}"


def test_dispatcher_submits_only_named_registered_tasks_and_preserves_operator():
    from ai.jobs.triggered import TriggeredTask, TriggeredTaskDispatcher

    queue = AgeingPriorityQueue()
    runner = FakeRunner([])
    dispatcher = TriggeredTaskDispatcher(
        queue=queue,
        runner=runner,
        tasks={
            "review-health-sweep": TriggeredTask(
                name="review-health-sweep",
                prompt="Review the failed AI health sweep.",
                build=lambda payload: (lambda report: {"reviewed": payload["task_id"]}),
            )
        },
    )
    queue.push(
        "trigger-1",
        priority="secondary",
        operator="system",
        payload={
            "task": "review-health-sweep",
            "trigger": "health-failure-review-task",
            "message_id": "m1",
            "task_id": "system_ops:1",
            "correlation_id": "c1",
            "trigger_depth": 1,
        },
    )

    assert dispatcher.drain() == 1
    assert len(runner.calls) == 1
    call = runner.calls[0]
    assert call["operator"] == "system"
    assert call["priority"] == "secondary"
    assert call["prompt"] == "Review the failed AI health sweep."
    assert call["work"](lambda _note: None) == {"reviewed": "system_ops:1"}


def test_unknown_task_name_is_refused_without_submitting():
    from ai.jobs.triggered import TriggeredTaskDispatcher

    queue = AgeingPriorityQueue()
    runner = FakeRunner([])
    dispatcher = TriggeredTaskDispatcher(queue=queue, runner=runner, tasks={})
    queue.push(
        "trigger-1",
        priority="critical",
        operator="system",
        payload={"task": "model-invented-task", "trigger": "x"},
    )

    assert dispatcher.drain() == 0
    assert runner.calls == []
    assert dispatcher.failures()
    assert dispatcher.failures()[-1][0] == "unknown_task"


def test_malformed_trigger_payload_is_refused():
    from ai.jobs.triggered import TriggeredTaskDispatcher

    queue = AgeingPriorityQueue()
    runner = FakeRunner([])
    dispatcher = TriggeredTaskDispatcher(queue=queue, runner=runner, tasks={})
    queue.push("bad", priority="secondary", operator="system", payload="not-a-mapping")

    assert dispatcher.drain() == 0
    assert runner.calls == []
    assert dispatcher.failures()[-1][0] == "invalid_payload"


def test_task_factory_failure_is_recorded_and_next_item_still_dispatches():
    from ai.jobs.triggered import TriggeredTask, TriggeredTaskDispatcher

    def broken(_payload):
        raise RuntimeError("fixture")

    queue = AgeingPriorityQueue()
    runner = FakeRunner([])
    dispatcher = TriggeredTaskDispatcher(
        queue=queue,
        runner=runner,
        tasks={
            "broken": TriggeredTask(name="broken", prompt="Broken.", build=broken),
            "good": TriggeredTask(
                name="good",
                prompt="Good.",
                build=lambda payload: (lambda report: payload["message_id"]),
            ),
        },
    )
    queue.push("a", priority="secondary", operator="system", payload={"task": "broken"})
    queue.push(
        "b",
        priority="secondary",
        operator="system",
        payload={"task": "good", "message_id": "m2"},
    )

    assert dispatcher.drain() == 1
    assert len(runner.calls) == 1
    assert dispatcher.failures()[-1][0] == "task_build_failed"


def test_dispatcher_never_accepts_a_callable_from_the_queue_payload():
    from ai.jobs.triggered import TriggeredTask, TriggeredTaskDispatcher

    queue = AgeingPriorityQueue()
    runner = FakeRunner([])
    dispatcher = TriggeredTaskDispatcher(
        queue=queue,
        runner=runner,
        tasks={
            "safe": TriggeredTask(
                name="safe",
                prompt="Safe.",
                build=lambda payload: (lambda report: payload.get("task")),
            )
        },
    )
    queue.push(
        "x",
        priority="secondary",
        operator="system",
        payload={"task": "safe", "work": lambda _r: "unsafe"},
    )

    assert dispatcher.drain() == 0
    assert runner.calls == []
    assert dispatcher.failures()[-1][0] == "invalid_payload"
