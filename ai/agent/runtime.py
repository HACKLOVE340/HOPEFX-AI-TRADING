# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Production execution for §11's read-only orchestration graph.

This is deliberately narrower than the ToolBus: generic orchestration may
coordinate read-only evidence gathering, but it may not acquire approval or
turn a plan into a write. Consequential tools stay on their existing approval
surfaces.
"""

from __future__ import annotations

import asyncio
import contextvars
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

from ai.agent import orchestrator
from ai.agent.orchestrator import Step
from ai.bus.agent_bus import get_agent_bus
from ai.departments import build_tool_bus
from ai.jobs.read_pool import ReadCapacityFull, ReadPool


class OrchestrationRefused(RuntimeError):
    """The declared plan is incomplete or unsafe to execute."""


_MAX_PARALLEL = 24
_MAX_QUEUED = 16
_MIN_DEADLINE_S = 0.5
_MAX_DEADLINE_S = 120.0

# Shared across requests: the default asyncio executor also serves market data.
# A worker reservation stays held until the physical call returns, even if its
# caller times out and discards the result.
_READ_POOL = ReadPool(_MAX_PARALLEL, _MAX_QUEUED)


@dataclass(frozen=True)
class RuntimeReport:
    request: str
    results: dict[str, Any]
    failures: dict[str, str]
    graph: dict[str, Any]
    merged: dict[str, Any]

    @property
    def succeeded(self) -> bool:
        return bool(self.graph.get("complete")) and not self.failures and bool(self.merged.get("complete"))


def execute(
    plan: orchestrator.OrchestrationPlan,
    *,
    tool_bus: Any,
    agent_bus: Any,
    operator: str,
    max_parallel: int = 4,
) -> RuntimeReport:
    """Execute a reviewed plan until its graph settles (synchronous, bounded parallel).

    The allocator has already refused missing and non-read-only actions. This
    function refuses the whole plan when any step is unassignable rather than
    executing a partial plan and presenting the missing work as a result.
    """
    if not operator or not operator.strip():
        raise ValueError("orchestration needs an operator scope")
    if type(max_parallel) is not int or not 1 <= max_parallel <= _MAX_PARALLEL:
        raise ValueError(f"max_parallel must be between 1 and {_MAX_PARALLEL}")
    if plan.unassignable:
        detail = ", ".join(f"{task}: {why}" for task, why in plan.unassignable)
        raise OrchestrationRefused(f"plan contains unassignable work: {detail}")
    if unknown := plan.graph.unknown_dependencies():
        raise OrchestrationRefused("plan has dependencies that were never declared: " + ", ".join(unknown))

    assignments = {assignment.task_id: assignment for assignment in plan.assignments}
    steps = {step.task_id: step for step in plan.steps}
    results: dict[str, Any] = {}
    failures: dict[str, str] = {}

    while True:
        ready = tuple(task_id for task_id in plan.graph.ready() if task_id in assignments)
        if not ready:
            break

        # The graph remains single-writer. Worker threads touch ToolBus only.
        for task_id in ready:
            plan.graph.started(task_id)
            orchestrator.track(plan, task_id, "running", bus=agent_bus, operator=operator)

        def _invoke(task_id: str) -> Any:
            assignment = assignments[task_id]
            step = steps[task_id]
            qualified = f"{assignment.department}.{assignment.action}"
            context = contextvars.copy_context()
            return _READ_POOL.submit(
                lambda: context.run(
                    tool_bus.invoke,
                    qualified,
                    operator=operator,
                    # The assignment's own department, from the plan the runtime
                    # built — never the action under invocation.
                    department=assignment.department,
                    **dict(step.params),
                )
            ).result()

        with ThreadPoolExecutor(
            max_workers=min(max_parallel, len(ready)),
            thread_name_prefix="hopefx-ai-orchestrator",
        ) as pool:
            futures = {pool.submit(contextvars.copy_context().run, _invoke, task_id): task_id for task_id in ready}
            for future in as_completed(futures):
                task_id = futures[future]
                try:
                    tool_result = future.result()
                except Exception as exc:
                    plan.graph.completed(task_id, "failed")
                    failures[task_id] = type(exc).__name__
                    orchestrator.track(plan, task_id, "failed", bus=agent_bus, operator=operator)
                    continue

                if getattr(tool_result, "allowed", False) is not True:
                    plan.graph.completed(task_id, "failed")
                    failures[task_id] = "tool_refused"
                    orchestrator.track(plan, task_id, "failed", bus=agent_bus, operator=operator)
                    continue

                results[task_id] = getattr(tool_result, "value", None)
                plan.graph.completed(task_id, "succeeded")
                orchestrator.track(plan, task_id, "succeeded", bus=agent_bus, operator=operator)

    merged = orchestrator.merge(
        plan, results
    )  # healer: ignore — merge() joins agent result dicts, not a numeric aggregation
    return RuntimeReport(
        request=plan.request,
        results=dict(results),
        failures=dict(failures),
        graph=plan.graph.report(),
        merged=merged,
    )


async def execute_read_only(
    *,
    request: str,
    tools: list[str],
    operator: str,
    deadline_s: float = 30.0,
    params: dict[str, dict[str, Any]] | None = None,
    max_parallel: int = 24,
) -> dict[str, Any]:
    if not operator or not operator.strip():
        raise ValueError("orchestration needs an operator scope")
    if not tools:
        raise OrchestrationRefused("the approved plan has no executable tools")
    if type(max_parallel) is not int or not 1 <= max_parallel <= _MAX_PARALLEL:
        raise ValueError(f"max_parallel must be between 1 and {_MAX_PARALLEL}")
    if not _MIN_DEADLINE_S <= float(deadline_s) <= _MAX_DEADLINE_S:
        raise ValueError("deadline_s must be between 0.5 and 120 seconds")

    steps: list[Step] = []
    for index, qualified in enumerate(tools):
        if "." not in qualified:
            raise OrchestrationRefused(f"{qualified!r} is not a department.action tool name")
        department, action = qualified.split(".", 1)
        steps.append(
            Step(
                task_id=f"tool-{index + 1}",
                department=department,
                action=action,
                params=dict((params or {}).get(qualified) or {}),
            )
        )

    plan = orchestrator.decompose(request, steps)
    if plan.unassignable:
        detail = "; ".join(f"{task}: {why}" for task, why in plan.unassignable)
        raise OrchestrationRefused(detail)

    agent_bus = get_agent_bus()
    tool_bus = build_tool_bus(live_mode=False)
    assignment_by_id = {a.task_id: a for a in plan.assignments}
    step_by_id = {s.task_id: s for s in plan.steps}
    results: dict[str, Any] = {}
    errors: dict[str, str] = {}
    deliveries: list[dict[str, Any]] = []
    started = time.monotonic()
    deadline = started + float(deadline_s)
    # A graph can have more ready nodes than there are workers. Bound physical
    # calls within this run while preserving the graph's declared dependencies.
    slots = asyncio.Semaphore(max_parallel)

    async def run_one(task_id: str) -> tuple[str, bool, Any]:
        async with slots:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return task_id, False, "deadline_exhausted"
            assignment = assignment_by_id[task_id]
            step = step_by_id[task_id]
            qualified = f"{assignment.department}.{assignment.action}"

            def invoke() -> Any:
                if time.monotonic() >= deadline:
                    raise TimeoutError("deadline_exhausted")
                return tool_bus.invoke(
                    qualified,
                    operator=operator,
                    department=assignment.department,
                    **dict(step.params),
                )

            try:
                context = contextvars.copy_context()
                physical = _READ_POOL.submit(lambda: context.run(invoke))
                call = asyncio.wrap_future(physical)
            except ReadCapacityFull:
                return task_id, False, "agent_capacity_full"
            except Exception as exc:
                return task_id, False, f"{type(exc).__name__}: {exc}"
            # A timed-out waiter discards the eventual result; read it anyway
            # so a late failure does not become an unhandled Future warning.
            call.add_done_callback(lambda future: future.exception() if not future.cancelled() else None)
            try:
                value = await asyncio.wait_for(
                    asyncio.shield(call),
                    timeout=remaining,
                )
                if getattr(value, "allowed", False) is not True:
                    return task_id, False, "tool_refused"
                return task_id, True, getattr(value, "value", None)
            except asyncio.CancelledError:
                physical.cancel()
                raise
            except TimeoutError:
                physical.cancel()
                return task_id, False, "deadline_exhausted"
            except Exception as exc:
                return task_id, False, f"{type(exc).__name__}: {exc}"

    while True:
        ready = plan.graph.ready()
        if not ready:
            break
        if time.monotonic() >= deadline:
            for task_id in ready:
                plan.graph.started(task_id)
                orchestrator.track(plan, task_id, "running", bus=agent_bus, operator=operator, deliveries=deliveries)
                plan.graph.completed(task_id, "timed_out")
                orchestrator.track(plan, task_id, "timed_out", bus=agent_bus, operator=operator, deliveries=deliveries)
                errors[task_id] = "deadline_exhausted"
            break

        for task_id in ready:
            plan.graph.started(task_id)
            orchestrator.track(plan, task_id, "running", bus=agent_bus, operator=operator, deliveries=deliveries)

        batch = await asyncio.gather(*(run_one(task_id) for task_id in ready))
        for task_id, ok, value in batch:
            if ok:
                results[task_id] = value
                plan.graph.completed(task_id, "succeeded")
                status = "succeeded"
            else:
                errors[task_id] = str(value)
                status = "timed_out" if value == "deadline_exhausted" else "failed"
                plan.graph.completed(task_id, status)
            orchestrator.track(plan, task_id, status, bus=agent_bus, operator=operator, deliveries=deliveries)

    # The analyzer's nan_leak rule fires on the NAME `.merge(`. This is
    # ai/agent/orchestrator.py::merge, which combines a dict of task results and
    # returns {request, results, missing, unexpected, complete} — no numeric
    # operation, so there is no NaN to leak. Annotated, not un-ruled: the same
    # rule caught a real fabricated-integrity-report defect in ml/cached_series.py.
    merged = orchestrator.merge(
        plan, results
    )  # healer: ignore — nan_leak false positive, merge() returns a dict (ai/agent/orchestrator.py)
    return {
        "plan": plan.summary(),
        "results": merged,
        "errors": errors,
        "tracking": deliveries,
        "elapsed_s": round(time.monotonic() - started, 4),
        "deadline_s": float(deadline_s),
        "max_parallel": max_parallel,
        "max_queued": _MAX_QUEUED,
        "read_only_enforced": True,
    }


__all__ = ["OrchestrationRefused", "RuntimeReport", "execute", "execute_read_only"]
