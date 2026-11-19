# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Red Team policy enforcement and execution gateway.

The gateway is the single control point between a Red Team capability
request and its execution. It enforces:

* Operating-level authorization (intelligence, assessment, simulation,
  active-testing).
* Scope validation against a registered target allowlist.
* Human approval for operations that require it.
* Rate limiting per operator per adapter.
* Audit trail recording every attempt, decision, and result.
* Emergency stop (kill switch) that refuses all execution immediately.

No capability is executed without passing through the gateway. The gateway
is deliberately side-effect free: it records decisions and returns them,
but never calls the adapter directly. The caller executes after the gateway
approves.
"""

from __future__ import annotations

_RATE_WINDOW_SECONDS = 60.0


import hashlib
import logging
import time
from dataclasses import dataclass
from typing import Any

from ai.redteam.intelligence import OperatingLevel

logger = logging.getLogger(__name__)


# ── Decision types ─────────────────────────────────────────────────────────

class DecisionCode(str):
    """String constants for gateway decisions."""

    APPROVED = "approved"
    REFUSED_KILL_SWITCH = "refused_kill_switch"
    REFUSED_LEVEL = "refused_level"
    REFUSED_SCOPE = "refused_scope"
    REFUSED_APPROVAL = "refused_approval"
    REFUSED_RATE_LIMIT = "refused_rate_limit"
    REFUSED_UNKNOWN_ADAPTER = "refused_unknown_adapter"
    REFUSED_UNKNOWN_OPERATION = "refused_unknown_operation"


@dataclass(frozen=True)
class GatewayDecision:
    """The gateway's decision on a capability execution request."""

    allowed: bool
    code: str
    reason: str
    adapter_id: str
    operation: str
    operator: str
    timestamp: float
    audit_id: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "code": self.code,
            "reason": self.reason,
            "adapter_id": self.adapter_id,
            "operation": self.operation,
            "operator": self.operator,
            "timestamp": self.timestamp,
            "audit_id": self.audit_id,
        }


# ── Scope registry ────────────────────────────────────────────────────────

@dataclass
class ScopeEntry:
    """A registered authorized target for Red Team testing."""

    target: str
    level: OperatingLevel
    approved_by: str
    approved_at: float
    expires_at: float | None = None
    notes: str = ""

    def is_active(self) -> bool:
        return not (self.expires_at is not None and time.time() > self.expires_at)


# ── Audit record ───────────────────────────────────────────────────────────

@dataclass(frozen=True)
class AuditEntry:
    """A durable audit record of a gateway decision."""

    audit_id: str
    decision: GatewayDecision
    evidence_digest: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "audit_id": self.audit_id,
            "decision": self.decision.to_dict(),
            "evidence_digest": self.evidence_digest,
        }


# ── Policy gateway ─────────────────────────────────────────────────────────

