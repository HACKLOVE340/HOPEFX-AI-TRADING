# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Think → Execute → Monitor → Improve. Spec §3 concept 1, and §2's `agent/`.

The spec's scorecard marked agentic loops "implicit only"; measured, they were
absent. A department could answer one question per request and had no way to
take a second step based on the first answer — which is the difference between
a query surface and an agent.

This completes spec §2's four-part anatomy: actions/ was built, memory/ and
awareness/ landed in the two previous commits, and this is agent/.

## Three bounds, all hard

A loop that can call itself is the ordinary way an AI system runs away: it
spends a monthly budget in minutes, or spins on a condition it cannot resolve.
Steps, tool calls and wall-clock are each capped, and hitting any cap stops the
run with a named reason. `completed` stays False, so an exhausted loop cannot be
mistaken for a finished one — the distinction the budget module makes between
"a ceiling" and "a report", applied to time.

## The planner may only choose read-only actions

Not "should not". `permitted_actions()` computes the allowlist from the
department's own registry, filtered to `READ_ONLY`, and a choice outside it stops
the run before anything reaches the bus. The bus would refuse a write action
anyway — they are unimplemented, and gated on approval plus live mode — but a
loop that can *attempt* one is a loop one registry edit away from placing an
order. Defence in depth means the loop refuses first.

## Every call goes through the bus

Never around it. The bus is where the permission registry and
`enforce_agent_action` live; a loop with its own dispatch would be a second door
into the same room, which is the shape `ai/policy/roles.py` exists to prevent.

## The planner is pluggable

