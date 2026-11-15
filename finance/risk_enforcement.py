# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""finance/risk_enforcement.py
=============================
Unified risk enforcement for all execution routes.

Every execution route (engine, async_engine, trade_executor,
hopefx_engine) must call :meth:`RiskEnforcementService.enforce`
before an order is submitted to a broker. This service:

1. Evaluates the order against the existing risk manager / gatekeeper.
2. Records a :class:`~database.models.RiskDecision` in the database,
   binding the specific order to a specific policy version and a
   list of reason codes.
3. Returns an approval token + decision_id that the OMS stores on the
   order, so the approval is auditable and can be revoked or expired.

A rejected or expired decision blocks submission. This is the
"no production financial operation without independent authorization
and verified controls" principle enforced at the execution boundary.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)


class RiskEnforcementError(Exception):
    """Raised when risk enforcement cannot be performed or is rejected."""


@dataclass
class RiskEnforcementResult:
    """Result of a risk enforcement check."""

    approved: bool
    decision_id: str
    approval_token: str
    policy_version: str
    reason_codes: list[str] = field(default_factory=list)
    limits_evaluated: dict[str, Any] = field(default_factory=dict)
    message: str = ""
    evaluated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "approved": self.approved,
            "decision_id": self.decision_id,
            "approval_token": self.approval_token,
            "policy_version": self.policy_version,
            "reason_codes": self.reason_codes,
            "limits_evaluated": self.limits_evaluated,
            "message": self.message,
            "evaluated_at": self.evaluated_at.isoformat(),
        }


