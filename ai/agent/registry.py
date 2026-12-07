# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Governed agent registry (domain 31, Agentic AI).

Every agent is declared up front as an immutable `AgentSpec`: who owns it,
what it is for, which model route it uses, which tools it may call, its
permission tier, budget, timeout, memory policy, stop condition and version.

Governance rules, all fail-closed:

* Tools must be names the department/ToolBus permission table already knows
  (`ai.departments.all_actions()`); the tier vocabulary is the existing
  `core.ai_tool_permissions.ToolRisk`. Nothing is duplicated here.
* An agent's tier is a ceiling: a tool whose risk exceeds the tier is refused
  at registration.
* A new agent is `registered`, not runnable. Only `approved` agents resolve for
  execution, and the approver may not be the owner (separation of duties).
* `revoked` is terminal. `suspended` agents may be re-approved.
* `authorize_tool` answers only from the spec; an agent never inherits a tool.
  It is a pre-check in front of the ToolBus, not a replacement for it.
* Every state change lands in an append-only audit trail. All mutation is
  under one lock.

Consulted by `ai.agent.loop.run_loop` (when called with `agent_id`) and by
`ai.assistant.handoff.hand_off` (when `CHAT_ORCHESTRATOR_AGENT_ID` is set),
both through the process-wide `get_agent_registry()`. The application startup
registers and approves the least-privilege `hopefx.assistant.chat` READ_ONLY
AgentSpec via `ai.agent.specs.chat.ensure_chat_agent`; its live chat path passes
that agent id into `run_loop`. The registry is still process-local, and no
specialist/domain-agent roster or live-trading agent is seeded. Every other
named agent remains refused until it is registered and approved.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Any

from core.ai_tool_permissions import ToolRisk

#: Risk ordering, lowest to highest. An agent's tier caps its tools' risk.
_TIER_RANK: Mapping[ToolRisk, int] = MappingProxyType(
    {
        ToolRisk.READ_ONLY: 0,
        ToolRisk.PAPER_TRADING: 1,
        ToolRisk.LIVE_TRADING: 2,
        ToolRisk.IRREVERSIBLE: 3,
    }
)


class AgentStatus(StrEnum):
    REGISTERED = "registered"
    APPROVED = "approved"
    SUSPENDED = "suspended"
    REVOKED = "revoked"


class MemoryPolicy(StrEnum):
    NONE = "none"
    SESSION = "session"
    OPERATOR_SCOPED = "operator_scoped"


class AgentRegistryError(Exception):
    """Base for every refusal raised by the registry."""


class AgentSpecInvalid(AgentRegistryError, ValueError):
    pass


class AgentNotFound(AgentRegistryError, KeyError):
    pass


class AgentNotApproved(AgentRegistryError):
    pass


class InvalidTransition(AgentRegistryError):
    pass


class SeparationOfDutiesViolation(AgentRegistryError):
    pass


class ToolNotPermitted(AgentRegistryError):
    pass