A deterministic planner is what the tests drive and what a scheduled health
sweep wants. A model-driven planner — the gateway choosing the next action from
the same allowlist, its choice validated by `validate_output` before it is
trusted — is the same interface, and is why the allowlist is computed rather
than passed in.
"""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LoopBudget:
    """What one run may spend before it is stopped."""

    max_steps: int = 12
    max_tool_calls: int = 6
    max_seconds: float = 60.0


@dataclass(frozen=True)
class Plan:
    """What the planner decided to do next. `action=None` means it is done.

    `params` is what makes the loop useful for anything but zero-argument tools
    — `shadow_place_order` needs a symbol, a side and a quantity, and without
    this the loop could only call tools that take nothing.

    Adding it is also what surfaced the merge-order defect in `ToolBus.invoke`:
    caller context used to be able to overwrite the gate's own `approved_by`.
    The bus now refuses reserved keys outright, so a planner cannot smuggle
    authority through a parameter name.
    """

    action: str | None
    rationale: str = ""
    params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Step:
    phase: str
    detail: str
    at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass
class LoopContext:
    """What the planner is given. Read-only in spirit; it decides, it does not act."""

    department: str
    goal: str
    observations: list[dict[str, Any]] = field(default_factory=list)
    permitted: tuple[str, ...] = ()
    #: What the PLATFORM can do that relates to this goal, derived from the live
    #: route table (`ai/hub/app_surface.py`). Reference only — it is deliberately
    #: a different field from `permitted`, and the two must never be merged.
    #: `permitted` is what the planner may choose; this is what exists. A planner
    #: that treats a line here as callable gets the allowlist refusal below,
    #: which is the correct outcome and is asserted in the loop's tests.
    platform_context: str = ""
    #: Seconds left before this run's deadline, refreshed before every call.
    #: The loop can only REFUSE an overrun after the fact — Python cannot
    #: interrupt arbitrary synchronous code — so this is how an overrun is
    #: avoided rather than merely detected: a planner that knows it has 0.2s
    #: left can return a smaller plan instead of being discarded for being late.
    remaining_seconds: float = 0.0


@dataclass
class LoopRun:
    department: str
    goal: str
    steps: list[Step] = field(default_factory=list)
    tool_calls: int = 0
    tools_called: list[str] = field(default_factory=list)
    observations: list[dict[str, Any]] = field(default_factory=list)
    completed: bool = False
    stopped_reason: str = ""
    #: The approved AgentSpec this run was governed by, when one was named.
    #: Recorded so the evidence can identify the authority, not infer it.
    agent_spec: Any = None
    #: The verified credential identifier when credential verification ran.
    credential_id: str | None = None

    def record(self, phase: str, detail: str) -> None:
        self.steps.append(Step(phase=phase, detail=detail))


def permitted_actions(department: str) -> tuple[str, ...]:
    """The read-only, implemented actions this department's agent may choose.

    Computed from the registry rather than listed here, so a new read action is
    available to the loop automatically and a new WRITE action is not — the
    direction that matters if the two are ever confused.
    """
    from ai.departments import DEPARTMENTS, implemented_actions
    from core.ai_tool_permissions import ToolRisk

    if department not in DEPARTMENTS:
        raise ValueError(f"unknown department {department!r}")
    prefix = f"{department}."
    return tuple(
        action.name
        for action in implemented_actions()
        if action.name.startswith(prefix) and action.risk == ToolRisk.READ_ONLY
    )


def _platform_context(goal: str, limit: int = 12) -> str:
    """What the platform can do about this goal, for the planner to read.

    Without this the catalogue in `ai/hub/app_surface.py` is a control nobody
    runs: derived correctly, exposed on an endpoint, and never reaching the one
    place a decision is made. That is the shape of defect F176 in this
    repository — a check that exists, reads correctly, and never executes.

    Failure here is not allowed to stop a run. An agent that cannot describe the
    platform is less informed; an agent that crashes because it could not is
    worse, and this is context, not a gate.
    """
    try:
        from ai.hub.app_surface import describe_app

        return describe_app().as_prompt(goal, limit=limit)
    except Exception:
        logger.warning("ai.agent: platform context unavailable for this run", exc_info=True)
        return ""


def run_loop(
    *,
    department: str,
    goal: str,
    bus: Any,
    operator: str,
    planner: Callable[[LoopContext], Plan],
    budget: LoopBudget | None = None,
    agent_id: str | None = None,
    registry: Any = None,
    credential: str | None = None,
    credential_authority: Any = None,
) -> LoopRun:
    """Run one bounded Think → Execute → Monitor → Improve cycle.

    With ``agent_id`` the run is governed by that agent's `AgentSpec` in the
    process-wide registry (`ai.agent.registry.get_agent_registry`, or
    ``registry`` when a caller passes one):

    * the agent must resolve for execution (approved) BEFORE the planner is
      asked anything — otherwise the run stops with ``agent_not_approved``;
    * every tool the planner chooses must also pass ``authorize_tool`` for that
      agent, after the department allowlist and before the bus — a denial stops
      the run with ``agent_tool_not_permitted`` and is recorded in the trace;
    * the spec bounds the run: ``timeout_seconds`` caps ``max_seconds`` and
      ``max_budget`` (floored) caps ``max_tool_calls``; the stricter of spec and
      caller wins.

    With ``credential_authority`` (or ``credential``), a valid HMAC agent
    credential presented by ``agent_id`` is also verified before planning and
    re-verified before each tool invocation (halting with
    ``agent_credential_invalid`` on revocation, expiry, or mismatch).

    Without ``agent_id`` nothing here runs and the loop behaves as before.
    """
    budget = budget or LoopBudget()
    permitted = permitted_actions(department)
    run = LoopRun(department=department, goal=goal)
    _span_start_monotonic = time.monotonic()
    if agent_id is not None:
        from ai.agent.registry import AgentRegistryError, get_agent_registry

        registry = get_agent_registry() if registry is None else registry
        try:
            spec = registry.resolve_for_execution(agent_id)
        except AgentRegistryError as exc:
            run.record("govern", f"refused: agent {agent_id!r} may not run: {exc}")
            run.stopped_reason = "agent_not_approved"
            _remember(run)
            return run
        budget = LoopBudget(
            max_steps=budget.max_steps,
            max_tool_calls=max(0, min(budget.max_tool_calls, math.floor(spec.max_budget))),
            max_seconds=min(budget.max_seconds, float(spec.timeout_seconds)),
        )
        run.record(
            "govern",
            f"agent {agent_id!r} v{spec.version} approved; bounds: "
            f"{budget.max_tool_calls} tool call(s), {budget.max_seconds}s",
        )
        # Kept so the evidence journal can name the authority that ran, rather
        # than deriving it back out of a trace string.
        run.agent_spec = spec

    use_credentials = credential_authority is not None or credential is not None
    if use_credentials:
        from ai.agent.credentials import CredentialError

        if (
            agent_id is None
            or credential_authority is None
            or not isinstance(credential, str)
            or not credential.strip()
        ):
            run.record("govern", "refused: agent_id, credential_authority, and credential are required")
            run.stopped_reason = "agent_credential_invalid"
            _remember(run)
            return run
        try:
            verified = credential_authority.verify(credential, presenter=agent_id)
        except CredentialError as exc:
            run.record(
                "govern",
                f"refused: credential invalid for {agent_id!r} ({getattr(exc, 'reason', type(exc).__name__)})",
            )
            run.stopped_reason = "agent_credential_invalid"
            _remember(run)
            return run
        run.credential_id = verified.credential_id

    context = LoopContext(
        department=department,
        goal=goal,
        permitted=permitted,
        platform_context=_platform_context(goal),
    )
    # ONE absolute deadline for the whole run, computed once. Re-deriving a
    # remaining budget per step would let N steps of just-under-the-limit each
    # pass while the run as a whole ran N times over it.
    deadline = time.monotonic() + budget.max_seconds

    def _expired() -> bool:
        return time.monotonic() >= deadline

    for _ in range(budget.max_steps):
        # Checked at the top of every step, and again after each operation
        # below. Checking only here bounded when work was allowed to START, not
        # when it had to be finished: a planner that took 2s against a 1s budget
        # returned `completed=True, stopped_reason="planner_finished"`, and
        # `_remember` wrote that success into memory as a precedent. A ceiling
        # that is only consulted before the work is a report, not a limit.
        if _expired():
            run.stopped_reason = "time_budget_exhausted"
            break

        # ── Think ────────────────────────────────────────────────────────────
        context.remaining_seconds = max(0.0, deadline - time.monotonic())
        try:
            plan = planner(context)
        except Exception as exc:
            logger.exception("ai.agent: planner failed for %s", department)
            run.record("think", f"planner failed: {exc}")
            run.stopped_reason = "planner_failed"
            break
        run.record("think", plan.rationale or "(no rationale given)")

        # Before ACCEPTING the plan, not only before asking for one. A planner
        # that overran has produced an answer the run was not entitled to, and
        # `completed` is what a caller reads to decide whether to act on it.
        if _expired():
            run.record("think", "the run's deadline passed while planning")
            run.stopped_reason = "time_budget_exhausted"
            break

        if plan.action is None:
            run.completed = True
            run.stopped_reason = "planner_finished"
            break

        # The allowlist check, before anything reaches the bus.
        if plan.action not in permitted:
            run.record("think", f"refused: {plan.action} is not permitted for {department}")
            run.stopped_reason = "planner_chose_a_forbidden_action"
            break

        # The agent's own spec, when one governs this run. Never skipped: a
        # denial is recorded and ends the run before anything reaches the bus.
        if agent_id is not None:
            from ai.agent.registry import AgentRegistryError

            try:
                registry.authorize_tool(agent_id, plan.action, raise_on_deny=True)
            except AgentRegistryError as exc:
                run.record("govern", f"refused: {exc}")
                run.stopped_reason = "agent_tool_not_permitted"
                break

        if use_credentials:
            from ai.agent.credentials import CredentialError

            try:
                credential_authority.verify(credential, presenter=agent_id, tool=plan.action)
            except CredentialError as exc:
                run.record(
                    "govern",
                    f"refused: credential invalid before {plan.action} ({getattr(exc, 'reason', type(exc).__name__)})",
                )
                run.stopped_reason = "agent_credential_invalid"
                break

        if run.tool_calls >= budget.max_tool_calls:
            run.stopped_reason = "tool_call_budget_exhausted"
            break

        # ── Execute ──────────────────────────────────────────────────────────
        try:
            result = bus.invoke(
                plan.action,
                operator=operator,
                allowed_actions={plan.action},
                **plan.params,
            )
        except Exception as exc:
            # A refusal is an ANSWER. Retrying it would hammer a closed gate,
            # and the same rule the gateway follows for guardrail rejections
            # applies here: do not loop on a decision.
            run.record("execute", f"{plan.action} was refused: {exc}")
            run.stopped_reason = "tool_refused"
            break

        run.tool_calls += 1
        run.tools_called.append(plan.action)
        run.record("execute", f"called {plan.action}")

        # Rechecked after the call. The result is kept — the work happened and
        # discarding the record of it would make the run less auditable, not
        # more — but the run is over, and it did not complete.
        #
        # What this does NOT do is cancel an overrunning handler. Python cannot
        # interrupt arbitrary synchronous code, and a thread timeout only
        # abandons the waiter while the work carries on; on this platform a tool
        # handler may be mid-way through a broker or database call, so
        # abandoning one is worse than waiting for it. The loop bounds what it
        # STARTS and what it ACCEPTS.
        #
        # Nor is the remaining time passed to the HANDLER, and that is
        # deliberate rather than missed: `ToolBus.invoke` forwards `**context`
        # straight to `registered.handler(**context)`, so an extra keyword would
        # raise TypeError in every handler that does not declare it — every tool
        # on the platform. Giving a handler its deadline needs an opt-in on the
        # registration, the way `wants_operator` already works, and that is a
        # change to the tool contract rather than to this loop. Until then the
        # planner is the only thing told (`LoopContext.remaining_seconds`), and
        # it is the thing that chooses what to start.
        if _expired():
            run.observations.append({"tool": plan.action, "value": getattr(result, "value", None)})
            context.observations.append(run.observations[-1])
            run.record("monitor", f"observed {plan.action}")
            run.record("execute", f"{plan.action} returned after the run's deadline")
            run.stopped_reason = "time_budget_exhausted"
            break

        # ── Monitor ──────────────────────────────────────────────────────────
        observation = {"tool": plan.action, "value": getattr(result, "value", None)}
        run.observations.append(observation)
        context.observations.append(observation)
        run.record("monitor", f"observed {plan.action}")

        # ── Improve ──────────────────────────────────────────────────────────
        # The next Think sees every observation so far, which is what makes this
        # a loop rather than a sequence of independent calls.
        run.record("improve", f"{len(context.observations)} observation(s) available to the next step")
    else:
        run.stopped_reason = run.stopped_reason or "step_budget_exhausted"

    _remember(run)
    _journal(run, operator=operator, budget=budget)
    _emit_invoke_agent_span(run, agent_id=agent_id, start_monotonic=_span_start_monotonic)
    return run


def _emit_invoke_agent_span(run: LoopRun, *, agent_id: str | None, start_monotonic: float) -> None:
    """Best-effort `invoke_agent` GenAI-semconv-shaped span (observability
    only; see `ai.gateway.genai_semconv`). Purely additive: it must never
    fail or slow the run it is observing, and records only identifying
    metadata -- never the goal, a tool argument or an observation.

    Duration is measured with `time.monotonic()`, matching every other
    duration in this module (the deadline, `remaining_seconds`), rather than
    the wall clock `genai_semconv` itself uses for the span's start/end
    timestamps -- those two clocks are independent on purpose.
    """
    try:
        from ai.gateway.genai_semconv import emit_agent_invocation_span

        duration_ms = max(time.monotonic() - start_monotonic, 0.0) * 1_000
        emit_agent_invocation_span(
            agent_id=agent_id or run.department,
            department=run.department,
            success=run.completed,
            duration_ms=duration_ms,
        )
    except Exception:
        logger.debug("ai.agent: invoke_agent span emission failed for %s", run.department, exc_info=True)


def _journal(run: LoopRun, *, operator: str, budget: LoopBudget) -> None:
    """Record the run as governed-task evidence, with its data provenance.

    `_remember` above writes a trace to department memory; this writes the
    answerable account to the governed-task journal, which is what the
    `/api/ai-core/governed-tasks` surface reads. Both are kept because they
    answer different questions and neither can be reconstructed from the other.

    A journal failure never fails the run: the work already happened, and
    losing the record of it is an audit problem, not a reason to discard a
    correct result. It is logged at ERROR so it cannot pass unnoticed.
    """
    try:
        from ai.governed_tasks import Observation, from_loop_run, get_journal
        from ai.live_provenance import classify

        observations = []
        for item in run.observations:
            value = item.get("value")
            # The provenance block lives inside the tool's `summary` (tools return
            # `{summary: {...provenance...}, bars: [...]}`), not at the top level.
            # Reading only the top level silently recorded every observation as
            # `unknown`, which is the failure this whole module exists to catch.
            block = None
            if isinstance(value, dict):
                block = value.get("provenance") or (value.get("summary") or {}).get("provenance")
            available = bool(isinstance(value, dict) and value.get("available") is True)
            observations.append(
                Observation(
                    tool=str(item.get("tool") or ""),
                    available=available,
                    provenance_class=str((block or {}).get("class") or classify(None)),
                    counts_as_live_price=bool((block or {}).get("counts_as_live_price")),
                    source=str((block or {}).get("source") or "unknown"),
                    detail={"keys": sorted(value)[:12]} if isinstance(value, dict) else {},
                )
            )

        spec = getattr(run, "agent_spec", None)
        task = from_loop_run(
            run,
            agent_spec=spec,
            approved_by=getattr(spec, "owner", None),
            bounds={
                "max_steps": budget.max_steps,
                "max_tool_calls": budget.max_tool_calls,
                "max_seconds": budget.max_seconds,
            },
            observations=observations,
        )
        task.operator = operator
        get_journal().append(task)
    except Exception as exc:
        logger.error("governed-task journal write failed for %s: %s", run.department, exc)


def _remember(run: LoopRun) -> None:
    """Persist the run, so a loop is auditable rather than a black box.

    Recorded whatever the outcome, including a refused or forbidden one: a
    planner repeatedly trying to place an order is exactly the thing that must
    not be discoverable only from a log nobody reads.
    """
    try:
        from ai.memory.store import remember

        remember(
            run.department,
            "loop_run",
            {
                "goal": run.goal,
                "completed": run.completed,
                "stopped_reason": run.stopped_reason,
                "tool_calls": run.tool_calls,
                "tools_called": list(run.tools_called),
                "steps": [asdict(step) for step in run.steps],
                "learning_signal": {
                    "completed": run.completed,
                    "stopped_reason": run.stopped_reason,
                    "tool_calls": run.tool_calls,
                    "observations": len(run.observations),
                    "available_results": sum(
                        1
                        for observation in run.observations
                        if isinstance(observation.get("value"), dict) and observation["value"].get("available") is True
                    ),
                    "unavailable_results": sum(
                        1
                        for observation in run.observations
                        if not (
                            isinstance(observation.get("value"), dict) and observation["value"].get("available") is True
                        )
                    ),
                },
            },
        )
    except Exception:
        logger.exception("ai.agent: could not record the loop run for %s", run.department)


__all__ = ["LoopBudget", "LoopContext", "LoopRun", "Plan", "Step", "permitted_actions", "run_loop"]
