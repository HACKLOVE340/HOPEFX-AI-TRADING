from __future__ import annotations

"""Versioned, fail-closed permissions for AI skills and tools.

Approval is an authority decision, not a boolean supplied beside a tool call.
For approval-gated actions the registry issues an opaque, durable approval
reference and verifies that its binding still matches the exact action,
JSON-safe parameters, requester, and scope, while enforcing expiry and
revocation. A bare ``approved=True`` is never accepted for an approval-gated
permission. Storage failures deny the action.
"""

import hashlib
import hmac
import json
import math
import secrets
import time
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Callable, Iterable

from persistence.approval_store import ApprovalStorageError, DurableApprovalStore


class ToolRisk(StrEnum):
    READ_ONLY = "read_only"
    PAPER_TRADING = "paper_trading"
    LIVE_TRADING = "live_trading"
    IRREVERSIBLE = "irreversible"


@dataclass(frozen=True)
class ApprovalRef:
    """Opaque server-issued approval bound to one exact invocation.

    ``binding_hash`` is a digest of the action, canonical parameter digest,
    requester, and scope. The random ``ref`` is also tracked by durable storage,
    so an attacker cannot forge a valid approval by calculating the public digest
    alone. ``expires_at`` is a mandatory absolute Unix timestamp.
    """

    ref: str
    action: str
    parameters_hash: str
    requester: str
    scope: str
    binding_hash: str
    # The registry always supplies a positive expiry. A default keeps legacy
    # callers that construct an untrusted forged shape from crashing before the
    # durable store can reject it; the database remains authoritative.
    expires_at: float = 0.0

    def __post_init__(self) -> None:
        if not isinstance(self.ref, str) or not self.ref or len(self.ref) > 128:
            raise ValueError("approval ref must be a bounded opaque value")
        if not isinstance(self.action, str) or not self.action.strip():
            raise ValueError("approval action is required")
        if not isinstance(self.parameters_hash, str) or len(self.parameters_hash) != 64:
            raise ValueError("approval parameter hash is invalid")
        if not isinstance(self.binding_hash, str) or len(self.binding_hash) != 64:
            raise ValueError("approval binding hash is invalid")
        if (
            isinstance(self.expires_at, bool)
            or not isinstance(self.expires_at, (int, float))
            or not math.isfinite(self.expires_at)
        ):
            raise ValueError("approval expiry is invalid")
        if any(c not in "0123456789abcdef" for c in self.parameters_hash + self.binding_hash):
            raise ValueError("approval hashes must be lowercase hexadecimal")
        for value, label in ((self.requester, "requester"), (self.scope, "scope")):
            if not isinstance(value, str) or len(value) > 128:
                raise ValueError(f"approval {label} is invalid")
        if not self.requester.strip():
            raise ValueError("approval requester is required")
        if not self.scope.strip():
            raise ValueError("approval scope is required")


# A descriptive alias for callers that use the domain term rather than the
# transport term. Both names refer to the same immutable, validated object.
ApprovalBinding = ApprovalRef


@dataclass(frozen=True)
class ApprovalInvocationContext:
    """Server-created binding context for one ToolBus invocation.

    Callers must build this only after authenticating the requester and resolving
    the account/tenant scope. The bus independently compares the stored canonical
    parameter digest with the actual handler arguments before it reviews or
    consumes an approval.
    """

    requester: str
    scope: str
    parameters_hash: str

    def __post_init__(self) -> None:
        if not isinstance(self.requester, str) or not self.requester.strip() or len(self.requester) > 128:
            raise ValueError("approval invocation requester is invalid")
        if not isinstance(self.scope, str) or not self.scope.strip() or len(self.scope) > 128:
            raise ValueError("approval invocation scope is invalid")
        if (
            not isinstance(self.parameters_hash, str)
            or len(self.parameters_hash) != 64
            or any(character not in "0123456789abcdef" for character in self.parameters_hash)
        ):
            raise ValueError("approval invocation parameter hash is invalid")

    @classmethod
    def from_parameters(
        cls,
        *,
        requester: str,
        scope: str,
        parameters: Mapping[str, Any],
    ) -> ApprovalInvocationContext:
        """Build the binding from authenticated identity and canonical arguments."""
        return cls(requester=requester, scope=scope, parameters_hash=parameters_hash(parameters))


