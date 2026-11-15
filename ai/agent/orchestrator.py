# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Decompose, allocate, track, merge, resolve. §11's orchestrator row.

## It executes a graph; it does not re-implement ordering

`ai/bus/graph.py` already decides what may run: it refuses a cycle at
construction, offers every task whose dependencies have succeeded, and blocks
dependents of a failure by name. A second scheduler here would be how the graph
stops being the thing that decides — two orderings that agree until the day
they do not, and then disagree silently.

So `decompose` builds a `TaskGraph` and hands it back. `ready()` is the
orchestrator's answer to "what next", and there is no sorting anywhere in this
module.

## Decomposition is declared, not invented

`decompose` takes the steps it is given. Turning "what is gold doing" into a
list of steps is a planner's job and a paid model call; keeping that out of here
makes the graph deterministic, the tests real, and the model's output something
that passes through a contract rather than becoming one.

## Allocation names what it could not place

A step whose department does not exist, or whose action is not implemented, or
whose action would WRITE, is not assigned — and appears in `unassignable` with
the reason. A step dropped from the plan reads, in the report, exactly like a
step that ran and returned nothing.

Write actions are refused outright. The orchestrator plans; acting stays behind
`ai/tools/bus.py` and its two gates, where an operator and an approval exist.

## Merging keeps the silence

`merge` reports which tasks produced nothing, separately from what the others
produced. A result set that simply omits them is one where "no answer" and "no
task" look the same.

## Conflicts go to a debate, never to an average

Two agents reaching opposite conclusions is evidence about the question, not
noise to be smoothed. `ai/debate/session.py` scores the positions and is
allowed to answer UNRESOLVED — which averaging cannot do, and which is the
honest answer when the evidence has not separated the sides.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from ai.bus.graph import TaskGraph
from ai.bus.lifecycle import TaskLifecycle

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Step:
    """One declared unit of a plan."""

    task_id: str
    department: str
    action: str
    depends_on: tuple[str, ...] = ()
    params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Assignment:
    """A step that can actually be carried out, and by what."""

    task_id: str
    department: str
    action: str


@dataclass(frozen=True)
class OrchestrationPlan:
    """The graph, what was allocated, and what could not be."""

    request: str
    graph: TaskGraph
    steps: tuple[Step, ...]
    #: Identity of THIS run. Task ids are only unique within a plan — the runtime
    #: derives them from the tool name, so every request that asks for the same
    #: tool reuses `tool-1`. Lifecycle state keyed by task id alone therefore
    #: leaked between requests: the second request found the first one's finished
    #: lifecycle and its terminal status. The run id is what makes the key unique.
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    assignments: tuple[Assignment, ...] = ()
    #: `(task_id, why)`. Never empty when a step was skipped.
    unassignable: tuple[tuple[str, str], ...] = ()

    def summary(self) -> dict[str, Any]:
        return {
            "request": self.request,
            "steps": len(self.steps),
            "assigned": len(self.assignments),
            "unassignable": [{"task_id": t, "why": w} for t, w in self.unassignable],
            "ready": list(self.graph.ready()),
            "graph": self.graph.report(),
        }


def decompose(request: str, steps: list[Step] | tuple[Step, ...]) -> OrchestrationPlan:
    """Build the graph for `steps`, then allocate them.

    Raises `CycleRefused` if the declared plan contains one — at construction,
    which is the last moment at which nothing has run.
    """
    if not request or not request.strip():
        raise ValueError("an orchestration needs a request it can be traced back to")

    graph = TaskGraph()
    for step in steps:
        graph.add(step.task_id, depends_on=step.depends_on)

    assignments, unassignable = _allocate(steps)
    return OrchestrationPlan(
        request=request,
        graph=graph,
        steps=tuple(steps),
        assignments=assignments,
        unassignable=unassignable,
    )