def _nonempty(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AgentSpecInvalid(f"{label} is required")
    return value.strip()


def _positive(value: Any, label: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not value > 0:
        raise AgentSpecInvalid(f"{label} must be a positive number")
    if not math.isfinite(value):
        raise AgentSpecInvalid(f"{label} must be finite")


@dataclass(frozen=True)
class AgentSpec:
    """Immutable declaration of one agent. Shape is validated here; tool names
    and tool risk are validated against the live registry by `AgentRegistry`."""

    agent_id: str
    purpose: str
    owner: str
    model_route: str
    allowed_tools: frozenset[str]
    tier: ToolRisk
    max_budget: float
    timeout_seconds: float
    memory_policy: MemoryPolicy
    stop_condition: str
    version: str

    def __post_init__(self) -> None:
        for label in ("agent_id", "purpose", "owner", "model_route", "stop_condition", "version"):
            _nonempty(getattr(self, label), label)
        _positive(self.max_budget, "max_budget")
        _positive(self.timeout_seconds, "timeout_seconds")
        if not isinstance(self.tier, ToolRisk):
            try:
                object.__setattr__(self, "tier", ToolRisk(self.tier))
            except ValueError as exc:
                raise AgentSpecInvalid(f"unknown permission tier: {self.tier!r}") from exc
        if not isinstance(self.memory_policy, MemoryPolicy):
            try:
                object.__setattr__(self, "memory_policy", MemoryPolicy(self.memory_policy))
            except ValueError as exc:
                raise AgentSpecInvalid(f"unknown memory policy: {self.memory_policy!r}") from exc
        if isinstance(self.allowed_tools, str) or not isinstance(self.allowed_tools, Iterable):
            raise AgentSpecInvalid("allowed_tools must be a collection of tool names")
        tools = frozenset(self.allowed_tools)
        for name in tools:
            _nonempty(name, "tool name")
        object.__setattr__(self, "allowed_tools", tools)


@dataclass(frozen=True)
class AuditEntry:
    at: float
    actor: str
    agent_id: str
    action: str
    from_status: AgentStatus | None
    to_status: AgentStatus | None
    detail: Mapping[str, Any] = field(default_factory=dict)


def _default_known_tools() -> Mapping[str, ToolRisk]:
    """The department action table — the same one the ToolBus and the
    ToolPermissionRegistry are built from."""
    from ai.departments import all_actions

    return {action.name: action.risk for action in all_actions()}


class AgentRegistry:
    def __init__(
        self,
        known_tools: Mapping[str, ToolRisk] | None = None,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        tools = dict(_default_known_tools() if known_tools is None else known_tools)
        for name, risk in tools.items():
            if not isinstance(risk, ToolRisk):
                raise AgentSpecInvalid(f"tool {name!r} has unknown risk {risk!r}")
        self._known_tools: Mapping[str, ToolRisk] = MappingProxyType(tools)
        self._clock = clock
        self._lock = threading.RLock()
        self._specs: dict[str, AgentSpec] = {}
        self._status: dict[str, AgentStatus] = {}
        self._audit: list[AuditEntry] = []

    # -- internals -----------------------------------------------------------

    def _record(self, actor: str, agent_id: str, action: str, frm, to, **detail: Any) -> None:
        self._audit.append(
            AuditEntry(
                at=self._clock(),
                actor=actor,
                agent_id=agent_id,
                action=action,
                from_status=frm,
                to_status=to,
                detail=MappingProxyType(dict(detail)),
            )
        )

    def _require(self, agent_id: str) -> AgentStatus:
        try:
            return self._status[agent_id]
        except KeyError:
            raise AgentNotFound(f"unknown agent: {agent_id!r}") from None

    def _transition(self, agent_id: str, actor: str, to: AgentStatus, allowed_from: set[AgentStatus], **detail) -> None:
        actor = _nonempty(actor, "actor")
        with self._lock:
            current = self._require(agent_id)
            if current not in allowed_from:
                raise InvalidTransition(f"{agent_id}: cannot move {current.value} -> {to.value}")
            self._status[agent_id] = to
            self._record(actor, agent_id, to.value, current, to, **detail)

    # -- public API ----------------------------------------------------------

    def register(self, spec: AgentSpec, *, actor: str | None = None) -> None:
        if not isinstance(spec, AgentSpec):
            raise AgentSpecInvalid("spec must be an AgentSpec")
        unknown = sorted(t for t in spec.allowed_tools if t not in self._known_tools)
        if unknown:
            raise AgentSpecInvalid(f"unknown tools: {unknown}")
        over = sorted(t for t in spec.allowed_tools if _TIER_RANK[self._known_tools[t]] > _TIER_RANK[spec.tier])
        if over:
            raise AgentSpecInvalid(f"tools exceed tier {spec.tier.value}: {over}")
        with self._lock:
            if spec.agent_id in self._specs:
                raise AgentSpecInvalid(f"duplicate agent id: {spec.agent_id}")
            self._specs[spec.agent_id] = spec
            self._status[spec.agent_id] = AgentStatus.REGISTERED
            self._record(
                actor or spec.owner, spec.agent_id, "register", None, AgentStatus.REGISTERED, version=spec.version
            )

    def approve(self, agent_id: str, approver: str) -> None:
        approver = _nonempty(approver, "approver")
        with self._lock:
            self._require(agent_id)
            if approver == self._specs[agent_id].owner:
                raise SeparationOfDutiesViolation(f"{agent_id}: owner may not approve their own agent")
            self._transition(agent_id, approver, AgentStatus.APPROVED, {AgentStatus.REGISTERED, AgentStatus.SUSPENDED})

    def suspend(self, agent_id: str, actor: str, reason: str = "") -> None:
        self._transition(
            agent_id, actor, AgentStatus.SUSPENDED, {AgentStatus.REGISTERED, AgentStatus.APPROVED}, reason=reason
        )

    def revoke(self, agent_id: str, actor: str, reason: str = "") -> None:
        self._transition(
            agent_id,
            actor,
            AgentStatus.REVOKED,
            {AgentStatus.REGISTERED, AgentStatus.APPROVED, AgentStatus.SUSPENDED},
            reason=reason,
        )

    def get(self, agent_id: str) -> AgentSpec:
        with self._lock:
            self._require(agent_id)
            return self._specs[agent_id]

    def status(self, agent_id: str) -> AgentStatus:
        with self._lock:
            return self._require(agent_id)

    def list(self, status: AgentStatus | None = None) -> list[AgentSpec]:
        with self._lock:
            return [s for a, s in sorted(self._specs.items()) if status is None or self._status[a] is status]

    def resolve_for_execution(self, agent_id: str) -> AgentSpec:
        with self._lock:
            current = self._require(agent_id)
            if current is not AgentStatus.APPROVED:
                raise AgentNotApproved(f"{agent_id} is {current.value}; only approved agents may execute")
            return self._specs[agent_id]

    def authorize_tool(self, agent_id: str, tool_name: str, *, raise_on_deny: bool = False) -> bool:
        """True only if the agent is approved and the tool is in its own spec."""
        try:
            spec = self.resolve_for_execution(agent_id)
            if tool_name not in spec.allowed_tools:
                raise ToolNotPermitted(f"{agent_id} may not call {tool_name!r}")
        except AgentRegistryError:
            if raise_on_deny:
                raise
            return False
        return True

    def audit(self) -> tuple[AuditEntry, ...]:
        with self._lock:
            return tuple(self._audit)

    def audit_tool_call(
        self,
        *,
        tool_name: str,
        arguments_hash: str,
        success: bool,
        error: str = "",
        operator: str = "",
        agent_id: str = "",
    ) -> None:
        """Record a tool call in the append-only audit trail.

        Used by ``ai.assistant.toolcalling.ToolCaller`` so that every
        assistant tool call is auditable, consistent with the registry's
        existing governance model. The arguments hash (not the arguments
        themselves) is stored, so sensitive data never enters the trail.
        """
        with self._lock:
            self._record(
                operator or "assistant",
                agent_id,
                f"tool_call:{tool_name}",
                None,
                None,
                tool=tool_name,
                arguments_hash=arguments_hash,
                success=success,
                error=error,
            )


# Seeding: the existing agents (ai/agent/loop.py department loops, the
# ai/assistant/agentic.py chat planner) declare tools and read-only tier in
# code, but no owner, budget unit, model route or version. Seeding them would
# mean inventing those fields, so no seed specs are registered here.

# -- process-wide registry ----------------------------------------------------
#
# One registry per process, so that an agent registered and approved anywhere
# is the same agent every consumer (`ai.agent.loop.run_loop`,
# `ai.assistant.handoff.hand_off`) resolves. It starts EMPTY: with nothing
# registered, every named agent is refused, which is the fail-closed default.

_shared_lock = threading.Lock()
_shared: AgentRegistry | None = None


def get_agent_registry() -> AgentRegistry:
    """The process-wide registry, created empty on first use (thread-safe)."""
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = AgentRegistry()
        return _shared


def reset_agent_registry(registry: AgentRegistry | None = None) -> None:
    """Test hook: drop the shared registry, or replace it with `registry`."""
    global _shared
    with _shared_lock:
        _shared = registry


__all__ = [
    "AgentNotApproved",
    "AgentNotFound",
    "AgentRegistry",
    "AgentRegistryError",
    "AgentSpec",
    "AgentSpecInvalid",
    "AgentStatus",
    "AuditEntry",
    "InvalidTransition",
    "MemoryPolicy",
    "SeparationOfDutiesViolation",
    "ToolNotPermitted",
    "get_agent_registry",
    "reset_agent_registry",
]
