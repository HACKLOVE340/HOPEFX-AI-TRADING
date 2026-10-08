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
import time
from typing import Any

from ai.agent import orchestrator
from ai.agent.orchestrator import Step
from ai.bus.agent_bus import get_agent_bus
from ai.departments import build_tool_bus


class OrchestrationRefused(RuntimeError):
    pass


async def execute_read_only(
    *,
    request: str,
    tools: list[str],
    operator: str,
    deadline_s: float = 30.0,
    params: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if not tools:
        raise OrchestrationRefused("the approved plan has no executable tools")
    if not 0.5 <= float(deadline_s) <= 120.0:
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

    async def run_one(task_id: str) -> tuple[str, bool, Any]:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return task_id, False, "deadline_exhausted"
        assignment = assignment_by_id[task_id]
        step = step_by_id[task_id]
        qualified = f"{assignment.department}.{assignment.action}"
        try:
            value = await asyncio.wait_for(
                asyncio.to_thread(
                    tool_bus.invoke,
                    qualified,
                    operator=operator,
                    allowed_actions={qualified},
                    **dict(step.params),
                ),
                timeout=remaining,
            )
            return task_id, True, getattr(value, "value", value)
        except TimeoutError:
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
                orchestrator.track(
                    plan, task_id, "running", bus=agent_bus, operator=operator, deliveries=deliveries
                )
                plan.graph.completed(task_id, "timed_out")
                orchestrator.track(
                    plan, task_id, "timed_out", bus=agent_bus, operator=operator, deliveries=deliveries
                )
                errors[task_id] = "deadline_exhausted"
            break

        for task_id in ready:
            plan.graph.started(task_id)
            orchestrator.track(
                plan, task_id, "running", bus=agent_bus, operator=operator, deliveries=deliveries
            )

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
            orchestrator.track(
                plan, task_id, status, bus=agent_bus, operator=operator, deliveries=deliveries
            )

    # The analyzer's nan_leak rule fires on the NAME `.merge(`. This is
    # ai/agent/orchestrator.py::merge, which combines a dict of task results and
    # returns {request, results, missing, unexpected, complete} — no numeric
    # operation, so there is no NaN to leak. Annotated, not un-ruled: the same
    # rule caught a real fabricated-integrity-report defect in ml/cached_series.py.
    merged = orchestrator.merge(plan, results)  # healer: ignore — nan_leak false positive, merge() returns a dict (ai/agent/orchestrator.py)
    return {
        "plan": plan.summary(),
        "results": merged,
        "errors": errors,
        "tracking": deliveries,
        "elapsed_s": round(time.monotonic() - started, 4),
        "deadline_s": float(deadline_s),
        "read_only_enforced": True,
    }


__all__ = ["OrchestrationRefused", "execute_read_only"]