def _allocate(steps: list[Step] | tuple[Step, ...]) -> tuple[tuple[Assignment, ...], tuple[tuple[str, str], ...]]:
    """Match each step to an implemented, read-only department action."""
    from ai.departments import DEPARTMENTS, implemented_actions

    available = {a.name: a for a in implemented_actions()}
    assigned: list[Assignment] = []
    refused: list[tuple[str, str]] = []

    for step in steps:
        if step.department not in DEPARTMENTS:
            refused.append((step.task_id, f"no department named {step.department!r}"))
            continue
        qualified = f"{step.department}.{step.action}"
        action = available.get(qualified)
        if action is None:
            refused.append(
                (
                    step.task_id,
                    f"{qualified} is not an implemented action; only implemented read-only actions can be allocated, so it cannot be allocated to anything",
                )
            )
            continue
        if action.risk.name != "READ_ONLY":
            refused.append(
                (
                    step.task_id,
                    f"{qualified} is {action.risk.name}, not read-only; the orchestrator plans, and acting "
                    "stays behind the tool bus where an operator and an approval exist",
                )
            )
            continue
        assigned.append(Assignment(task_id=step.task_id, department=step.department, action=step.action))

    return tuple(assigned), tuple(refused)


#: One `TaskLifecycle` per (operator, task). The lifecycle is what knows which
#: transitions are legal and how many partials have been emitted; a fresh one per
#: call would reset the sequence and let a task report `succeeded` twice.
_LIFECYCLES: dict[tuple[str, str], TaskLifecycle] = {}
_LIFECYCLES_LOCK = threading.Lock()

#: The terminal status each finished task reported, so a later report cannot
#: contradict it. The lifecycle is dropped on completion (it would otherwise grow
#: without bound), and dropping it alone was not enough: a fresh lifecycle starts
#: at `queued`, so a second `failed` after `failed` was accepted — the exact
#: contradiction this module says it refuses. Bounded, oldest first, because an
#: orchestrator process outlives any number of tasks.
_TERMINAL_REPORTS: OrderedDict[tuple[str, str], str] = OrderedDict()
_TERMINAL_LIMIT = 2048

#: Status the runtime publishes, and the lifecycle call that reports it. Every
#: name here is also a status `AgentMessage` accepts, which is the point of
#: reusing the lifecycle rather than hand-building the message.
_TRANSITIONS = ("started", "partial", "succeeded", "failed", "cancelled", "timed_out")

#: The status each transition produces, so the message's status is READ from the
#: lifecycle rather than asserted alongside it.
_STATUS_FOR = {
    "started": "running",
    "partial": "partial",
    "succeeded": "succeeded",
    "failed": "failed",
    "cancelled": "cancelled",
    "timed_out": "timed_out",
}


def _record_terminal(key: tuple[str, str], status: str) -> None:
    """Remember a finished task's terminal status, bounded."""
    with _LIFECYCLES_LOCK:
        _TERMINAL_REPORTS[key] = status
        _TERMINAL_REPORTS.move_to_end(key)
        while len(_TERMINAL_REPORTS) > _TERMINAL_LIMIT:
            _TERMINAL_REPORTS.popitem(last=False)


def _terminal_refusal(plan: OrchestrationPlan, task_id: str, status: str) -> str | None:
    """The reason a report must be refused, or None when the task is open."""
    with _LIFECYCLES_LOCK:
        previous = _TERMINAL_REPORTS.get((plan.run_id, task_id))
    if previous is None:
        return None
    return (
        f"task {task_id!r} already reported {previous!r}; {status!r} after a terminal status "
        "would contradict what was already published"
    )


def _lifecycle_for(
    plan: OrchestrationPlan,
    task_id: str,
    *,
    bus: Any,
    operator: str,
    department: str,
) -> TaskLifecycle:
    key = (plan.run_id, task_id)
    with _LIFECYCLES_LOCK:
        existing = _LIFECYCLES.get(key)
        if existing is not None:
            return existing
        created = TaskLifecycle(
            bus,
            operator=operator,
            task_id=task_id,
            sender="orchestrator",
            recipient=department,
            correlation_id=plan.request[:64] or task_id,
        )
        _LIFECYCLES[key] = created
        return created


