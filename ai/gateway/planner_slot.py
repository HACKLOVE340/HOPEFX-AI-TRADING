# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A model-agnostic planner slot: any model may PROPOSE, none may act.

The slot is filled by a hosted or a local planner, chosen by policy
(``select_planner``). Selection reads two injected facts -- the host report and
the egress policy state (the dict ``ai.gateway.chain.egress_policy_state()``
returns) -- and never calls a planner, a model or the network itself. A hosted
planner is refused unless the egress state says ``hosted_allowed`` is exactly
``True`` AND the policy permits hosted; a malformed or missing state fails
closed. A local planner is refused when its tier's hardware need is not met.

A ``PlanProposal`` is frozen data. It has no execute surface. The only way its
steps ever run is ``dispatch_proposal``, which hands each one to an existing
``ai.frameworks.governance.GovernedToolset`` -- that is, the agent registry's
approved spec, then ``ToolBus.invoke``. There is no second execution path, and
arguments that would bind to ``ToolBus.invoke``'s own keywords (``approved``,
``operator`` ...) are refused when a step is built and again at dispatch.

Not wired into chat, trading or startup. See
``docs/architecture/planner-and-escalation.md``.
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from ai.frameworks.governance import GovernedToolset
from ai.gateway.hardware import HostReport, host_satisfies
from ai.gateway.tiers import HardwareNeed, ModelTier

#: Names ``ToolBus.invoke`` takes itself; as tool arguments they would be read
#: by the bus, not the handler. A superset of the governance toolset's own list
#: (a test pins that).
RESERVED_ARGUMENTS: frozenset[str] = frozenset({"tool", "operator", "approved", "approval_context", "allowed_actions"})


class PlannerKind(enum.Enum):
    LOCAL = "local"
    HOSTED = "hosted"


class PlannerMode(enum.Enum):
    LOCAL_ONLY = "local_only"
    HOSTED_ONLY = "hosted_only"
    LOCAL_FIRST = "local_first"
    HOSTED_FIRST = "hosted_first"


@dataclass(frozen=True)
class ProposedToolCall:
    """One tool call a planner WANTS made. Data only; it cannot run itself."""

    tool: str
    arguments: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.tool, str) or not self.tool.strip():
            raise ValueError("a proposed tool call needs a tool name")
        if not isinstance(self.arguments, Mapping) or not all(isinstance(k, str) for k in self.arguments):
            raise ValueError("arguments must be a mapping with string keys")
        forged = RESERVED_ARGUMENTS & set(self.arguments)
        if forged:
            raise ValueError(f"reserved argument name(s) refused: {sorted(forged)}")
        object.__setattr__(self, "arguments", dict(self.arguments))


@dataclass(frozen=True)
class PlanProposal:
    planner_id: str
    goal: str
    steps: tuple[ProposedToolCall, ...]
    rationale: str = ""


@runtime_checkable
class Planner(Protocol):
    def plan(self, goal: str, context: Mapping[str, Any]) -> PlanProposal: ...


@dataclass(frozen=True)
class PlannerCandidate:
    id: str
    kind: PlannerKind
    tier: ModelTier
    hardware_need: HardwareNeed
    planner: Planner

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("a planner candidate needs an id")
        if not isinstance(self.kind, PlannerKind):
            raise ValueError("kind must be a PlannerKind")
        if not callable(getattr(self.planner, "plan", None)):
            raise ValueError("planner must implement plan(goal, context)")


class PlannerRegistry:
    """In-memory list of candidates. Registering never runs a planner."""

    def __init__(self) -> None:
        self._items: dict[str, PlannerCandidate] = {}

    def register(self, candidate: PlannerCandidate) -> None:
        if candidate.id in self._items:
            raise ValueError(f"planner {candidate.id!r} already registered")
        self._items[candidate.id] = candidate

    def list(self) -> list[PlannerCandidate]:
        return list(self._items.values())


@dataclass(frozen=True)
class PlannerPolicy:
    mode: PlannerMode
    min_tier: ModelTier = ModelTier.S
    prefer_larger: bool = False  # default: cheapest tier first


@dataclass(frozen=True)
class PlannerSelection:
    chosen: PlannerCandidate | None
    reasons: tuple[str, ...] = ()
    skipped: tuple[tuple[str, str], ...] = ()  # (candidate id, why)

    @property
    def refused(self) -> bool:
        return self.chosen is None


def _hosted_allowed(egress_state: object) -> bool:
    return isinstance(egress_state, Mapping) and egress_state.get("hosted_allowed") is True


def select_planner(
    policy: PlannerPolicy,
    registry: PlannerRegistry,
    host: HostReport,
    egress_state: object,
) -> PlannerSelection:
    """Pick a planner or refuse with reasons. Calls nothing and reaches nowhere."""
    mode = policy.mode
    allow_local = mode is not PlannerMode.HOSTED_ONLY
    allow_hosted = mode is not PlannerMode.LOCAL_ONLY
    skipped: list[tuple[str, str]] = []
    pool: dict[PlannerKind, list[PlannerCandidate]] = {PlannerKind.LOCAL: [], PlannerKind.HOSTED: []}
    for c in registry.list():
        why = None
        if c.tier < policy.min_tier:
            why = f"tier {c.tier.name} below policy minimum {policy.min_tier.name}"
        elif c.kind is PlannerKind.LOCAL:
            if not allow_local:
                why = f"policy mode {mode.value} excludes local planners"
            elif not host_satisfies(c.hardware_need, host):
                n = c.hardware_need
                why = f"hardware not met: needs {n.kind} {n.min_vram_gb:g} GB vram, host lacks it"
        elif not allow_hosted:
            why = f"policy mode {mode.value} excludes hosted planners"
        elif not _hosted_allowed(egress_state):
            why = "egress policy does not allow hosted vendors (hosted_allowed is not true)"
        if why:
            skipped.append((c.id, why))
        else:
            pool[c.kind].append(c)
    order = (
        (PlannerKind.HOSTED, PlannerKind.LOCAL)
        if mode in (PlannerMode.HOSTED_FIRST, PlannerMode.HOSTED_ONLY)
        else (PlannerKind.LOCAL, PlannerKind.HOSTED)
    )
    for kind in order:
        if pool[kind]:
            best = (max if policy.prefer_larger else min)(pool[kind], key=lambda c: int(c.tier))
            return PlannerSelection(best, (), tuple(skipped))
    return PlannerSelection(None, (f"no eligible planner under policy {mode.value}",), tuple(skipped))


def dispatch_proposal(proposal: PlanProposal, toolset: GovernedToolset) -> tuple[str, ...]:
    """Hand each step to the governed toolset; stop at the first refusal.

    This is the only bridge from a proposal to execution, and it adds no
    authority: the toolset re-resolves the approved agent on every call, limits
    tools to its spec, refuses reserved arguments, and dispatches only through
    ``ToolBus.invoke`` without an approval.
    """
    if not isinstance(toolset, GovernedToolset):
        raise TypeError("a proposal can only be dispatched through a GovernedToolset")
    outputs: list[str] = []
    for step in proposal.steps:
        out = toolset.call(step.tool, dict(step.arguments))
        outputs.append(out)
        if "REFUSED" in out:
            break
    return tuple(outputs)