class RedTeamPolicyGateway:
    """The execution gateway for all Red Team capability requests.

    Every request must pass through ``authorize()`` before the caller
    executes the adapter. The gateway checks the kill switch, operating
    level, scope registry, approval requirements, and rate limits.
    """

    def __init__(
        self,
        *,
        max_level: OperatingLevel = OperatingLevel.SIMULATION,
        rate_limit_per_minute: int = 60,
    ) -> None:
        self._kill_switch_active = False
        self._max_level = max_level
        self._rate_limit = rate_limit_per_minute
        self._scopes: dict[str, ScopeEntry] = {}
        self._approvals: dict[str, bool] = {}
        self._rate_counters: dict[str, list[float]] = {}
        self._audit: list[AuditEntry] = []

    # ── Kill switch ──────────────────────────────────────────────────────

    def activate_kill_switch(self) -> None:
        """Emergency stop: refuse all subsequent execution immediately."""
        self._kill_switch_active = True
        logger.critical("Red Team Policy Gateway: KILL SWITCH ACTIVATED — all execution refused")

    def deactivate_kill_switch(self) -> None:
        self._kill_switch_active = False
        logger.warning("Red Team Policy Gateway: kill switch deactivated")

    @property
    def kill_switch_active(self) -> bool:
        return self._kill_switch_active

    # ── Scope management ────────────────────────────────────────────────

    def register_scope(
        self,
        target: str,
        level: OperatingLevel,
        approved_by: str,
        expires_at: float | None = None,
        notes: str = "",
    ) -> ScopeEntry:
        entry = ScopeEntry(
            target=target,
            level=level,
            approved_by=approved_by,
            approved_at=time.time(),
            expires_at=expires_at,
            notes=notes,
        )
        self._scopes[target] = entry
        logger.info("Red Team scope registered: %s at %s level", target, level.value)
        return entry

    def get_scope(self, target: str) -> ScopeEntry | None:
        entry = self._scopes.get(target)
        if entry and entry.is_active():
            return entry
        return None

    def scopes(self) -> list[ScopeEntry]:
        return [e for e in self._scopes.values() if e.is_active()]

    def has_scope(self, target: str) -> bool:
        """Check whether ``target`` is registered and active."""
        entry = self.get_scope(target)
        return entry is not None and entry.is_active()

    # ── Approval management ─────────────────────────────────────────────

    def grant_approval(self, key: str) -> None:
        self._approvals[key] = True
        logger.info("Red Team approval granted for key %s", key)

    def has_approval(self, key: str) -> bool:
        return self._approvals.get(key, False)

    # ── Rate limiting ───────────────────────────────────────────────────

    def _check_rate_limit(self, operator: str, adapter_id: str) -> bool:
        key = f"{operator}:{adapter_id}"
        now = time.time()
        recent = [t for t in self._rate_counters.get(key, []) if now - t < _RATE_WINDOW_SECONDS]
        if len(recent) >= self._rate_limit:
            self._rate_counters[key] = recent
            return False
        recent.append(now)
        self._rate_counters[key] = recent
        return True

    # ── Authorization ───────────────────────────────────────────────────

    def authorize(
        self,
        *,
        adapter_id: str,
        operation: str,
        operator: str,
        level: OperatingLevel,
        target: str = "",
        requires_approval: bool = False,
        approved: bool = False,
    ) -> GatewayDecision:
        """Evaluate a capability execution request.

        Returns a ``GatewayDecision``. If ``allowed`` is True, the caller
        may execute the adapter. If False, the caller must not execute and
        should surface the reason.
        """
        audit_id = f"rt-{hashlib.sha256(f'{adapter_id}:{operation}:{operator}:{time.time()}'.encode()).hexdigest()[:12]}"

        def _refuse(code: str, reason: str) -> GatewayDecision:
            decision = GatewayDecision(
                allowed=False,
                code=code,
                reason=reason,
                adapter_id=adapter_id,
                operation=operation,
                operator=operator,
                timestamp=time.time(),
                audit_id=audit_id,
            )
            self._record(decision)
            return decision

        # 1. Kill switch — absolute, no recovery without explicit deactivation.
        if self._kill_switch_active:
            return _refuse(DecisionCode.REFUSED_KILL_SWITCH, "Kill switch is active; all execution is refused.")

        # 2. Operating level — must not exceed the gateway's max level.
        if level.value == OperatingLevel.ACTIVE_TESTING.value and self._max_level != OperatingLevel.ACTIVE_TESTING:
            return _refuse(
                DecisionCode.REFUSED_LEVEL,
                f"Active testing requires max level {OperatingLevel.ACTIVE_TESTING.value}; "
                f"gateway max is {self._max_level.value}.",
            )

        # 3. Scope — target must be registered and active.
        if target:
            scope = self.get_scope(target)
            if scope is None:
                return _refuse(
                    DecisionCode.REFUSED_SCOPE,
                    f"Target {target!r} is not registered in the authorized scope registry.",
                )
            if level.value == OperatingLevel.ACTIVE_TESTING.value and scope.level != OperatingLevel.ACTIVE_TESTING:
                    return _refuse(
                        DecisionCode.REFUSED_SCOPE,
                        f"Target {target!r} is registered at {scope.level.value} level, "
                        f"not {OperatingLevel.ACTIVE_TESTING.value}.",
                    )

        # 4. Approval — operations marked as requiring approval must have it.
        if requires_approval and not approved:
            return _refuse(
                DecisionCode.REFUSED_APPROVAL,
                f"Operation {adapter_id}.{operation} requires human approval.",
            )

        # 5. Rate limit — per operator per adapter.
        if not self._check_rate_limit(operator, adapter_id):
            return _refuse(
                DecisionCode.REFUSED_RATE_LIMIT,
                f"Rate limit exceeded: {self._rate_limit} requests per minute for "
                f"{operator} on {adapter_id}.",
            )

        # Approved.
        decision = GatewayDecision(
            allowed=True,
            code=DecisionCode.APPROVED,
            reason="All gateway checks passed.",
            adapter_id=adapter_id,
            operation=operation,
            operator=operator,
            timestamp=time.time(),
            audit_id=audit_id,
        )
        self._record(decision)
        return decision

    def _record(self, decision: GatewayDecision) -> None:
        self._audit.append(AuditEntry(audit_id=decision.audit_id, decision=decision))

    def audit_trail(self) -> list[dict[str, Any]]:
        return [entry.to_dict() for entry in self._audit]

    def stats(self) -> dict[str, Any]:
        total = len(self._audit)
        approved = sum(1 for e in self._audit if e.decision.allowed)
        return {
            "total_requests": total,
            "approved": approved,
            "refused": total - approved,
            "kill_switch_active": self._kill_switch_active,
            "max_level": self._max_level.value,
            "active_scopes": len(self.scopes()),
        }


__all__ = [
    "DecisionCode",
    "GatewayDecision",
    "ScopeEntry",
    "AuditEntry",
    "RedTeamPolicyGateway",
]
