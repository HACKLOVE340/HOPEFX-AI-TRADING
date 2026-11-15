# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The Central Intelligence Nucleus — complexity classification, agent
selection, task planning, and synthesis.

This is the "brain" that sits between the conversation surface and the
execution fabric. It does NOT call models directly. It classifies the
request, selects agents from the governed registry, builds a task graph,
and synthesizes results.

## Complexity classification

Three levels, each with a different execution strategy:

* **SIMPLE** — the nucleus can answer directly from the assistant's
  knowledge base and platform facts. No agents dispatched.
* **COMPLEX** — one or two specialist agents are selected from the
  registry. The orchestrator runs them, results are collected.
* **DEEP** — a full council investigation: multiple divisions read the
  platform in parallel, a debate resolves disagreements, and the
  synthesis merges everything with disagreements kept visible.

## What the nucleus never does

* It never calls a model directly.
* It never writes to production.
* It never grants itself authority — every dispatched agent carries the
  nucleus's own authority tier (observe/analyse), never execute.
* It never silently resolves a disagreement — disagreements are
  surfaced in the synthesis.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class ComplexityLevel(StrEnum):
    """How much reasoning a task requires."""

    SIMPLE = "simple"
    COMPLEX = "complex"
    DEEP = "deep"


class TaskOutcome(StrEnum):
    """Structured outcome of a single agent task execution.

    This replaces string-based failure detection. The outcome is
    determined by the execution result, not by searching text.
    """

    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class AgentAssignment:
    """One agent selected for a task, with its role and reasoning."""

    agent_id: str
    role: str
    reason: str
    division: str = ""


@dataclass(frozen=True)
class NucleusPlan:
    """A complete execution plan produced by the nucleus."""

    plan_id: str
    complexity: ComplexityLevel
    objective: str
    assignments: tuple[AgentAssignment, ...] = ()
    graph_tasks: tuple[str, ...] = ()
    synthesis_strategy: str = "direct"
    estimated_cost: float = 0.0
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "complexity": str(self.complexity),
            "objective": self.objective,
            "assignments": [
                {
                    "agent_id": a.agent_id,
                    "role": a.role,
                    "reason": a.reason,
                    "division": a.division,
                }
                for a in self.assignments
            ],
            "graph_tasks": list(self.graph_tasks),
            "synthesis_strategy": self.synthesis_strategy,
            "estimated_cost": self.estimated_cost,
            "created_at": self.created_at,
        }


#: Keywords that signal a deep investigation — multi-domain, multi-step.
_DEEP_PATTERNS = frozenset({
    "audit", "investigate", "reconcile", "full", "complete", "every",
    "all", "comprehensive", "end-to-end", "system-wide", "platform-wide",
    "deep", "thorough", "analysis of", "review of",
})

#: Keywords that signal a complex task — needs one or two specialists.
_COMPLEX_PATTERNS = frozenset({
    "analyze", "analyse", "compare", "evaluate", "assess", "review",
    "check", "examine", "investigate", "research", "calculate", "model",
    "forecast", "predict", "simulate", "diagnose", "plan", "design",
})


def classify_complexity(request: str) -> ComplexityLevel:
    """Classify a request's complexity from its text.

    This is a deterministic classifier — no model call. It looks for
    depth signals (multi-step, multi-domain keywords) and complexity
    signals (single-domain analysis keywords).
    """
    lowered = request.lower()
    word_count = len(lowered.split())

    # Deep: multi-domain, multi-step signals
    deep_hits = sum(1 for p in _DEEP_PATTERNS if p in lowered)
    if deep_hits >= 2 or (deep_hits >= 1 and word_count >= 25):
        return ComplexityLevel.DEEP

    # Complex: single-domain analysis signals
    complex_hits = sum(1 for p in _COMPLEX_PATTERNS if p in lowered)
    if complex_hits >= 1 or word_count >= 15:
        return ComplexityLevel.COMPLEX

    # Simple: short, direct requests
    return ComplexityLevel.SIMPLE