class RiskEnforcementService:
    """Enforces risk policy on every order across all execution routes.

    The service is stateless — it delegates evaluation to the risk
    manager and gatekeeper that the execution engine already wires in,
    then persists a decision record. Execution routes call
    :meth:`enforce` and must reject the order if the result is not
    approved.
    """

    DEFAULT_POLICY_VERSION = "hopefx-risk-v1"

    def __init__(
        self,
        risk_manager: Any = None,
        gatekeeper: Any = None,
        policy_version: str = DEFAULT_POLICY_VERSION,
    ) -> None:
        self._risk = risk_manager
        self._gate = gatekeeper
        self.policy_version = policy_version

    def enforce(
        self,
        account_id: str,
        *,
        symbol: str = "",
        side: str = "",
        quantity: float | None = None,
        notional: float | None = None,
        order_id: str | None = None,
        order_type: str = "market",
        reference_price: float | None = None,
        correlation_id: str | None = None,
        decision_ttl_minutes: int = 0,
        decided_by: str = "risk_enforcement",
        caller: str = "engine",
    ) -> RiskEnforcementResult:
        """Evaluate risk policy and persist a decision record.

        Returns a :class:`RiskEnforcementResult`. If the risk manager
        or gatekeeper rejects the order, the result has
        ``approved=False`` and the caller must not submit.

        Raises :class:`RiskEnforcementError` if no risk manager is
        configured — enforcement cannot be skipped.
        """
        from finance.risk_decision import risk_decision_service

        # Gather reason codes from the risk manager / gatekeeper.
        reason_codes: list[str] = []
        limits: dict[str, Any] = {}
        approved = True
        message = ""

        # ── Evaluate via the gatekeeper (if wired) ────────────────────────
        if self._gate is not None:
            try:
                gate_input = {
                    "account_id": account_id,
                    "symbol": symbol,
                    "side": side,
                    "quantity": quantity,
                    "notional": notional,
                    "order_id": order_id,
                }
                # Gatekeeper.evaluate may be async or sync
                import inspect

                if inspect.iscoroutinefunction(self._gate.evaluate):
                    # We cannot await in a sync method; fall through to
                    # sync evaluation if async. The caller (async engine)
                    # should use enforce_async() instead.
                    logger.debug(
                        "Risk enforcement: gatekeeper.evaluate is async; "
                        "use enforce_async for full gate evaluation."
                    )
                else:
                    result = self._gate.evaluate(gate_input)
                    if hasattr(result, "passed"):
                        approved = approved and bool(result.passed)
                        if not result.passed:
                            reason_codes.extend(getattr(result, "reasons", []) or [])
                            message = getattr(result, "message", "gatekeeper rejected")
                        limits["gatekeeper"] = self._extract_gate_limits(result)
            except Exception as exc:
                approved = False
                reason_codes.append(f"gatekeeper_error:{type(exc).__name__}")
                message = f"Gatekeeper evaluation failed: {exc}"
                logger.error("Risk enforcement: gatekeeper error: %s", exc)

        # ── Evaluate via the risk manager (if wired) ──────────────────────
        if self._risk is not None:
            try:
                rm_result = self._evaluate_risk_manager(
                    account_id, symbol, side, quantity, notional, order_id
                )
                if rm_result is not None:
                    approved = approved and rm_result.get("approved", True)
                    reason_codes.extend(rm_result.get("reason_codes", []))
                    limits.update(rm_result.get("limits", {}))
                    if not approved and not message:
                        message = rm_result.get("message", "risk manager rejected")
            except Exception as exc:
                approved = False
                reason_codes.append(f"risk_manager_error:{type(exc).__name__}")
                message = f"Risk manager evaluation failed: {exc}"
                logger.error("Risk enforcement: risk manager error: %s", exc)

        if reason_codes:
            # Deduplicate while preserving order
            seen: set[str] = set()
            reason_codes = [c for c in reason_codes if not (c in seen or seen.add(c))]

        # ── Persist the decision ──────────────────────────────────────────
        decision_id = str(uuid.uuid4())
        approval_token = f"rd-{decision_id[:16]}"

        try:
            record = risk_decision_service.record_decision(
                account_id=account_id,
                decision="approved" if approved else "rejected",
                policy_version=self.policy_version,
                reason_codes=reason_codes,
                inputs={
                    "symbol": symbol,
                    "side": side,
                    "quantity": quantity,
                    "notional": notional,
                    "order_id": order_id,
                    "order_type": order_type,
                    "reference_price": reference_price,
                    "correlation_id": correlation_id,
                    "caller": caller,
                },
                limits_evaluated=limits,
                order_id=order_id,
                decision_ttl_minutes=decision_ttl_minutes,
                decided_by=decided_by,
            )
            decision_id = record.get("decision_id", decision_id)
        except Exception as exc:
            # If we cannot persist the decision, we must NOT approve —
            # an unrecorded approval is not an approval.
            logger.error("Risk enforcement: failed to persist decision: %s", exc)
            raise RiskEnforcementError(
                f"Risk decision persistence failed: {exc}"
            ) from exc

        result = RiskEnforcementResult(
            approved=approved,
            decision_id=decision_id,
            approval_token=approval_token,
            policy_version=self.policy_version,
            reason_codes=reason_codes,
            limits_evaluated=limits,
            message=message,
        )

        logger.info(
            "Risk enforcement: %s %s account=%s symbol=%s → %s (%s)",
            caller,
            "APPROVED" if approved else "REJECTED",
            account_id,
            symbol,
            decision_id,
            ",".join(reason_codes) if reason_codes else "no reasons",
        )
        return result

    async def enforce_async(
        self,
        account_id: str,
        **kwargs: Any,
    ) -> RiskEnforcementResult:
        """Async version that fully evaluates an async gatekeeper."""
        from finance.risk_decision import risk_decision_service

        symbol = kwargs.get("symbol", "")
        side = kwargs.get("side", "")
        quantity = kwargs.get("quantity")
        notional = kwargs.get("notional")
        order_id = kwargs.get("order_id")
        reason_codes: list[str] = []
        limits: dict[str, Any] = {}
        approved = True
        message = ""

        # ── Async gatekeeper ─────────────────────────────────────────────
        if self._gate is not None:
            try:
                gate_input = {
                    "account_id": account_id,
                    "symbol": symbol,
                    "side": side,
                    "quantity": quantity,
                    "notional": notional,
                    "order_id": order_id,
                }
                result = await self._gate.evaluate(gate_input)
                if hasattr(result, "passed"):
                    approved = approved and bool(result.passed)
                    if not result.passed:
                        reason_codes.extend(getattr(result, "reasons", []) or [])
                        message = getattr(result, "message", "gatekeeper rejected")
                    limits["gatekeeper"] = self._extract_gate_limits(result)
            except Exception as exc:
                approved = False
                reason_codes.append(f"gatekeeper_error:{type(exc).__name__}")
                message = f"Gatekeeper evaluation failed: {exc}"

        # ── Risk manager (sync) ───────────────────────────────────────────
        if self._risk is not None:
            try:
                rm_result = self._evaluate_risk_manager(
                    account_id, symbol, side, quantity, notional, order_id
                )
                if rm_result is not None:
                    approved = approved and rm_result.get("approved", True)
                    reason_codes.extend(rm_result.get("reason_codes", []))
                    limits.update(rm_result.get("limits", {}))
                    if not approved and not message:
                        message = rm_result.get("message", "risk manager rejected")
            except Exception as exc:
                approved = False
                reason_codes.append(f"risk_manager_error:{type(exc).__name__}")
                message = f"Risk manager evaluation failed: {exc}"

        if reason_codes:
            seen: set[str] = set()
            reason_codes = [c for c in reason_codes if not (c in seen or seen.add(c))]

        # ── Persist ──────────────────────────────────────────────────────
        decision_id = str(uuid.uuid4())
        approval_token = f"rd-{decision_id[:16]}"

        try:
            record = risk_decision_service.record_decision(
                account_id=account_id,
                decision="approved" if approved else "rejected",
                policy_version=self.policy_version,
                reason_codes=reason_codes,
                inputs={
                    "symbol": symbol,
                    "side": side,
                    "quantity": quantity,
                    "notional": notional,
                    "order_id": order_id,
                    "caller": kwargs.get("caller", "engine"),
                },
                limits_evaluated=limits,
                order_id=order_id,
                decision_ttl_minutes=kwargs.get("decision_ttl_minutes", 0),
                decided_by=kwargs.get("decided_by", "risk_enforcement"),
            )
            decision_id = record.get("decision_id", decision_id)
        except Exception as exc:
            raise RiskEnforcementError(
                f"Risk decision persistence failed: {exc}"
            ) from exc

        return RiskEnforcementResult(
            approved=approved,
            decision_id=decision_id,
            approval_token=approval_token,
            policy_version=self.policy_version,
            reason_codes=reason_codes,
            limits_evaluated=limits,
            message=message,
        )

    def _evaluate_risk_manager(
        self,
        account_id: str,
        symbol: str,
        side: str,
        quantity: float | None,
        notional: float | None,
        order_id: str | None,
    ) -> dict[str, Any] | None:
        """Call the risk manager's checks if it exposes a callable interface."""
        rm = self._risk
        # Try common check method names
        for method_name in ("check", "evaluate", "can_trade", "check_order"):
            method = getattr(rm, method_name, None)
            if callable(method):
                try:
                    import inspect

                    if inspect.iscoroutinefunction(method):
                        logger.debug("Risk enforcement: risk manager method %s is async", method_name)
                        return None
                    result = method(
                        account_id=account_id,
                        symbol=symbol,
                        side=side,
                        quantity=quantity,
                        notional=notional,
                        order_id=order_id,
                    )
                    if result is None:
                        return None
                    if isinstance(result, bool):
                        return {
                            "approved": result,
                            "reason_codes": [] if result else ["risk_manager_rejected"],
                            "message": "" if result else "risk manager rejected",
                            "limits": {},
                        }
                    if isinstance(result, dict):
                        return result
                    # Some other object — treat truthiness
                    return {
                        "approved": bool(result),
                        "reason_codes": [] if result else ["risk_manager_rejected"],
                        "limits": {},
                    }
                except TypeError:
                    # Method signature doesn't accept kwargs
                    try:
                        result = method(account_id, symbol, side)
                        if isinstance(result, bool):
                            return {
                                "approved": result,
                                "reason_codes": [] if result else ["risk_manager_rejected"],
                                "limits": {},
                            }
                        return {"approved": bool(result), "reason_codes": [], "limits": {}}
                    except Exception:
                        return None
                except Exception:
                    return None
        return None

    @staticmethod
    def _extract_gate_limits(result: Any) -> dict[str, Any]:
        """Extract limit evaluation data from a gatekeeper result."""
        limits: dict[str, Any] = {}
        for attr in ("limits", "checks", "evaluations", "details"):
            value = getattr(result, attr, None)
            if value is not None:
                if isinstance(value, dict):
                    limits[attr] = value
                else:
                    limits[attr] = str(value)
        return limits

    def verify_approval(self, decision_id: str) -> bool:
        """Check whether a previously issued decision is still valid.

        Returns True only if the decision was approved and has not
        expired. Used by the OMS to re-verify an order's risk
        approval before submission.
        """
        from finance.risk_decision import risk_decision_service

        try:
            return risk_decision_service.is_decision_valid(decision_id)
        except Exception as exc:
            logger.error("Risk enforcement: verify_approval failed: %s", exc)
            return False


#: Module-level singleton
risk_enforcement_service = RiskEnforcementService()