def track(
    plan: OrchestrationPlan,
    task_id: str,
    status: str,
    *,
    bus: Any,
    operator: str,
    deliveries: list[dict[str, Any]] | None = None,
) -> Any:
    """Publish one task's state change on the agent bus.

    Reuses §12's lifecycle vocabulary rather than inventing a second one, so a
    subscriber written for job progress reads orchestration progress too — and
    so an illegal transition (`succeeded` after `failed`) is refused here rather
    than published as two contradictory frames. `ai/bus/lifecycle.py` was
    written for exactly this and, until now, published nothing at all.

    A repeated report of the status a task is already in is not a transition.
    It is still published, because a caller may be re-announcing state after a
    reconnect, but it does not advance the sequence and does not fabricate a
    partial.
    """
    step = next((s for s in plan.steps if s.task_id == task_id), None)
    if step is None:
        raise KeyError(f"no task {task_id!r} in this plan")

    transition = {
        "running": "started",
        "partial": "partial",
        "succeeded": "succeeded",
        "failed": "failed",
        "cancelled": "cancelled",
        "timed_out": "timed_out",
    }.get(status)
    if transition is None:
        raise ValueError(f"{status!r} is not a lifecycle status; expected one of {_TRANSITIONS}")

    refusal = _terminal_refusal(plan, task_id, status)
    if refusal is not None:
        raise ValueError(refusal)

    lifecycle = _lifecycle_for(plan, task_id, bus=bus, operator=operator, department=step.department)
    body = {"action": step.action, "request": plan.request}

    with _LIFECYCLES_LOCK:
        already = lifecycle.status
    if _STATUS_FOR[transition] == already:
        # Re-announcement, not a transition: publish the state as it stands
        # rather than inventing a sequence number for a fragment that is not one.
        from ai.hub.contracts import AgentMessage

        message = AgentMessage(
            task_id=task_id,
            sender="orchestrator",
            recipient=step.department,
            correlation_id=plan.request[:64] or task_id,
            status=already,  # type: ignore[arg-type]
            body=body,
        )
        delivery = bus.publish(message, operator=operator)
    else:
        # The lifecycle publishes. Publishing again here is what made every task
        # arrive twice on the subscriber, which is how the duplicate was found.
        message = getattr(lifecycle, transition)(**body)
        delivery = lifecycle.last_delivery

    if transition in {"succeeded", "failed", "cancelled", "timed_out"}:
        with _LIFECYCLES_LOCK:
            _LIFECYCLES.pop((plan.run_id, task_id), None)
        _record_terminal((plan.run_id, task_id), _STATUS_FOR[transition])

    if deliveries is not None:
        deliveries.append(
            {
                "task_id": task_id,
                "status": status,
                "delivered": int(getattr(delivery, "delivered", 0) or 0),
                "failed": list(getattr(delivery, "failed", ()) or ()),
                "fanout": str(getattr(delivery, "fanout", "") or ""),
                "rejected": str(getattr(delivery, "rejected", "") or ""),
            }
        )
    return message


def merge(plan: OrchestrationPlan, results: dict[str, Any]) -> dict[str, Any]:
    """Combine what came back, and say what did not.

    `missing` is the point of this function. A result set that omits the tasks
    that answered nothing makes "no answer" and "no task" identical.
    """
    known = [s.task_id for s in plan.steps]
    present = {k: v for k, v in results.items() if k in known}
    missing = tuple(t for t in known if t not in present)
    unexpected = tuple(k for k in results if k not in known)
    return {
        "request": plan.request,
        "results": present,
        "missing": missing,
        "unexpected": unexpected,
        "complete": not missing,
    }


def resolve(*, subject: str, positions: list[Any], now: Any = None) -> Any:
    """Send a conflict to a debate. Never an average.

    Averaging two opposite conclusions produces a number nobody argued for and
    that no evidence supports. `debate` scores the positions and is allowed to
    answer UNRESOLVED, which is the honest outcome when the evidence has not
    separated the sides — and is not an outcome an average can express.

    A single stance is refused by `debate` itself: dressing one position as a
    debate implies an opposing view was sought and found wanting.
    """
    from ai.debate.session import debate

    return debate(subject=subject, positions=positions, now=now)


__all__ = ["Assignment", "OrchestrationPlan", "Step", "decompose", "merge", "resolve", "track"]