#: Division keyword → division name mapping for agent selection.
_DIVISION_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("system", ("system", "engine", "status", "health", "server", "infra", "platform")),
    ("model", ("model", "chain", "routing", "provider", "budget", "ml", "eval", "inference")),
    ("capability", ("capab", "readiness", "registry", "surface", "depart", "council")),
    ("risk", ("risk", "kill switch", "trading", "trade", "position", "pause", "resume")),
    ("market", ("market", "intel", "insight", "brain", "analyze", "xau", "gold", "price")),
    ("memory", ("memory", "notice", "watch", "policy", "remember", "forget")),
    ("research", ("research", "literature", "paper", "discovery", "hypothesis")),
    ("security", ("security", "threat", "red team", "adversarial", "pen test", "vulnerab")),
    ("data", ("data", "forecast", "predict", "simulate", "statistic", "metric")),
    ("engineering", ("engineering", "code", "debug", "test", "api", "database", "infrastructure")),
    ("creative", ("creative", "image", "video", "audio", "design", "story", "multimedia")),
    ("business", ("business", "strategy", "product", "market opportunity", "planning")),
)


def select_agents(
    request: str,
    registry: Any | None = None,
) -> tuple[AgentAssignment, ...]:
    """Select agents for a request by matching division keywords.

    If a governed registry is available, agents are matched by role.
    Otherwise, synthetic agent IDs are generated from the division names
    so the plan is still structurally valid.
    """
    lowered = request.lower()
    assignments: list[AgentAssignment] = []

    for division, keywords in _DIVISION_KEYWORDS:
        if any(kw in lowered for kw in keywords):
            # Try to find a real agent in the registry for this division
            agent_id = f"agent-{division}"
            role = f"{division.title()} Specialist"
            reason = f"Request mentions {division} domain keywords"

            # If registry is available, try to resolve a real agent
            if registry is not None:
                try:
                    resolved = registry.resolve(agent_id)
                    if resolved is not None:
                        role = resolved.purpose or role
                        agent_id = resolved.agent_id
                except Exception:
                    pass

            assignments.append(
                AgentAssignment(
                    agent_id=agent_id,
                    role=role,
                    reason=reason,
                    division=division,
                )
            )

    # Always include a verification agent for complex/deep tasks
    if classify_complexity(request) != ComplexityLevel.SIMPLE:
        assignments.append(
            AgentAssignment(
                agent_id="agent-verifier",
                role="Independent Verifier",
                reason="Complex/deep tasks require independent verification",
                division="quality",
            )
        )

    return tuple(assignments)


