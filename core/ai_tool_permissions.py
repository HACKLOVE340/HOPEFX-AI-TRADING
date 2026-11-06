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
from typing import Any, Callable, Iterable, Protocol


class ApprovalStorageError(RuntimeError):
    """Any failure of the durable approval store.

    Defined here, in the layer that consumes it, so `core` does not depend on the
    `persistence` adapter. The adapter's errors subclass this one.
    """


class ApprovalStore(Protocol):
    """The durable approval contract the registry needs. `persistence` implements it.

    Core declares the shape and never constructs a store. The composition root
    passes one in. Without one, every approval operation fails closed.
    """

    def issue(
        self,
        *,
        ref: str,
        action: str,
        parameters_hash: str,
        requester: str,
        scope: str,
        binding_hash: str,
        expires_at: float,
    ) -> None: ...

    def is_active(
        self,
        *,
        ref: str,
        action: str,
        parameters_hash: str,
        requester: str,
        scope: str,
        binding_hash: str,
        expires_at: float | None = None,
        now: float | None = None,
    ) -> bool: ...

    def consume(
        self,
        *,
        ref: str,
        action: str,
        parameters_hash: str,
        requester: str,
        scope: str,
        binding_hash: str,
        expires_at: float | None = None,
        now: float | None = None,
    ) -> bool: ...

    def revoke(self, ref: str, *, revoked_by: str, now: float | None = None) -> bool: ...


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
        approval_store: ApprovalStore | None = None,
        approval_ttl_seconds: float = 300.0,
        clock: Callable[[], float] = time.time,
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
        # No default store. A registry with no durable store refuses every approval,
        # because the approval must survive a restart and be shared by every worker.
        self._approval_store: ApprovalStore | None = approval_store

    def _store(self) -> ApprovalStore:
        if self._approval_store is None:
            raise ApprovalStorageError("no durable approval store is configured; approvals fail closed")
        return self._approval_store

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
        self._store().issue(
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
            return self._store().revoke(approval_ref, revoked_by=revoked_by)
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
            stored_binding_matches = self._store().is_active(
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
            return self._store().consume(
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

    def tool_names(self) -> tuple[str, ...]:
        """Every registered tool name, sorted.

        Public because a review surface that reached into `_permissions` was
        one refactor away from silently listing nothing.
        """
        return tuple(sorted(self._permissions))

    def permission(self, tool_name: str) -> ToolPermission | None:
        """The registered permission for `tool_name`, or None. Read-only."""
        return self._permissions.get(tool_name)

    def approval_required(self, tool_name: str) -> bool:
        """Whether this registered tool needs a durable human approval."""
        permission = self._permissions.get(tool_name)
        return permission is not None and self._requires_approval(permission)

    @staticmethod
    def _requires_approval(permission: ToolPermission) -> bool:
        """A tool at any tier above read needs a durable human approval.

        Owner decision, 2026-11-04 (BOPS row 14): reads run free; every write,
        send or payment asks. Before this, only a tool registered with
        `approval=True` — or one at `live_trading` / `irreversible` risk — needed
        an approval, so a `paper_trading` tool that moved paper state, or a
        `propose_fix` that writes a change record, could dispatch through the bus
        with no approval at all. The tier is what the registry already classifies
        by, so the rule is the tier: a registration cannot forget to opt in.

        `READ_ONLY` is exactly "reading runs at once". Everything else is a write
        in the sense the decision means — including a paper order, because paper
        money is still state a person did not ask to move.
        """
        return permission.requires_approval or permission.risk is not ToolRisk.READ_ONLY

    def review(
        self,
        tool_name: str,
        *,
        approved: bool | ApprovalRef = False,
        live_mode: bool = False,
        parameters: Mapping[str, Any] | None = None,
        requester: str | None = None,
        scope: str | None = None,
    ) -> ToolReview:
        permission = self._permissions.get(tool_name)
        if permission is None:
            return ToolReview(False, ("tool_not_registered",), self._version)
        if not permission.enabled:
            return ToolReview(False, ("tool_disabled",), self._version)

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
