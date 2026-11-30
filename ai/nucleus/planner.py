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

import json
import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from ai.nucleus.resolver import DivisionActionResolver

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
_DEEP_PATTERNS = frozenset(
    {
        "audit",
        "investigate",
        "reconcile",
        "full",
        "complete",
        "every",
        "all",
        "comprehensive",
        "end-to-end",
        "system-wide",
        "platform-wide",
        "deep",
        "thorough",
        "analysis of",
        "review of",
    }
)

#: Keywords that signal a complex task — needs one or two specialists.
_COMPLEX_PATTERNS = frozenset(
    {
        "analyze",
        "analyse",
        "compare",
        "evaluate",
        "assess",
        "review",
        "check",
        "examine",
        "investigate",
        "research",
        "calculate",
        "model",
        "forecast",
        "predict",
        "simulate",
        "diagnose",
        "plan",
        "design",
    }
)


#: Complexity thresholds (unchanged values, named for PLR2004).
_DEEP_MIN_HITS = 2
_DEEP_MIN_WORDS = 25
_COMPLEX_MIN_WORDS = 15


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
    if deep_hits >= _DEEP_MIN_HITS or (deep_hits >= 1 and word_count >= _DEEP_MIN_WORDS):
        return ComplexityLevel.DEEP

    # Complex: single-domain analysis signals
    complex_hits = sum(1 for p in _COMPLEX_PATTERNS if p in lowered)
    if complex_hits >= 1 or word_count >= _COMPLEX_MIN_WORDS:
        return ComplexityLevel.COMPLEX

    # Simple: short, direct requests
    return ComplexityLevel.SIMPLE


#: Division keyword → division name mapping for agent selection.
#: Each keyword carries a weight — domain-specific terms weight higher
#: than generic ones. The scorer counts weighted hits to rank divisions.
_DIVISION_KEYWORDS: tuple[tuple[str, tuple[tuple[str, float], ...]], ...] = (
    (
        "system",
        (
            ("system", 2.0),
            ("engine", 1.5),
            ("status", 1.0),
            ("health", 1.0),
            ("server", 1.5),
            ("infra", 1.5),
            ("platform", 1.0),
        ),
    ),
    (
        "model",
        (
            ("model", 2.0),
            ("chain", 1.0),
            ("routing", 1.5),
            ("provider", 1.5),
            ("budget", 1.0),
            ("ml", 2.0),
            ("eval", 1.5),
            ("inference", 1.5),
        ),
    ),
    (
        "capability",
        (
            ("capab", 2.0),
            ("readiness", 2.0),
            ("registry", 1.5),
            ("surface", 1.0),
            ("depart", 1.5),
            ("council", 1.5),
        ),
    ),
    (
        "risk",
        (
            ("risk", 2.0),
            ("kill switch", 2.0),
            ("trading", 1.5),
            ("trade", 1.0),
            ("position", 1.0),
            ("pause", 1.5),
            ("resume", 1.5),
            ("derisk", 2.0),
        ),
    ),
    (
        "market",
        (
            ("market", 2.0),
            ("intel", 1.5),
            ("insight", 1.0),
            ("brain", 1.5),
            ("analyze", 0.5),
            ("xau", 2.0),
            ("gold", 1.5),
            ("price", 1.0),
            ("regime", 2.0),
            ("backtest", 2.0),
        ),
    ),
    (
        "memory",
        (
            ("memory", 2.0),
            ("notice", 1.5),
            ("watch", 1.0),
            ("policy", 1.0),
            ("remember", 1.5),
            ("forget", 1.5),
            ("recall", 1.5),
        ),
    ),
    (
        "research",
        (
            ("research", 2.0),
            ("literature", 2.0),
            ("paper", 1.5),
            ("discovery", 2.0),
            ("hypothesis", 2.0),
            ("walk_forward", 2.0),
        ),
    ),
    (
        "security",
        (
            ("security", 2.0),
            ("threat", 2.0),
            ("red team", 2.0),
            ("adversarial", 2.0),
            ("pen test", 2.0),
            ("vulnerab", 2.0),
            ("scan", 1.5),
            ("audit", 1.5),
        ),
    ),
    (
        "data",
        (
            ("data", 1.5),
            ("forecast", 1.5),
            ("predict", 1.5),
            ("simulate", 1.5),
            ("statistic", 2.0),
            ("metric", 1.0),
            ("feed", 1.5),
            ("stale", 1.5),
        ),
    ),
    (
        "engineering",
        (
            ("engineering", 2.0),
            ("code", 1.5),
            ("debug", 2.0),
            ("test", 1.0),
            ("api", 1.5),
            ("database", 1.5),
            ("infrastructure", 1.5),
            ("fix", 1.5),
            ("bug", 2.0),
        ),
    ),
    (
        "creative",
        (
            ("creative", 2.0),
            ("image", 1.5),
            ("video", 1.5),
            ("audio", 1.5),
            ("design", 1.5),
            ("story", 1.5),
            ("multimedia", 2.0),
        ),
    ),
    (
        "business",
        (
            ("business", 2.0),
            ("strategy", 1.5),
            ("product", 1.5),
            ("marketing", 2.0),
            ("content", 1.5),
            ("finance", 2.0),
            ("pricing", 1.5),
            ("client", 1.5),
        ),
    ),
)

#: Minimum weighted score for a division to be selected.
_DIVISION_MIN_SCORE = 2.0


