# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Production executor for reviewed read-only orchestration plans.

The planner and graph already existed. This module is the missing runtime:
graph-ready tasks execute in bounded parallel batches through the same ToolBus
every other agent uses, and lifecycle messages travel over the AgentBus.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

from ai.agent.orchestrator import OrchestrationPlan, merge, track

_MAX_PARALLEL = 8


class OrchestrationRefused(RuntimeError):
    """The declared plan is incomplete or unsafe to execute."""


@dataclass(frozen=True)
class RuntimeReport:
    request: str
    results: dict[str, Any]
    failures: dict[str, str]
    graph: dict[str, Any]
    merged: dict[str, Any]

    @property
    def succeeded(self) -> bool:
        return bool(self.graph.get("complete")) and not self.failures and bool(
            self.merged.get("complete")
        )


def execute(
    plan: OrchestrationPlan,
    *,
    tool_bus: Any,
    agent_bus: Any,
    operator: str,
    max_parallel: int = 4,
) -> RuntimeReport:
    """Execute the plan until the graph settles.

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
        raise OrchestrationRefused(
            "plan has dependencies that were never declared: " + ", ".join(unknown)
        )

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
            track(plan, task_id, "running", bus=agent_bus, operator=operator)

        def _invoke(task_id: str) -> Any:
            assignment = assignments[task_id]
            step = steps[task_id]
            qualified = f"{assignment.department}.{assignment.action}"
            return tool_bus.invoke(
                qualified,
                operator=operator,
                allowed_actions={qualified},
                **dict(step.params),
            )

        with ThreadPoolExecutor(
            max_workers=min(max_parallel, len(ready)),
            thread_name_prefix="hopefx-ai-orchestrator",
        ) as pool:
            futures = {pool.submit(_invoke, task_id): task_id for task_id in ready}
            for future in as_completed(futures):
                task_id = futures[future]
                try:
                    tool_result = future.result()
                except Exception as exc:
                    plan.graph.completed(task_id, "failed")
                    failures[task_id] = type(exc).__name__
                    track(plan, task_id, "failed", bus=agent_bus, operator=operator)
                    continue

                if not getattr(tool_result, "allowed", False):
                    plan.graph.completed(task_id, "failed")
                    failures[task_id] = "tool_refused"
                    track(plan, task_id, "failed", bus=agent_bus, operator=operator)
                    continue

                results[task_id] = getattr(tool_result, "value", None)
                plan.graph.completed(task_id, "succeeded")
                track(plan, task_id, "succeeded", bus=agent_bus, operator=operator)

    merged = merge(plan, results)
    return RuntimeReport(
        request=plan.request,
        results=dict(results),
        failures=dict(failures),
        graph=plan.graph.report(),
        merged=merged,
    )


__all__ = ["OrchestrationRefused", "RuntimeReport", "execute"]