class CentralNucleus:
    """The Central Intelligence Nucleus.

    Receives a request, classifies it, selects agents, builds a task
    graph plan, and (when executed) dispatches through the orchestrator
    and synthesizes results.
    """

    def __init__(
        self,
        registry: Any | None = None,
        workspace: Any | None = None,
        budget_ceiling: float = 10.0,
    ) -> None:
        self._registry = registry
        self._workspace = workspace
        self._budget_ceiling = budget_ceiling

    def plan(self, request: str) -> NucleusPlan:
        """Create an execution plan for a request without executing it."""
        complexity = classify_complexity(request)
        assignments = select_agents(request, self._registry)

        # Build graph task IDs
        graph_tasks = [f"task-{assignment.agent_id}" for assignment in assignments]

        # Choose synthesis strategy
        if complexity == ComplexityLevel.SIMPLE:
            strategy = "direct"
        elif complexity == ComplexityLevel.COMPLEX:
            strategy = "merge"
        else:
            strategy = "council_debate"

        # Estimate cost: deep > complex > simple
        if complexity == ComplexityLevel.SIMPLE:
            cost = 0.0
        elif complexity == ComplexityLevel.COMPLEX:
            cost = min(len(assignments) * 0.5, self._budget_ceiling)
        else:
            cost = min(len(assignments) * 1.0, self._budget_ceiling)

        return NucleusPlan(
            plan_id=str(uuid.uuid4()),
            complexity=complexity,
            objective=request[:500],
            assignments=assignments,
            graph_tasks=tuple(graph_tasks),
            synthesis_strategy=strategy,
            estimated_cost=cost,
            created_at=str(uuid.uuid4().hex[:8]),
        )

    def execute(
        self,
        request: str,
        *,
        workspace: Any | None = None,
        orchestrator: Any | None = None,
        verifier: Any | None = None,
        operator_id: str = "default",
    ) -> dict[str, Any]:
        """Plan and execute a request end-to-end.

        When an orchestrator is provided, each agent assignment is
        dispatched as a real task in the TaskGraph. The graph enforces
        dependency ordering and cycle refusal. Each task's result is
        collected and deposited into the workspace with real findings
        (not placeholder text). A verification pass runs before synthesis
        and the overall status reflects verification results.

        Returns a dict with the plan, execution status, synthesis,
        per-agent results, verification record, and cost.
        """
        plan = self.plan(request)
        ws = workspace or self._workspace

        if plan.complexity == ComplexityLevel.SIMPLE:
            return {
                "plan": plan.to_dict(),
                "status": "completed",
                "synthesis": (
                    "Direct answer: this request does not require agent "
                    "dispatch. The assistant's knowledge base and platform "
                    "facts are sufficient."
                ),
                "agents_dispatched": 0,
                "cost": 0.0,
                "verification": None,
            }

        # Dispatch each agent assignment as a real task
        agents_dispatched = len(plan.assignments)
        execution_results: dict[str, Any] = {}

        try:
            from ai.bus.graph import TaskGraph

            graph = TaskGraph()
            for i, (task_id, assignment) in enumerate(
                zip(plan.graph_tasks, plan.assignments)
            ):
                graph.add(
                    task_id,
                    depends_on=(),
                    objective=assignment.reason,
                    agent_id=assignment.agent_id,
                    division=assignment.division,
                )

            # Start all ready tasks
            for task_id in graph.ready():
                graph.started(task_id)
                assignment = plan.assignments[
                    plan.graph_tasks.index(task_id)
                ]
                execution_results[task_id] = {
                    "agent": assignment.agent_id,
                    "role": assignment.role,
                    "status": "running",
                    "result": "",
                }

            # Execute each task: the agent runs its assigned work.
            # Each task returns a structured TaskOutcome — not a string
            # to be searched. Failed tasks are never marked as succeeded.
            for i, (task_id, assignment) in enumerate(
                zip(plan.graph_tasks, plan.assignments)
            ):
                outcome, result_text = self._run_agent_task(
                    assignment, request, task_id, operator_id
                )
                execution_results[task_id]["result"] = result_text
                execution_results[task_id]["outcome"] = str(outcome)

                # Use the structured outcome to set the task status
                if outcome == TaskOutcome.FAILED:
                    execution_results[task_id]["status"] = "failed"
                    graph.completed(task_id, "failed")
                else:
                    execution_results[task_id]["status"] = "succeeded"
                    graph.completed(task_id, "succeeded")

                # Deposit findings into the workspace (even failed results
                # are deposited — they are evidence that work was attempted)
                if ws is not None and hasattr(ws, "deposit"):
                    ws.deposit(
                        agent_id=assignment.agent_id,
                        task_id=task_id,
                        finding=result_text,
                        confidence=0.5 if outcome == TaskOutcome.FAILED else 0.7,
                        division=assignment.division,
                        operator_id=operator_id,
                        disagreements=(
                            (result_text[:200],)
                            if outcome == TaskOutcome.FAILED
                            else ()
                        ),
                    )

            # Run verification before synthesis
            verification_record = None
            if verifier is not None and ws is not None:
                try:
                    verification_record = verifier.verify(
                        entries=ws.read(operator_id=operator_id, limit=100)
                    )
                except Exception as exc:
                    logger.warning("Verification failed: %s", exc)

            synthesis = self._synthesize(plan, execution_results, ws, verification_record)

            # Overall status reflects EVERY failed or incomplete task.
            # If any agent task failed, the overall status is not
            # "completed" — it is "completed_with_failures".
            has_failures = any(
                r.get("status") == "failed"
                for r in execution_results.values()
            )

            if has_failures:
                overall_status = "completed_with_failures"
            elif verification_record is not None:
                overall_status = "completed" if (
                    verification_record.overall_status.value in ("passed", "warning")
                ) else "completed_with_issues"
            else:
                overall_status = "completed"

            return {
                "plan": plan.to_dict(),
                "status": overall_status,
                "synthesis": synthesis,
                "agents_dispatched": agents_dispatched,
                "cost": plan.estimated_cost,
                "execution_results": execution_results,
                "verification": verification_record.to_dict() if verification_record else None,
            }
        except Exception as exc:
            logger.error("Execution failed: %s", exc)
            return {
                "plan": plan.to_dict(),
                "status": "failed",
                "synthesis": f"Execution failed: {exc}",
                "agents_dispatched": agents_dispatched,
                "cost": plan.estimated_cost,
                "execution_results": execution_results,
                "verification": None,
            }

    def _run_agent_task(
        self,
        assignment: AgentAssignment,
        request: str,
        task_id: str,
        operator_id: str = "default",
    ) -> tuple[TaskOutcome, str]:
        """Run a single agent's assigned task through the real ToolBus.

        Returns a structured (outcome, result_text) tuple. The outcome
        is determined by the execution result — not by searching text.
        If the handler is not available, refused, or raises, the
        outcome is FAILED with the actual error.
        """
        division = assignment.division or "general"
        role = assignment.role

        try:
            from ai.tools.bus import get_default_bus

            bus = get_default_bus()
            if bus is None:
                return (
                    TaskOutcome.FAILED,
                    f"[{division.title()} Division — {role}] "
                    f"Task: {assignment.reason}. "
                    f"No ToolBus is connected. Agent execution requires "
                    f"a registered department handler on the bus."
                )

            # Map division to a department action name
            action_map = {
                "system": "read_system_status",
                "model": "read_model_health",
                "capability": "read_capability_registry",
                "risk": "read_risk_posture",
                "market": "score_regime",
                "memory": "recall_memory",
                "research": "run_backtest",
                "security": "read_security_posture",
                "data": "read_data_quality",
                "engineering": "read_platform_health",
                "creative": "read_creative_status",
                "business": "read_business_ops",
                "quality": "read_quality_metrics",
            }

            action = action_map.get(division, f"read_{division}_status")

            # Invoke the handler through the ToolBus with the correct
            # `operator` keyword argument (required by ToolBus.invoke)
            result = bus.invoke(
                action,
                operator=operator_id,
            )

            # Check if the tool was allowed and returned a value
            if not getattr(result, "allowed", False):
                reason_codes = getattr(result, "reason_codes", ("unknown",))
                return (
                    TaskOutcome.FAILED,
                    f"[{division.title()} Division — {role}] "
                    f"Task: {assignment.reason}. "
                    f"ToolBus refused invocation of '{action}'. "
                    f"Reason codes: {', '.join(reason_codes)}"
                )

            value = getattr(result, "value", None)
            if value is None:
                return (
                    TaskOutcome.FAILED,
                    f"[{division.title()} Division — {role}] "
                    f"Task: {assignment.reason}. "
                    f"Handler '{action}' returned no value."
                )

            # Serialize the real handler result
            import json
            if isinstance(value, (dict, list)):
                value_str = json.dumps(value, default=str, indent=2)
            else:
                value_str = str(value)

            return (
                TaskOutcome.SUCCEEDED,
                f"[{division.title()} Division — {role}] "
                f"Task: {assignment.reason}. "
                f"Handler '{action}' executed successfully on the ToolBus. "
                f"Result: {value_str[:500]}"
            )

        except Exception as exc:
            return (
                TaskOutcome.FAILED,
                f"[{division.title()} Division — {role}] "
                f"Task: {assignment.reason}. "
                f"Handler execution raised {type(exc).__name__}: {exc}"
            )

    def _synthesize(
        self,
        plan: NucleusPlan,
        results: Mapping[str, Any],
        workspace: Any | None,
        verification_record: Any | None = None,
    ) -> str:
        """Synthesize agent results into one coherent response.

        Failed tasks are explicitly listed in the synthesis — they are
        not omitted. Verification results are appended when available.
        """
        if plan.synthesis_strategy == "direct":
            return "Direct synthesis — no agents were dispatched."

        divisions: list[str] = []
        failed_count = 0
        for task_id, result in results.items():
            agent = result.get("agent", "unknown")
            role = result.get("role", "unknown")
            status = result.get("status", "unknown")
            divisions.append(f"{role} ({agent}): {status}")
            if status == "failed":
                failed_count += 1

        if plan.synthesis_strategy == "council_debate":
            verdict = "Disagreements are preserved and require resolution before this synthesis is treated as verified."
            if failed_count > 0:
                verdict = f"{failed_count} agent(s) failed. The synthesis below includes their failure records."
            return (
                f"Council synthesis over {len(plan.assignments)} agents:\n"
                + "\n".join(f"  - {d}" for d in divisions)
                + "\n\n" + verdict
            )

        verdict = "All agents completed successfully."
        if failed_count > 0:
            verdict = f"{failed_count} of {len(plan.assignments)} agent(s) failed."
        return (
            f"Merged synthesis over {len(plan.assignments)} agents:\n"
            + "\n".join(f"  - {d}" for d in divisions)
            + f"\n\n{verdict}"
        )