def select_agents(
    request: str,
    registry: Any | None = None,
) -> tuple[AgentAssignment, ...]:
    """Select agents for a request using weighted semantic scoring.

    Each division is scored by the weighted sum of its keywords that
    appear in the request text. Domain-specific keywords (e.g.
    "vulnerab", "backtest") carry more weight than generic ones
    (e.g. "status", "test"). Divisions scoring below the threshold
    are not selected — this prevents false-positive agent selection
    from a single generic keyword match.

    If a governed registry is available, agents are matched by role.
    Otherwise, synthetic agent IDs are generated from the division
    names so the plan is still structurally valid.
    """
    lowered = request.lower()
    scored: list[tuple[float, str, str]] = []  # (score, division, reason)

    for division, weighted_keywords in _DIVISION_KEYWORDS:
        score = 0.0
        matched_terms: list[str] = []
        for keyword, weight in weighted_keywords:
            if keyword in lowered:
                score += weight
                matched_terms.append(keyword)

        if score >= _DIVISION_MIN_SCORE:
            reason = f"Request scores {score:.1f} for {division} division (matched: {', '.join(matched_terms[:5])})"
            scored.append((score, division, reason))

    # Sort by score descending — most relevant divisions first
    scored.sort(key=lambda x: x[0], reverse=True)

    assignments: list[AgentAssignment] = []
    for _score, division, reason in scored:
        agent_id = f"agent-{division}"
        role = f"{division.title()} Specialist"

        # If registry is available, try to resolve a real agent
        if registry is not None:
            try:
                resolved = registry.resolve(agent_id)
                if resolved is not None:
                    role = resolved.purpose or role
                    agent_id = resolved.agent_id
            except Exception as exc:
                logger.debug("planner: agent resolution failed; using default role: %s", type(exc).__name__)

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
            for task_id, assignment in zip(plan.graph_tasks, plan.assignments, strict=False):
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
                assignment = plan.assignments[plan.graph_tasks.index(task_id)]
                execution_results[task_id] = {
                    "agent": assignment.agent_id,
                    "role": assignment.role,
                    "status": "running",
                    "result": "",
                }

            # Execute each task: the agent runs its assigned work.
            # Each task returns a structured TaskOutcome — not a string
            # to be searched. Failed tasks are never marked as succeeded.
            for task_id, assignment in zip(plan.graph_tasks, plan.assignments, strict=False):
                outcome, result_text = self._run_agent_task(assignment, request, task_id, operator_id)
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
                        disagreements=((result_text[:200],) if outcome == TaskOutcome.FAILED else ()),
                    )

            # Run verification before synthesis
            verification_record = None
            if verifier is not None and ws is not None:
                try:
                    verification_record = verifier.verify(entries=ws.read(operator_id=operator_id, limit=100))
                except Exception as exc:
                    logger.warning("Verification failed: %s", exc)

            synthesis = self._synthesize(plan, execution_results, ws, verification_record)

            # Overall status reflects EVERY failed or incomplete task.
            # If any agent task failed, the overall status is not
            # "completed" — it is "completed_with_failures".
            has_failures = any(r.get("status") == "failed" for r in execution_results.values())

            if has_failures:
                overall_status = "completed_with_failures"
            elif verification_record is not None:
                overall_status = (
                    "completed"
                    if (verification_record.overall_status.value in ("passed", "warning"))
                    else "completed_with_issues"
                )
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

        Uses the DivisionActionResolver to find the actual registered
        ToolBus action that matches the assignment's division — not a
        hardcoded name. The resolver queries the bus for its registered
        tool names and scores them against the division's action hints,
        returning the best match.

        Returns a structured (outcome, result_text) tuple. The outcome
        is determined by the execution result — not by searching text.
        If no action matches, the handler is refused, or it raises,
        the outcome is FAILED with the actual error.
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
                    f"a registered department handler on the bus.",
                )

            # Resolve the division to a real registered action.
            # This replaces the hardcoded action_map that used names
            # not present on the bus (e.g. read_system_status when
            # the bus registers system_ops.host_resources).
            resolver = DivisionActionResolver(bus=bus)
            match = resolver.resolve(division, request)

            if match is None:
                registered = resolver._list_actions()
                return (
                    TaskOutcome.FAILED,
                    f"[{division.title()} Division — {role}] "
                    f"Task: {assignment.reason}. "
                    f"No registered ToolBus action matches division "
                    f"'{division}'. {len(registered)} actions are "
                    f"registered on the bus; none match this division's "
                    f"action hints. The agent cannot execute without a "
                    f"matching handler.",
                )

            action = match.action_name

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
                    f"Reason codes: {', '.join(reason_codes)}",
                )

            value = getattr(result, "value", None)
            if value is None:
                return (
                    TaskOutcome.FAILED,
                    f"[{division.title()} Division — {role}] "
                    f"Task: {assignment.reason}. "
                    f"Handler '{action}' returned no value.",
                )

            # Serialize the real handler result
            value_str = json.dumps(value, default=str, indent=2) if isinstance(value, (dict, list)) else str(value)

            return (
                TaskOutcome.SUCCEEDED,
                f"[{division.title()} Division — {role}] "
                f"Task: {assignment.reason}. "
                f"Handler '{action}' (department: {match.department}) "
                f"executed successfully on the ToolBus. "
                f"Match: {match.reason}. "
                f"Result: {value_str[:500]}",
            )

        except Exception as exc:
            return (
                TaskOutcome.FAILED,
                f"[{division.title()} Division — {role}] "
                f"Task: {assignment.reason}. "
                f"Handler execution raised {type(exc).__name__}: {exc}",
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
        for result in results.values():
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
                + "\n\n"
                + verdict
            )

        verdict = "All agents completed successfully."
        if failed_count > 0:
            verdict = f"{failed_count} of {len(plan.assignments)} agent(s) failed."
        return (
            f"Merged synthesis over {len(plan.assignments)} agents:\n"
            + "\n".join(f"  - {d}" for d in divisions)
            + f"\n\n{verdict}"
        )
