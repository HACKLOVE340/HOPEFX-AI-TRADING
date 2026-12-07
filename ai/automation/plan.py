# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Governed action plans for computer-use, browser-use and RPA (crosswalk 3.14.05/06/11).

This module never touches the host. It validates a plan and, only when told to
execute, dispatches each step through ``ToolBus.invoke`` -- the same permission
registry and invariant gate every agent tool passes. What actually moves a
mouse or loads a page is whatever handler an operator registers on the bus;
nothing here registers one.

Rules, each enforced in code and tested:

* **Dry-run by default.** ``run(plan)`` returns what WOULD be invoked and calls
  nothing. Execution needs ``dry_run=False`` explicitly.
* **Human approval.** Execution refuses a plan that has not been approved by a
  person other than its proposer. Approval binds to the plan's content digest,
  so editing a step after approval voids it.
* **Fixed action vocabulary per kind.** A computer plan can only screenshot /
  click / type / press a key; a browser plan can only navigate / read / click /
  fill; an RPA plan is a recording of either.
* **Domain allowlist.** Every URL a browser step names must be https and on the
  plan's allowlist (exact host or subdomain); an empty allowlist permits no
  navigation.
* **No trading reach.** A tool name or parameter mentioning order/trade/broker/
  execution/withdraw/transfer/risk/kill-switch is refused at validation.
* **Bus approval per step.** For tools the registry marks ``requires_approval``,
  the runner asks a caller-supplied ``approver`` for an ``ApprovalRef`` bound to
  that exact invocation; without one the bus refuses, and the plan stops.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from ai.tools.bus import ToolBus, ToolDenied
from core.ai_tool_permissions import ApprovalInvocationContext, ApprovalRef

KIND_ACTIONS: dict[str, frozenset[str]] = {
    "computer": frozenset({"computer.screenshot", "computer.click", "computer.type_text", "computer.key"}),
    "browser": frozenset({"browser.navigate", "browser.read_page", "browser.click", "browser.fill"}),
}
KIND_ACTIONS["rpa"] = KIND_ACTIONS["computer"] | KIND_ACTIONS["browser"]

_RESERVED = frozenset({"operator", "approved", "approval_context", "allowed_actions", "tool"})
_FORBIDDEN = re.compile(r"order|trade|broker|execution|withdraw|transfer|kill.?switch|\brisk\b|position", re.I)


class PlanRefused(ValueError):
    def __init__(self, reasons: Sequence[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = tuple(reasons)


@dataclass(frozen=True)
class ActionStep:
    tool: str
    params: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ActionPlan:
    plan_id: str
    kind: str
    proposer: str
    goal: str
    steps: tuple[ActionStep, ...]
    allowed_domains: frozenset[str] = frozenset()

    def digest(self) -> str:
        body = {
            "id": self.plan_id,
            "kind": self.kind,
            "proposer": self.proposer,
            "goal": self.goal,
            "steps": [[s.tool, dict(s.params)] for s in self.steps],
            "domains": sorted(self.allowed_domains),
        }
        return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def _host_allowed(host: str, allowed: frozenset[str]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in (a.lower() for a in allowed))


def validate(plan: ActionPlan) -> list[str]:
    """Return every reason the plan is refused (empty list = valid)."""
    reasons: list[str] = []
    vocab = KIND_ACTIONS.get(plan.kind)
    if vocab is None:
        return [f"unknown plan kind {plan.kind!r}"]
    if not plan.steps:
        reasons.append("plan has no steps")
    if not plan.proposer.strip():
        reasons.append("proposer is required")
    for i, step in enumerate(plan.steps):
        if step.tool not in vocab:
            reasons.append(f"step {i}: {step.tool!r} is not a {plan.kind} action")
        blob = step.tool + " " + json.dumps(dict(step.params), sort_keys=True, default=str)
        if _FORBIDDEN.search(blob):
            reasons.append(f"step {i}: touches a trading/money surface")
        if bad := _RESERVED & set(step.params):
            reasons.append(f"step {i}: reserved parameter names {sorted(bad)}")
        url = step.params.get("url")
        if step.tool == "browser.navigate" and not url:
            reasons.append(f"step {i}: navigate needs a url")
        if url is not None:
            parts = urlsplit(str(url))
            if parts.scheme != "https":
                reasons.append(f"step {i}: only https urls are allowed")
            elif not parts.hostname or not _host_allowed(parts.hostname, plan.allowed_domains):
                reasons.append(f"step {i}: host {parts.hostname!r} is not on the allowlist")
    return reasons


@dataclass(frozen=True)
class StepOutcome:
    index: int
    tool: str
    status: str  # planned | done | denied
    detail: str = ""
    data: str = ""


@dataclass(frozen=True)
class RunReport:
    plan_id: str
    dry_run: bool
    completed: bool
    steps: tuple[StepOutcome, ...]


Approver = Callable[[str, Mapping[str, Any]], tuple[ApprovalRef, ApprovalInvocationContext] | None]


class GovernedActionRunner:
    def __init__(self, bus: ToolBus, *, operator: str, needs_approval: Callable[[str], bool] | None = None) -> None:
        if not operator.strip():
            raise ValueError("operator is required")
        self._bus = bus
        self._operator = operator
        self._needs_approval = needs_approval or (lambda _tool: False)
        self._approvals: dict[str, tuple[str, str]] = {}  # plan_id -> (digest, approver)

    def approve(self, plan: ActionPlan, *, approver: str) -> None:
        if reasons := validate(plan):
            raise PlanRefused(reasons)
        if not approver.strip() or approver == plan.proposer:
            raise PlanRefused(["approver must be a person other than the proposer"])
        self._approvals[plan.plan_id] = (plan.digest(), approver)

    def is_approved(self, plan: ActionPlan) -> bool:
        rec = self._approvals.get(plan.plan_id)
        return rec is not None and rec[0] == plan.digest()

    def run(self, plan: ActionPlan, *, dry_run: bool = True, approver: Approver | None = None) -> RunReport:
        if reasons := validate(plan):
            raise PlanRefused(reasons)
        if dry_run:
            planned = tuple(StepOutcome(i, s.tool, "planned") for i, s in enumerate(plan.steps))
            return RunReport(plan.plan_id, True, False, planned)
        if not self.is_approved(plan):
            raise PlanRefused(["plan is not approved (or changed since approval)"])
        outcomes: list[StepOutcome] = []
        approved_tools = {s.tool for s in plan.steps}
        for i, step in enumerate(plan.steps):
            params = dict(step.params)
            kwargs: dict[str, Any] = {}
            if self._needs_approval(step.tool):
                granted = approver(step.tool, params) if approver else None
                if granted is not None:
                    kwargs = {"approved": granted[0], "approval_context": granted[1]}
            try:
                # The approved plan's own tools are the agent's scope for the
                # invariant gate: nothing outside what the human approved.
                result = self._bus.invoke(
                    step.tool, operator=self._operator, allowed_actions=approved_tools, **kwargs, **params
                )
            except ToolDenied as exc:
                outcomes.append(StepOutcome(i, step.tool, "denied", ",".join(exc.reason_codes)))
                return RunReport(plan.plan_id, False, False, tuple(outcomes))
            outcomes.append(StepOutcome(i, step.tool, "done", data=result.as_prompt_data()))
        return RunReport(plan.plan_id, False, True, tuple(outcomes))
