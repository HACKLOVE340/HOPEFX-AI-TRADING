# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Durable, resumable multi-agent workflows built on ``ai.jobs.durable``.

Each workflow step executes a governed ``ai.agent.loop.run_loop`` under an
approved ``AgentSpec`` (and optional short-lived ``CredentialAuthority`` token).
Governance refusals (suspended/unapproved agent, invalid/revoked credential,
out-of-scope action, or denied tool) raise ``PermanentStepError`` so the
durable runner fails fast instead of retrying a policy decision.
"""

from __future__ import annotations

import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from ai.agent.credentials import CredentialAuthority
from ai.agent.loop import LoopBudget, LoopContext, Plan, run_loop
from ai.agent.registry import AgentRegistry, AgentRegistryError, get_agent_registry
from ai.jobs.durable import (
    DurableTaskRunner,
    DurableTaskStore,
    PermanentStepError,
    RetryPolicy,
    StepContext,
    StepResult,
    StepSpec,
    TaskOutcome,
    TaskSpec,
)

_GOVERNANCE_STOP_REASONS: Final[frozenset[str]] = frozenset(
    {
        "agent_not_approved",
        "agent_credential_invalid",
        "action_outside_agent_scope",
        "tool_denied",
    }
)


@dataclass(frozen=True)
class AgentWorkflowStep:
    """Declarative specification for one governed agent step in a durable DAG."""

    name: str
    agent_id: str
    department: str
    goal: str
    actions: tuple[str, ...]
    depends_on: tuple[str, ...] = ()
    max_steps: int = 3
    max_tool_calls: int = 2
    cost_per_call: float = 0.01


def _make_step_planner(actions: tuple[str, ...]):
    """Deterministic bounded planner that invokes each declared read-only action once."""
    idx = 0

    def _plan(_ctx: LoopContext) -> Plan:
        nonlocal idx
        if idx < len(actions):
            action = actions[idx]
            idx += 1
            return Plan(action=action, rationale=f"Execute governed step action {action}")
        return Plan(action=None, rationale="All declared workflow step actions completed")

    return _plan


def build_agent_workflow(
    name: str,
    steps: Sequence[AgentWorkflowStep],
    *,
    owner: str,
    bus: Any,
    registry: AgentRegistry | None = None,
    credential_authority: CredentialAuthority | None = None,
    credential_actor: str = "platform:durable-workflow",
    max_duration_s: float | None = 300.0,
    max_cost: float | None = 1.0,
    retry: RetryPolicy | None = None,
) -> TaskSpec:
    """Compile a sequence of ``AgentWorkflowStep`` objects into a durable ``TaskSpec``."""
    reg = registry if registry is not None else get_agent_registry()
    compiled: list[StepSpec] = []

    for wf_step in steps:

        def _run_step(ctx: StepContext, *, _step: AgentWorkflowStep = wf_step) -> StepResult:
            credential: str | None = None
            if credential_authority is not None:
                try:
                    credential = credential_authority.issue(_step.agent_id, actor=credential_actor)
                except AgentRegistryError as exc:
                    raise PermanentStepError(f"credential issuance refused for {_step.agent_id}: {exc}") from exc

            run = run_loop(
                department=_step.department,
                goal=_step.goal,
                bus=bus,
                operator=owner,
                planner=_make_step_planner(_step.actions),
                budget=LoopBudget(max_steps=_step.max_steps, max_tool_calls=_step.max_tool_calls),
                agent_id=_step.agent_id,
                registry=reg,
                credential=credential,
                credential_authority=credential_authority,
            )
            if run.stopped_reason in _GOVERNANCE_STOP_REASONS:
                raise PermanentStepError(
                    f"governance refusal in step {_step.name!r} ({_step.agent_id}): {run.stopped_reason}"
                )
            output = {
                "step": _step.name,
                "agent_id": _step.agent_id,
                "department": _step.department,
                "completed": run.completed,
                "stopped_reason": run.stopped_reason,
                "tool_calls": run.tool_calls,
                "tools_called": list(run.tools_called),
                "credential_id": run.credential_id,
                "upstream_steps": sorted(ctx.outputs.keys()),
            }
            return StepResult(output=output, cost=round(run.tool_calls * _step.cost_per_call, 6))

        compiled.append(
            StepSpec(
                name=wf_step.name,
                fn=_run_step,
                depends_on=wf_step.depends_on,
            )
        )

    return TaskSpec(
        name=name,
        steps=compiled,
        owner=owner,
        retry=retry if retry is not None else RetryPolicy(max_attempts=2, base_delay_s=0.0, max_delay_s=0.0),
        max_duration_s=max_duration_s,
        max_cost=max_cost,
    )


def platform_audit_workflow_spec(
    *,
    owner: str,
    bus: Any,
    registry: AgentRegistry | None = None,
    credential_authority: CredentialAuthority | None = None,
    max_duration_s: float | None = 300.0,
    max_cost: float | None = 1.0,
) -> TaskSpec:
    """Standard 4-agent read-only platform audit DAG: data_ops -> (risk_auditor, platform_ops) -> verifier."""
    steps = (
        AgentWorkflowStep(
            name="data_ops",
            agent_id="hopefx.agent.data_ops",
            department="data_ops",
            goal="Verify market data feed health before downstream audit",
            actions=("data_ops.feed_health",),
        ),
        AgentWorkflowStep(
            name="risk_auditor",
            agent_id="hopefx.agent.risk_auditor",
            department="risk_compliance",
            goal="Check drawdown and prop-firm risk posture",
            actions=("risk_compliance.check_drawdown",),
            depends_on=("data_ops",),
        ),
        AgentWorkflowStep(
            name="platform_ops",
            agent_id="hopefx.agent.platform_ops",
            department="system_ops",
            goal="Verify core service health across platform runtime",
            actions=("system_ops.service_health",),
            depends_on=("data_ops",),
        ),
        AgentWorkflowStep(
            name="verifier",
            agent_id="hopefx.agent.verifier",
            department="redteam",
            goal="Confirm acceptance gates and verification readiness",
            actions=("redteam.verify_acceptance_gates",),
            depends_on=("risk_auditor", "platform_ops"),
        ),
    )
    return build_agent_workflow(
        "platform_audit_workflow",
        steps,
        owner=owner,
        bus=bus,
        registry=registry,
        credential_authority=credential_authority,
        max_duration_s=max_duration_s,
        max_cost=max_cost,
    )


def run_durable_agent_workflow(
    spec: TaskSpec,
    *,
    store_path: str | Path | None = None,
    runner: DurableTaskRunner | None = None,
    task_id: str | None = None,
) -> TaskOutcome:
    """Submit and execute a durable agent workflow ``TaskSpec``."""
    if runner is not None:
        tid = runner.submit(spec, task_id=task_id)
        return runner.run(tid, spec)

    if store_path is not None:
        store = DurableTaskStore(str(store_path))
        local_runner = DurableTaskRunner(store, sleep=lambda _s: None)
        tid = local_runner.submit(spec, task_id=task_id)
        return local_runner.run(tid, spec)

    with tempfile.TemporaryDirectory(prefix="hopefx_durable_wf_") as tmp:
        store = DurableTaskStore(str(Path(tmp) / "workflow.sqlite"))
        local_runner = DurableTaskRunner(store, sleep=lambda _s: None)
        tid = local_runner.submit(spec, task_id=task_id)
        return local_runner.run(tid, spec)


__all__ = [
    "AgentWorkflowStep",
    "build_agent_workflow",
    "platform_audit_workflow_spec",
    "run_durable_agent_workflow",
]