def _canonical_json(value: object) -> str:
    """Return deterministic JSON or refuse data that cannot be safely hashed."""

    def validate(item: object, path: str = "parameters") -> None:
        if item is None or isinstance(item, (str, bool, int)):
            return
        if isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError(f"{path} contains a non-finite number")
            return
        if isinstance(item, Mapping):
            for key, child in item.items():
                if not isinstance(key, str):
                    raise TypeError(f"{path} contains a non-string key")
                validate(child, f"{path}.{key}")
            return
        if isinstance(item, (list, tuple)):
            for index, child in enumerate(item):
                validate(child, f"{path}[{index}]")
            return
        raise TypeError(f"{path} contains unsupported {type(item).__name__}")

    def plain(item: object) -> object:
        if isinstance(item, Mapping):
            return {key: plain(child) for key, child in item.items()}
        if isinstance(item, (list, tuple)):
            return [plain(child) for child in item]
        return item

    validate(value)
    return json.dumps(plain(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def parameters_hash(parameters: Mapping[str, Any]) -> str:
    """Hash only canonical, JSON-safe parameters; never hash repr()."""
    if not isinstance(parameters, Mapping):
        raise TypeError("parameters must be a mapping")
    return hashlib.sha256(_canonical_json(parameters).encode("utf-8")).hexdigest()


def authorization_binding_hash(
    action: str,
    parameters: Mapping[str, Any],
    requester: str,
    scope: str,
) -> str:
    """Digest the complete authority tuple with domain-separated fields."""
    if not isinstance(action, str) or not action.strip():
        raise ValueError("action is required")
    if not isinstance(requester, str) or not requester.strip():
        raise ValueError("requester is required")
    if not isinstance(scope, str):
        raise TypeError("scope must be text")
    if not scope.strip():
        raise ValueError("scope is required")
    payload = {
        "action": action,
        "parameters_hash": parameters_hash(parameters),
        "requester": requester,
        "scope": scope,
    }
    return hashlib.sha256(("hopefx-approval-v1:" + _canonical_json(payload)).encode("utf-8")).hexdigest()


NO_ACTIVE_SCOPE = "<none>"
"""Marker for "this invocation had no active scope", in the binding digest.

A real active scope is validated against ``[A-Za-z][A-Za-z0-9_.:-]{0,127}``
(``ai.capabilities.broker.BrokerContext.__post_init__``), so no scope a caller can
carry ever begins with ``<``. The marker therefore cannot collide with one, which
is what keeps "no scope" and "scope named X" in different domains.
"""


def audit_binding_hash(
    action: str,
    parameters: Mapping[str, Any],
    requester: str,
    scope: str | None,
) -> str:
    """The binding digest for an accountability record.

    Different question, same digest. :func:`authorization_binding_hash` refuses an
    empty scope **on purpose**: an approval is only meaningful bound to the
    authority it was granted under, and the issuance path says so in its own words
    ("approval scope is required"). An *audit* record has no such requirement —
    a scope-less invocation is legitimate (``BrokerContext`` allows it, and the
    capability gate refuses it only when the adapter's metadata demands a scope),
    so the record's binding must exist rather than raise.

    Measured 2026-10-13: without this, every scope-less invocation through
    ``invoke_audited_enveloped`` died with ``ValueError: scope is required`` from
    inside the accountability path — before any *started* record was written, so
    the attempt left no trace and the caller saw an unhandled exception rather
    than a refusal. 10 tests in ``tests/unit/test_capability_broker_audit.py``
    failed on it, and the whole agent→broker audit route was unusable for any
    context without an active scope.

    Type strictness is kept: anything that is neither ``None`` nor text still
    reaches :func:`authorization_binding_hash` and still raises ``TypeError``.
    """
    if scope is None or (isinstance(scope, str) and not scope.strip()):
        marker: Any = NO_ACTIVE_SCOPE
    else:
        marker = scope
    return authorization_binding_hash(action, parameters, requester, marker)


@dataclass(frozen=True)
class ToolPermission:
    tool_name: str
    version: str
    risk: ToolRisk
    enabled: bool = True
    requires_approval: bool = False


@dataclass(frozen=True)
class ToolReview:
    allowed: bool
    reason_codes: tuple[str, ...]
    permission_version: str


class ToolPermissionRegistry:
    def __init__(
        self,
        permissions: Iterable[ToolPermission],
        version: str,
        *,
        approval_store: DurableApprovalStore | None = None,
        approval_ttl_seconds: float = 300.0,
        clock: Callable[[], float] = time.time,
        agent_grants: Mapping[str, Iterable[str]] | None = None,
        department_grants: Mapping[str, Iterable[str]] | None = None,
    ) -> None:
        if not version.strip():
            raise ValueError("permission registry version is required")
        if not math.isfinite(approval_ttl_seconds) or approval_ttl_seconds <= 0:
            raise ValueError("approval TTL must be a positive finite number")
        self._version = version
        self._permissions: dict[str, ToolPermission] = {}
        for permission in permissions:
            if permission.tool_name in self._permissions:
                raise ValueError(f"duplicate tool permission: {permission.tool_name}")
            self._permissions[permission.tool_name] = permission
        self._clock = clock
        self._approval_ttl_seconds = approval_ttl_seconds
        self._approval_store = approval_store or DurableApprovalStore.from_env(clock=clock)

        # ── the agent axis ────────────────────────────────────────────────────
        # Which agents may reach which tools. This is a SECOND AXIS on the one
        # decision this registry already makes, deliberately not a second
        # registry: two authorities deciding the same invocation is how a
        # deployment ends up with a rule that is enforced in one path and
        # forgotten in the other.
        #
        # `tool_not_registered` already refuses an unknown tool, and that check
        # runs before this one, so a grant naming a tool that does not exist is a
        # configuration error and is rejected here rather than sitting inert.
        self._agent_grants: dict[str, frozenset[str]] = {}
        for agent, tools in (agent_grants or {}).items():
            name = str(agent).strip()
            if not name:
                raise ValueError("an agent grant must name the agent")
            granted = frozenset(str(tool) for tool in tools)
            unknown = sorted(granted - set(self._permissions))
            if unknown:
                raise ValueError(f"agent {name!r} is granted tools that are not registered: {unknown}")
            self._agent_grants[name] = granted

        # The team axis. A department is the coarser identity: the agent runtime
        # models work as `Assignment(department=…)`, so the honest attribution for
        # a path that knows only the department is the department's own scope
        # rather than one arbitrarily-chosen member. It is deliberately a map and
        # not a second gate — `review()` makes one decision from whichever
        # identity it was given, and the department scope is required to be the
        # union of its members' grants (see `ai.departments.department_capabilities`),
        # so the coarse and fine answers cannot drift apart.
        self._department_grants: dict[str, frozenset[str]] = {}
        for department, tools in (department_grants or {}).items():
            key = str(department).strip()
            if not key:
                raise ValueError("a department grant must name the department")
            granted = frozenset(str(tool) for tool in tools)
            unknown = sorted(granted - set(self._permissions))
            if unknown:
                raise ValueError(f"department {key!r} is granted tools that are not registered: {unknown}")
            self._department_grants[key] = granted

    @property
    def version(self) -> str:
        return self._version

    def issue_approval(
        self,
        tool_name: str,
        *,
        parameters: Mapping[str, Any],
        requester: str,
        scope: str,
        ttl_seconds: float | None = None,
    ) -> ApprovalRef:
        """Issue a durable approval for one exact invocation."""
        permission = self._permissions.get(tool_name)
        if permission is None:
            raise ValueError("cannot approve an unregistered tool")
        if not permission.enabled:
            raise ValueError("cannot approve a disabled tool")
        if not self._requires_approval(permission):
            raise ValueError("tool does not require approval")
        if not isinstance(scope, str) or not scope.strip():
            raise ValueError("approval scope is required")
        ttl = self._approval_ttl_seconds if ttl_seconds is None else ttl_seconds
        if not math.isfinite(ttl) or ttl <= 0:
            raise ValueError("approval TTL must be a positive finite number")
        expires_at = float(self._clock()) + ttl
        ref = ApprovalRef(
            ref=secrets.token_urlsafe(32),
            action=tool_name,
            parameters_hash=parameters_hash(parameters),
            requester=requester,
            scope=scope,
            binding_hash=authorization_binding_hash(tool_name, parameters, requester, scope),
            expires_at=expires_at,
        )
        self._approval_store.issue(
            ref=ref.ref,
            action=ref.action,
            parameters_hash=ref.parameters_hash,
            requester=ref.requester,
            scope=ref.scope,
            binding_hash=ref.binding_hash,
            expires_at=ref.expires_at,
        )
        return ref

    def revoke_approval(self, approval_ref: str, *, revoked_by: str) -> bool:
        """Durably revoke an approval; subsequent reviews fail closed."""
        try:
            return self._approval_store.revoke(approval_ref, revoked_by=revoked_by)
        except ApprovalStorageError:
            return False

    def verify_approval(
        self,
        tool_name: str,
        *,
        parameters: Mapping[str, Any],
        requester: str,
        scope: str,
        approval: ApprovalRef | None,
    ) -> bool:
        """Verify durable ownership and exact equality of every binding field."""
        if type(approval) is not ApprovalRef:
            return False
        try:
            expected_params = parameters_hash(parameters)
            expected_binding = authorization_binding_hash(tool_name, parameters, requester, scope)
        except (TypeError, ValueError):
            return False
        if (
            approval.action != tool_name
            or approval.parameters_hash != expected_params
            or approval.requester != requester
            or approval.scope != scope
            or not hmac.compare_digest(approval.binding_hash, expected_binding)
        ):
            return False
        try:
            stored_binding_matches = self._approval_store.is_active(
                ref=approval.ref,
                action=tool_name,
                parameters_hash=expected_params,
                requester=requester,
                scope=scope,
                binding_hash=expected_binding,
                expires_at=approval.expires_at,
                now=self._clock(),
            )
        except (ApprovalStorageError, TypeError, ValueError):
            return False
        return stored_binding_matches

    def consume_approval(
        self,
        tool_name: str,
        *,
        parameters: Mapping[str, Any],
        requester: str,
        scope: str,
        approval: ApprovalRef | None,
    ) -> bool:
        """Atomically spend a verified approval immediately before dispatch."""
        if type(approval) is not ApprovalRef:
            return False
        try:
            expected_params = parameters_hash(parameters)
            expected_binding = authorization_binding_hash(tool_name, parameters, requester, scope)
        except (TypeError, ValueError):
            return False
        if (
            approval.action != tool_name
            or approval.parameters_hash != expected_params
            or approval.requester != requester
            or approval.scope != scope
            or not hmac.compare_digest(approval.binding_hash, expected_binding)
        ):
            return False
        try:
            return self._approval_store.consume(
                ref=approval.ref,
                action=tool_name,
                parameters_hash=expected_params,
                requester=requester,
                scope=scope,
                binding_hash=expected_binding,
                expires_at=approval.expires_at,
                now=self._clock(),
            )
        except (ApprovalStorageError, TypeError, ValueError):
            return False

    @property
    def agent_names(self) -> tuple[str, ...]:
        """Every provisioned agent, sorted. Empty means none were configured."""
        return tuple(sorted(self._agent_grants))

    def granted_tools(self, agent: str) -> tuple[str, ...]:
        """What `agent` may reach — empty for an unknown agent, never everything.

        Returning an empty tuple rather than raising is deliberate: the caller
        here is usually building a catalogue to show the agent what it can do, and
        an unprovisioned agent should be told "nothing" as a fact rather than
        crashing the surface that would have told it.
        """
        return tuple(sorted(self._agent_grants.get(str(agent).strip(), frozenset())))

    @property
    def department_names(self) -> tuple[str, ...]:
        """Every provisioned department, sorted. Mirrors :attr:`agent_names`."""
        return tuple(sorted(self._department_grants))

    def granted_tools_for_department(self, department: str) -> tuple[str, ...]:
        """What `department` may reach — empty for an unknown department.

        The same fail-closed reading as :meth:`granted_tools`: a department this
        registry has never heard of gets nothing, not everything.
        """
        return tuple(sorted(self._department_grants.get(str(department).strip(), frozenset())))

    def tools_for_agent(self, agent: str) -> list[dict[str, Any]]:
        """The discoverable capability catalogue for one agent.

        This is what makes the policy arrive at the agent instead of living in a
        document: each entry carries the risk tier, whether approval is required,
        and whether anything implements it — so an agent reading its own catalogue
        can tell a capability it may call from one that would be refused, and an
        operator reading it can see the same thing.
        """
        catalogue: list[dict[str, Any]] = []
        for tool_name in self.granted_tools(agent):
            permission = self._permissions.get(tool_name)
            if permission is None:  # pragma: no cover - construction rejects these
                continue
            catalogue.append(
                {
                    "tool": tool_name,
                    "risk": str(permission.risk),
                    "requires_approval": self._requires_approval(permission),
                    "enabled": permission.enabled,
                }
            )
        return catalogue

    def approval_required(self, tool_name: str) -> bool:
        """Whether this registered tool needs a durable human approval."""
        permission = self._permissions.get(tool_name)
        return permission is not None and self._requires_approval(permission)

    @staticmethod
    def _requires_approval(permission: ToolPermission) -> bool:
        return permission.requires_approval or permission.risk in {ToolRisk.LIVE_TRADING, ToolRisk.IRREVERSIBLE}

    def review(
        self,
        tool_name: str,
        *,
        approved: bool | ApprovalRef = False,
        live_mode: bool = False,
        parameters: Mapping[str, Any] | None = None,
        requester: str | None = None,
        scope: str | None = None,
        agent: str | None = None,
        department: str | None = None,
    ) -> ToolReview:
        permission = self._permissions.get(tool_name)
        if permission is None:
            return ToolReview(False, ("tool_not_registered",), self._version)
        if not permission.enabled:
            return ToolReview(False, ("tool_disabled",), self._version)

        # The agent axis, and it fails closed twice over. An agent this registry
        # has never heard of gets NO tools rather than the tool it just asked for:
        # an unprovisioned role is exactly the state a newly created agent is in,
        # and the safe reading of "not yet decided" is "not yet allowed". An agent
        # that exists but was not granted THIS tool is refused with a different
        # reason, because "you are not a role this platform knows" and "that is
        # not your job" send an operator to two different places.
        #
        # `agent=None` means the invocation is not attributed to an agent — a human
        # or a server path calling a tool directly. That is a real path and is not
        # silently treated as an agent, so this gate never claims to have decided
        # something it was not asked.
        if agent is not None:
            name = str(agent).strip()
            if not name:
                return ToolReview(False, ("agent_not_named",), self._version)
            granted = self._agent_grants.get(name)
            if granted is None:
                return ToolReview(False, ("agent_not_provisioned",), self._version)
            if tool_name not in granted:
                return ToolReview(False, ("tool_not_granted_to_agent",), self._version)

        # The team axis, checked with the same fail-closed reading. When BOTH
        # identities are named the member's grant is not enough: a call that says
        # "agent X of department Y" while Y does not cover the tool is an
        # incoherent attribution, and the safe reading of an incoherent claim is
        # not to believe the half that permits it. In practice the department
        # scope is the union of its members' grants, so this cannot refuse a
        # correctly attributed call — which is the point of asserting it.
        if department is not None:
            key = str(department).strip()
            if not key:
                return ToolReview(False, ("department_not_named",), self._version)
            granted = self._department_grants.get(key)
            if granted is None:
                return ToolReview(False, ("department_not_provisioned",), self._version)
            if tool_name not in granted:
                return ToolReview(False, ("tool_not_granted_to_department",), self._version)

        requires_approval = self._requires_approval(permission)
        if requires_approval:
            # Compatibility callers may still pass approved=True, but that is
            # deliberately not authority. Only a registry-issued, bound ref is.
            if type(approved) is not ApprovalRef:
                return ToolReview(False, ("human_approval_required",), self._version)
            if parameters is None or requester is None or scope is None:
                return ToolReview(False, ("approval_binding_required",), self._version)
            if not isinstance(scope, str) or not scope.strip():
                return ToolReview(False, ("approval_binding_required",), self._version)
            try:
                valid = self.verify_approval(
                    tool_name,
                    parameters=parameters,
                    requester=requester,
                    scope=scope,
                    approval=approved,
                )
            except (TypeError, ValueError):
                valid = False
            if not valid:
                return ToolReview(False, ("approval_binding_mismatch",), self._version)

        if permission.risk is ToolRisk.LIVE_TRADING and not live_mode:
            return ToolReview(False, ("live_tool_requires_live_mode",), self._version)
        return ToolReview(True, ("permission_granted",), self._version)


__all__ = [
    "ApprovalBinding",
    "ApprovalInvocationContext",
    "ApprovalRef",
    "NO_ACTIVE_SCOPE",
    "ToolPermission",
    "ToolPermissionRegistry",
    "audit_binding_hash",
    "ToolReview",
    "ToolRisk",
    "authorization_binding_hash",
    "parameters_hash",
]
