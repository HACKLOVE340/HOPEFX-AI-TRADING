# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The typed surface an agent acts through.

This module exists to give two controls something to gate.

`invariants.enforcement.enforce_agent_action` holds sixteen CONSTITUTIONAL
predicates -- scoped actions, scoped tools, no self-escalation, hard capital
limits, no uncontrolled agent spawning, no strategy reaching production without
a human. Until this bus it had **no production caller at all**, only its own
tests (audit F260). Its docstring names the sentence it exists to satisfy: "per
agent permission scoping enforced at the tool layer, not just prompted". A tool
layer is where that stops being a sentence, and there was no tool layer.

`core.ai_tool_permissions.ToolPermissionRegistry` had one importer and no bus.

**Every invocation passes both, in order, before the callable is reached.**
The registry answers "may this tool be used at all, at this risk tier, with
this approval"; the invariant layer answers "is this agent acting inside the
scope it was granted". Neither subsumes the other: the registry knows nothing
about an agent's capital limit, and the invariants know nothing about whether a
tool is enabled. A call that satisfied only one of them would be exactly the
kind of half-enforced action this audit keeps finding.
"""

from __future__ import annotations

import logging
import inspect
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ai.gateway import audit
from core.ai_tool_permissions import ApprovalInvocationContext, ApprovalRef, ToolPermissionRegistry, parameters_hash

logger = logging.getLogger(__name__)

_AUDIT_LIMIT = 500


class ToolDenied(PermissionError):
    """A gate refused the invocation. The tool was NOT run."""

    def __init__(self, reason_codes: tuple[str, ...], detail: str = "") -> None:
        super().__init__(detail or ", ".join(reason_codes))
        self.reason_codes = reason_codes


@dataclass(frozen=True)
class ToolResult:
    tool: str
    allowed: bool
    value: Any = None
    reason_codes: tuple[str, ...] = field(default_factory=tuple)

    def as_prompt_data(self) -> str:
        """This result, rendered for inclusion in a prompt as UNTRUSTED DATA.

        A tool result is not the agent's own reasoning. `fetch_market_news`
        returns text somebody else published; `scan_secrets` returns file
        contents; a camera frame can show a screen saying anything at all. Fed
        back raw, any of them can carry an instruction the agent then follows.

        `ai.guardrails.input.fence` already handles this correctly, including
        neutralising a closing tag hidden inside the payload -- without which a
        crafted result ends the quarantine early and everything after it reads
        as prompt. This delegates to it rather than keeping a second copy that
        would drift.

        Provided as a method so the safe form is the easy one: a caller building
        a prompt reaches for this instead of `str(result.value)`, and cannot
        forget the step.
        """
        from ai.guardrails.input import fence

        if not self.allowed:
            # A refusal must never render as an empty successful reading -- the
            # same reason `invoke` raises `tool_not_implemented` rather than
            # returning a no-op.
            codes = ", ".join(self.reason_codes) or "no reason given"
            body = f"The tool {self.tool} was REFUSED and produced no result. Reason: {codes}"
        else:
            body = f"Result of {self.tool}:\n{self.value!r}"

        return fence(body, kind="tool_result")


@dataclass
class _Registered:
    handler: Callable[..., Any]
    allowed_actions: frozenset[str]
    #: Whether the handler asked for the authenticated operator by name.
    #:
    #: Decided once at registration rather than at every call, and only for
    #: handlers that declare the parameter. Passing it to everything would break
    #: the eight `recall_memory` handlers, which take an explicit keyword-only
    #: signature with no `**kwargs` — a blast radius out of proportion to the
    #: problem.
    wants_operator: bool = False


#: Keys the permission gate computes for itself. A caller may not supply them
#: as tool parameters — see the note in `invoke`.
_RESERVED_CONTEXT_KEYS: frozenset[str] = frozenset(
    {"action", "allowed_actions", "tool", "allowed_tools", "approved_by", "approval_context"}
)


class ToolBus:
    """Dispatches tool calls through the permission registry and the invariants."""

    def __init__(self, registry: ToolPermissionRegistry, *, live_mode: bool = False) -> None:
        self._registry = registry
        self._live_mode = live_mode
        self._tools: dict[str, _Registered] = {}
        self._audit: list[dict[str, Any]] = []
        self._audit_lock = threading.RLock()

    def register(self, name: str, handler: Callable[..., Any], *, allowed_actions: set[str] | None = None) -> None:
        """Register a handler.

        A handler that declares an `operator` parameter is given the
        **authenticated** operator at call time, and cannot be told a different
        one: `operator` is a named parameter of `invoke`, so it never reaches
        `context` and a caller has no way to supply it.

        That is what makes an operator-scoped tool correct by construction. The
        alternative — accepting `operator` as an ordinary tool parameter — would
        be a cross-operator read through the bus, and it also collided at the
        Python level with `invoke`'s own argument, making such a tool
        permitted, registered and uncallable.
        """
        if not isinstance(name, str) or not name.strip():
            raise ValueError("tool name is required")
        if not callable(handler):
            raise TypeError("tool handler must be callable")
        if name in self._tools:
            raise ValueError(f"duplicate tool registration: {name}")
        wants = False
        try:
            parameters = inspect.signature(handler).parameters
            wants = "operator" in parameters
        except (TypeError, ValueError):
            # A builtin or C callable with no introspectable signature. It
            # cannot have asked for the operator by name, so it does not get it.
            wants = False
        self._tools[name] = _Registered(handler, frozenset(allowed_actions or {name}), wants_operator=wants)

    def audit(self) -> list[dict[str, Any]]:
        with self._audit_lock:
            return list(self._audit)

    def invoke(
        self,
        tool: str,
        *,
        operator: str,
        allowed_actions: set[str] | None = None,
        approved: bool | ApprovalRef = False,
        approval_context: ApprovalInvocationContext | None = None,
        agent: str | None = None,
        department: str | None = None,
        **context: Any,
    ) -> ToolResult:
        """Run `tool`, or raise ToolDenied. Both gates precede one-use dispatch.

        `approval_context` is a server-created value: requester and account scope
        must come from authenticated request state, never from model arguments.
        Its canonical parameter digest must equal the actual handler arguments.

        `agent` names the agent making the request, and it reaches the same
        registry review as everything else rather than a check of its own: an
        agent the registry does not know is refused (least privilege for a role
        nobody provisioned), and an agent that is known but was not granted this
        tool is refused by a different name. Omitting it means the caller is not an
        agent — a human or a server path — and that is passed through as itself
        rather than assumed to be one.

        `department` names the team instead of the member. The agent runtime
        models work as `Assignment(department=…)`, so a path that knows only the
        department can say so exactly, rather than borrowing an arbitrary member's
        identity. Both are the same axis of the same decision: whichever identity
        is named supplies the grant, and naming neither leaves the tool's own
        registration as the scope.
        """
        reason_codes: list[str] = []

        # A temporary chat child may only narrow the department's grant.
        # Context comes from the server-side turn, never from tool parameters.
        from ai.assistant.subagents import enforce_tool_scope

        try:
            enforce_tool_scope(tool, operator)
        except (PermissionError, TimeoutError) as exc:
            self._record_refusal(tool, operator, ("chat_scope_refused",), agent, department)
            raise ToolDenied(("chat_scope_refused",), str(exc)) from exc

        # Gate 1 -- may this tool be used at all, at this risk tier?
        binding: dict[str, Any] = {}
        if isinstance(approved, ApprovalRef) and type(approval_context) is ApprovalInvocationContext:
            try:
                actual_parameters_hash = parameters_hash(context)
            except (TypeError, ValueError):
                actual_parameters_hash = ""
            if approval_context.requester != operator or approval_context.parameters_hash != actual_parameters_hash:
                self._record_refusal(tool, operator, ("approval_binding_mismatch",), agent, department)
                raise ToolDenied(("approval_binding_mismatch",), f"{tool}: approval context does not match invocation")
            binding = {
                "parameters": context,
                "requester": approval_context.requester,
                "scope": approval_context.scope,
            }
        review = self._registry.review(
            tool,
            approved=approved,
            live_mode=self._live_mode,
            agent=agent,
            department=department,
            **binding,
        )
        if not review.allowed:
            reason_codes.extend(review.reason_codes)
            self._record_refusal(tool, operator, tuple(reason_codes), agent, department)
            raise ToolDenied(tuple(reason_codes), f"{tool}: {', '.join(review.reason_codes)}")

        registered = self._tools.get(tool)
        if registered is None:
            # The registry permits it but nothing implements it. Refusing is the
            # only safe answer: a permitted-but-absent tool must not read as a
            # successful no-op.
            self._record_refusal(tool, operator, ("tool_not_implemented",), agent, department)
            raise ToolDenied(("tool_not_implemented",), f"{tool} has no handler")

        # Gate 2 -- is this agent acting inside the scope it was granted?
        from invariants.enforcement import enforce_agent_action

        # The gate's own fields are spread LAST, so nothing a caller passes can
        # displace them.
        #
        # They used to come first with `**context` after, which meant a tool
        # parameter named `approved_by` overwrote the authoritative value this
        # method had just computed — forging approval to the invariant gate.
        # `action`, `tool` and `allowed_tools` were overridable the same way.
        #
        # It was not exploitable when found: no production caller passed
        # arbitrary context, and the other refusals masked it. It became
        # exploitable the moment the agentic loop learned to pass tool
        # parameters, which is the change that surfaced it. A gate whose inputs
        # the caller can rewrite is not a gate.
        if reserved := _RESERVED_CONTEXT_KEYS & set(context):
            # Refused loudly rather than stripped. Silently dropping the key
            # would hide a caller attempting exactly this, and a tool that
            # genuinely needs a parameter by one of these names needs renaming,
            # not accommodating.
            self._record_refusal(tool, operator, ("reserved_context_key",), agent, department)
            raise ValueError(
                f"{tool}: {sorted(reserved)} are reserved by the permission gate and "
                f"may not be passed as tool parameters"
            )

        # ── whose grant is this? ──────────────────────────────────────────────
        # NOT the caller's parameter. `allowed_actions` used to be passed straight
        # into the constitutional check below, and every production call site
        # passed `{the tool it was about to call}` — so
        # `verify_agent_action_authorized(action, allowed_actions)` compared the
        # requested tool against a set containing exactly that tool, and the one
        # predicate standing between an agent and an arbitrary action could not
        # fail. Four call sites did this: api/ai_core_actions.py (the tool name
        # from the request), ai/agent/loop.py (the action from the plan) and
        # ai/agent/runtime.py (the assignment). In each case the caller supplied
        # the grant that authorised the call it was making.
        #
        # The grant now comes from server-side state only:
        #
        #  * an agent was named  -> that agent's provisioned grant, from the
        #    department table. An unknown agent has NO grant, so the check below
        #    refuses it as the constitutional violation it is.
        #  * a department was named -> that department's grant, from the same
        #    table. An unknown department likewise has NO grant.
        #  * neither was named   -> the tool's own registration, which the server
        #    sets at `register()` time and a caller cannot reach. This is the
        #    honest scope for a human or server path: the tool is registered in
        #    this bus, and nothing wider is claimed on its behalf.
        #
        # `allowed_actions` is kept as a parameter because callers pass it, but it
        # is deliberately not authority — the same treatment `approved=True`
        # already gets in the registry, and for the same reason: a caller's
        # assertion about its own permissions is not a permission.
        # Written as one expression because the two branches are the whole rule:
        # an agent's grant, or the tool's own registration. There is no third source.
        if agent is not None:
            grant = set(self._registry.granted_tools(agent))
        elif department is not None:
            grant = set(self._registry.granted_tools_for_department(department))
        else:
            grant = set(registered.allowed_actions)

        request = {
            **context,
            "action": tool,
            "allowed_actions": grant,
            "tool": tool,
            "allowed_tools": set(registered.allowed_actions),
            "approved_by": operator if approved else None,
        }
        result = enforce_agent_action(request)
        # `result.allowed` is False only in ENFORCE mode, and the global default
        # is MONITOR -- so honouring `allowed` would make this gate advisory on a
        # default deployment, which is the exact defect this bus exists to close.
        #
        # `result.blocking` is mode-independent: any CONSTITUTIONAL or CRITICAL
        # violation. The staged-rollout rationale for monitor mode is to avoid
        # breaking EXISTING trading paths while checks are proven; this bus is
        # new and has no existing behaviour to protect, so a constitutional
        # violation here refuses outright. The spec's sentence is "enforced at
        # the tool layer, not just prompted" -- enforced.
        if result.blocking or not result.allowed:
            codes = tuple(getattr(v, "rule", str(v)) for v in getattr(result, "violations", ()))
            reason_codes.extend(codes or ("agent_action_refused",))
            self._record_refusal(tool, operator, tuple(reason_codes), agent, department)
            raise ToolDenied(tuple(reason_codes), f"{tool}: {getattr(result, 'reason', 'refused')}")

        approval_consumed = False
        if self._registry.approval_required(tool):
            if type(approved) is not ApprovalRef or type(approval_context) is not ApprovalInvocationContext:
                # Gate 1 should already refuse this shape. Keep the dispatch
                # boundary independently fail-closed if its contract changes.
                self._record_refusal(tool, operator, ("approval_binding_required",), agent, department)
                raise ToolDenied(("approval_binding_required",), f"{tool}: durable approval context is required")
            approval_consumed = self._registry.consume_approval(
                tool,
                parameters=context,
                requester=approval_context.requester,
                scope=approval_context.scope,
                approval=approved,
            )
            if not approval_consumed:
                self._record_refusal(tool, operator, ("approval_consumed_or_unavailable",), agent, department)
                raise ToolDenied(
                    ("approval_consumed_or_unavailable",),
                    f"{tool}: approval could not be atomically consumed",
                )

        # The authenticated operator, for handlers that asked for it. Appended
        # after `context` so a caller cannot displace it — and it could not
        # anyway, since `operator` binds to this method's own parameter.
        # A paper/live/irreversible tool is consequential even when the
        # handler itself is a local adapter. Acknowledgement must precede the
        # handler so a sink outage cannot become an unaudited action.
        success_reasons = ("permission_granted", "approval_consumed") if approval_consumed else ("permission_granted",)
        self._record(tool, operator, True, success_reasons)
        # Audit/permission work can outlive the turn. Recheck at dispatch,
        # without debiting the tool allowance a second time.
        try:
            enforce_tool_scope(tool, operator, charge=False)
        except (PermissionError, TimeoutError) as exc:
            self._record_refusal(tool, operator, ("chat_scope_refused",), agent, department)
            raise ToolDenied(("chat_scope_refused",), str(exc)) from exc
        if registered.wants_operator:
            value = registered.handler(**context, operator=operator)
        else:
            value = registered.handler(**context)
        return ToolResult(tool=tool, allowed=True, value=value, reason_codes=("permission_granted",))

    def _record(
        self,
        tool: str,
        operator: str,
        allowed: bool,
        reason_codes: tuple[str, ...],
        agent: str | None = None,
        department: str | None = None,
    ) -> None:
        """Every invocation is recorded, refusals included.

        A refusal that leaves no trace cannot be told apart from an attempt that
        never happened, which is the repudiation gap the plan's STRIDE notes
        call out.

        `agent` is recorded when the caller named one. With several agents on one
        operator's behalf, "the operator was refused" is not a sufficient record —
        the useful question afterwards is *which* agent was refused, and it cannot
        be answered from an entry that never held the name.
        """
        entry = {
            "at": datetime.now(UTC).isoformat(),
            "tool": tool,
            "operator": operator,
            "allowed": allowed,
            "reason_codes": list(reason_codes),
            "permission_version": self._registry.version,
        }
        if agent is not None:
            entry["agent"] = str(agent)
        if department is not None:
            entry["department"] = str(department)
        if not allowed:
            logger.warning("ai.tools: refused %s for %s (%s)", tool, operator, ", ".join(reason_codes))
        # The classification is the registry's, never the caller's, and it is
        # expressed by *which entry point* is used: `record_high_impact_call`
        # requires an acknowledged durable sink and `record_low_impact_call` is
        # explicitly best-effort. Passing `require_durable=` here would make the
        # classification a parameter of the call site, which is the shape this
        # repository keeps finding broken — see tests/unit/test_audit_caller_inventory.py.
        high_impact = self._is_high_impact(tool)
        record = audit.record_high_impact_call if high_impact else audit.record_low_impact_call
        refused_for_durability = None
        try:
            record(
                operator=operator,
                role="tool",
                prompt=f"tool:{tool}",
                attempts=[{"provider": "tool_bus", "reason": ",".join(reason_codes)}],
                served_by="tool_bus" if allowed else None,
                model=None,
                latency_ms=0.0,
                cost_usd=0.0,
                tokens_in=0,
                tokens_out=0,
            )
        except audit.AuditPersistenceUnavailable:
            logger.error(
                "ai.tools: durable audit unavailable for %s; consequential dispatch refused",
                tool,
            )
            # The attempt is recorded either way, because a permitted call that
            # did not run for want of a durable write is exactly the event an
            # operator needs to see, and an empty ring would hide it. What differs
            # is what happens next: a refusal executed nothing, so an unavailable
            # sink cannot turn it into an unaudited action, while a permitted
            # consequential dispatch must not proceed.
            refused_for_durability = "durable_audit_unavailable"

        with self._audit_lock:
            if refused_for_durability is not None:
                entry["dispatch"] = refused_for_durability
            self._audit.append(entry)
            del self._audit[:-_AUDIT_LIMIT]

        if refused_for_durability is not None and allowed:
            raise audit.AuditPersistenceUnavailable(
                f"tool {tool!r} was permitted but not dispatched: durable audit unavailable"
            )

    def _record_refusal(
        self,
        tool: str,
        operator: str,
        reason_codes: tuple[str, ...],
        agent: str | None = None,
        department: str | None = None,
    ) -> None:
        """Keep the permission refusal visible even if its audit sink is down."""
        try:
            self._record(tool, operator, False, reason_codes, agent, department)
        except audit.AuditPersistenceUnavailable:
            logger.error("ai.tools: refusal audit was not durably acknowledged for %s", tool)

    def _is_high_impact(self, tool: str) -> bool:
        """Read the registry's authoritative risk classification.

        The permission registry intentionally owns the permission table. The
        bus only needs the risk value to choose its audit contract; it never
        accepts impact as caller-supplied context.
        """
        permissions = getattr(self._registry, "_permissions", {})
        permission = permissions.get(tool)
        risk = getattr(getattr(permission, "risk", None), "value", getattr(permission, "risk", None))
        return risk in {"paper_trading", "live_trading", "irreversible"}


__all__ = ["ToolBus", "ToolDenied", "ToolResult"]

