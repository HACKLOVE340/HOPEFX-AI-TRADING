# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""finance/risk_enforcement.py
=============================
Risk decision evaluation and persistence.

This service evaluates configured validators and stores an auditable risk
decision. It is not wired to every execution route. Its durable decision is
not yet a single-use broker authorization, and the legacy approval_token field
is empty until a persisted, verifiable token contract is implemented. A stored
approval alone is not proof that an order was submitted or safely authorized.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)

# Matches the existing 120-second in-process approval lifetime.
DEFAULT_DECISION_TTL_MINUTES = 2


def _valid_decision_ttl(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    try:
        ttl = float(value)
    except (TypeError, ValueError, OverflowError):
        return False
    return math.isfinite(ttl) and ttl > 0


class RiskEnforcementError(Exception):
    """Raised when risk enforcement cannot be performed or is rejected."""


@dataclass
class RiskEnforcementResult:
    """Result of a risk enforcement check."""

    approved: bool
    decision_id: str
    approval_token: str = field(repr=False)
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
    """Evaluate risk policy and persist a decision when called.

    The service delegates evaluation to configured validators and persists a
    decision. Execution routes must reject unapproved results; existing route
    wiring and broker-side enforcement must be verified separately.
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

    def authorize_execution(self, intent: dict[str, Any], *, ttl_minutes: float = 2) -> RiskEnforcementResult:
        """Approve and atomically issue a full-intent paper capability.

        Requires a configured synchronous full-intent gatekeeper. Legacy
        validators alone are insufficient because they do not see every order
        field. The caller must obtain the account identity independently; this
        method does not prove ownership of the supplied account label.
        """
        import copy
        import inspect

        from finance.execution_authorization import MAX_EXECUTION_TTL_MINUTES, canonical_intent, encode_intent
        from finance.risk_decision import risk_decision_service

        if self._gate is None or not callable(getattr(self._gate, "evaluate", None)):
            raise RiskEnforcementError("a full-intent gatekeeper is required")
        if inspect.iscoroutinefunction(self._gate.evaluate):
            raise RiskEnforcementError("full-intent gatekeeper must be synchronous")
        try:
            order = canonical_intent(intent)
            if not _valid_decision_ttl(ttl_minutes) or float(ttl_minutes) > MAX_EXECUTION_TTL_MINUTES:
                raise ValueError("authorization TTL must be positive and at most two minutes")
            evaluated_order = copy.deepcopy(order)
            verdict = self._gate.evaluate(evaluated_order)
            if inspect.isawaitable(verdict):
                if inspect.iscoroutine(verdict):
                    verdict.close()
                raise ValueError("asynchronous verdict cannot be used here")
            if encode_intent(evaluated_order) != encode_intent(order):
                raise ValueError("gatekeeper changed the order being evaluated")
            if verdict is not True:
                raise ValueError("full-intent gatekeeper did not explicitly approve")
            if self._risk is not None:
                risk = self._evaluate_risk_manager(
                    order["account_id"], order["symbol"], order["side"], order["quantity"], None, order["order_id"]
                )
                if not isinstance(risk, dict) or risk.get("approved") is not True:
                    raise ValueError("risk manager did not explicitly approve")
            decision_id, token = risk_decision_service._record_authorized_execution(
                order, policy_version=self.policy_version, ttl_minutes=float(ttl_minutes), decided_by="risk_enforcement"
            )
        except Exception as exc:
            raise RiskEnforcementError("full-intent authorization refused or unavailable") from exc
        return RiskEnforcementResult(
            approved=True, decision_id=decision_id, approval_token=token, policy_version=self.policy_version
        )

    async def authorize_execution_async(
        self, intent: dict[str, Any], *, ttl_minutes: float = 2
    ) -> RiskEnforcementResult:
        """Issue for an explicitly approving full-intent async or sync policy.

        Async policies must accept the same complete intent and return literal
        True. This is not an adapter for signal-oriented gatekeepers and does
        not establish a trusted caller or authenticate the account.
        """
        import asyncio
        import copy
        import inspect

        from finance.execution_authorization import MAX_EXECUTION_TTL_MINUTES, canonical_intent, encode_intent
        from finance.risk_decision import risk_decision_service

        gate = self._gate
        evaluate = getattr(gate, "evaluate", None)
        if not callable(evaluate):
            raise RiskEnforcementError("a full-intent gatekeeper is required")
        if not inspect.iscoroutinefunction(evaluate):
            return await asyncio.to_thread(self.authorize_execution, intent, ttl_minutes=ttl_minutes)
        try:
            order = canonical_intent(intent)
            if not _valid_decision_ttl(ttl_minutes) or float(ttl_minutes) > MAX_EXECUTION_TTL_MINUTES:
                raise ValueError("authorization TTL must be positive and at most two minutes")
            evaluated_order = copy.deepcopy(order)
            verdict = await evaluate(evaluated_order)
            if encode_intent(evaluated_order) != encode_intent(order):
                raise ValueError("gatekeeper changed the order being evaluated")
            if verdict is not True:
                raise ValueError("full-intent gatekeeper did not explicitly approve")

            def persist_approved() -> tuple[str, str]:
                if self._risk is not None:
                    risk = self._evaluate_risk_manager(
                        order["account_id"], order["symbol"], order["side"], order["quantity"], None, order["order_id"]
                    )
                    if not isinstance(risk, dict) or risk.get("approved") is not True:
                        raise ValueError("risk manager did not explicitly approve")
                return risk_decision_service._record_authorized_execution(
                    order,
                    policy_version=self.policy_version,
                    ttl_minutes=float(ttl_minutes),
                    decided_by="risk_enforcement",
                )

            decision_id, token = await asyncio.to_thread(persist_approved)
        except Exception as exc:
            raise RiskEnforcementError("full-intent authorization refused or unavailable") from exc
        return RiskEnforcementResult(
            approved=True, decision_id=decision_id, approval_token=token, policy_version=self.policy_version
        )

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
        decision_ttl_minutes: int = DEFAULT_DECISION_TTL_MINUTES,
        decided_by: str = "risk_enforcement",
        caller: str = "engine",
    ) -> RiskEnforcementResult:
        """Evaluate risk policy and persist a decision record.

        Returns a :class:`RiskEnforcementResult`. If the risk manager
        or gatekeeper rejects the order, the result has
        ``approved=False`` and the caller must not submit.

        Raises :class:`RiskEnforcementError` if no risk manager is
        configured — enforcement cannot be skipped.

        Risk enforcement is FAIL-CLOSED. If no risk manager and no
        gatekeeper are configured, the order is REJECTED by default.
        An unapproved order is never submitted. This is the institutional
        risk-control guarantee: absence of a risk validator means the
        order is blocked, not waved through.
        """
        from finance.risk_decision import risk_decision_service

        # Gather reason codes from the risk manager / gatekeeper.
        reason_codes: list[str] = []
        limits: dict[str, Any] = {}
        # FAIL-CLOSED default: approved is False until a risk validator
        # affirmatively approves. No risk validator = no approval.
        approved = False
        message = ""

        # ── Fail-closed guard: no risk validator configured ───────────────
        if self._risk is None and self._gate is None:
            reason_codes.append("no_risk_manager_configured")
            message = "Risk enforcement fail-closed: no risk manager or gatekeeper configured"
            logger.critical(
                "Risk enforcement: rejecting order for account %s — no risk validator configured (fail-closed default)",
                account_id,
            )
            # Still persist the rejection so the decision is auditable
            return self._persist_and_build(
                account_id,
                symbol,
                side,
                quantity,
                notional,
                order_id,
                reason_codes,
                limits,
                approved,
                message,
                order_type,
                reference_price,
                correlation_id,
                decision_ttl_minutes,
                decided_by,
                caller,
            )

        # ── Evaluate via the gatekeeper (if wired) ────────────────────────
        gate_passed: bool | None = None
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
                        "Risk enforcement: gatekeeper.evaluate is async; use enforce_async for full gate evaluation."
                    )
                else:
                    result = self._gate.evaluate(gate_input)
                    if hasattr(result, "passed"):
                        gate_passed = result.passed is True
                        if not gate_passed:
                            reason_codes.extend(getattr(result, "reasons", []) or [])
                            message = getattr(result, "message", "gatekeeper rejected")
                        limits["gatekeeper"] = self._extract_gate_limits(result)
                    else:
                        gate_passed = result is True
                        if not gate_passed:
                            reason_codes.append("gatekeeper_rejected")
                            message = "gatekeeper rejected"
            except Exception as exc:
                gate_passed = False
                reason_codes.append(f"gatekeeper_error:{type(exc).__name__}")
                message = f"Gatekeeper evaluation failed: {exc}"
                logger.error("Risk enforcement: gatekeeper error: %s", exc)

        # ── Evaluate via the risk manager (if wired) ──────────────────────
        rm_passed: bool | None = None
        if self._risk is not None:
            try:
                rm_result = self._evaluate_risk_manager(account_id, symbol, side, quantity, notional, order_id)
                if rm_result is not None:
                    rm_passed = rm_result.get("approved") is True
                    reason_codes.extend(rm_result.get("reason_codes", []))
                    limits.update(rm_result.get("limits", {}))
                    if not rm_passed and not message:
                        message = rm_result.get("message", "risk manager rejected")
            except Exception as exc:
                rm_passed = False
                reason_codes.append(f"risk_manager_error:{type(exc).__name__}")
                message = f"Risk manager evaluation failed: {exc}"
                logger.error("Risk enforcement: risk manager error: %s", exc)

        # ── Compute fail-closed approval ───────────────────────────────────
        # approved is True only if at least one validator was configured
        # AND every configured validator affirmatively approved.
        validators_evaluated = []
        if self._gate is not None:
            validators_evaluated.append(("gatekeeper", gate_passed))
        if self._risk is not None:
            validators_evaluated.append(("risk_manager", rm_passed))

        if not validators_evaluated:
            # Already handled by the fail-closed guard above, but defensive:
            approved = False
        else:
            approved = all(v for _, v in validators_evaluated if v is not None)
            # If any validator returned None (not evaluated), fail closed
            if any(v is None for _, v in validators_evaluated):
                approved = False
                reason_codes.append("validator_not_evaluated")

        if reason_codes:
            # Deduplicate while preserving order
            seen: set[str] = set()
            reason_codes = [c for c in reason_codes if not (c in seen or seen.add(c))]

        if approved and not _valid_decision_ttl(decision_ttl_minutes):
            approved = False
            reason_codes.append("invalid_decision_ttl")
            message = "Approval requires a positive finite expiry"

        # ── Persist the decision ──────────────────────────────────────────

        try:
            record = risk_decision_service.record_decision(
                account_id=account_id,
                decision="approved" if approved else "rejected",
                policy_version=self.policy_version,
                # The binding, as columns a verifier can query — not only as
                # JSON inside `inputs` below, which nothing compares against.
                symbol=symbol,
                side=side,
                quantity=quantity,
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
                decision_ttl_minutes=float(decision_ttl_minutes) if _valid_decision_ttl(decision_ttl_minutes) else 0,
                decided_by=decided_by,
            )
            persisted_id = record.get("decision_id") if isinstance(record, dict) else None
            if not isinstance(persisted_id, str) or not persisted_id.strip():
                raise ValueError("decision store returned no valid decision id")
            decision_id = persisted_id
        except Exception as exc:
            # If we cannot persist the decision, we must NOT approve —
            # an unrecorded approval is not an approval.
            logger.error("Risk enforcement: failed to persist decision: %s", exc)
            raise RiskEnforcementError(f"Risk decision persistence failed: {exc}") from exc

        result = RiskEnforcementResult(
            approved=approved,
            decision_id=decision_id,
            approval_token="",  # No persisted, verifiable token is issued yet.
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

    def _persist_and_build(
        self,
        account_id: str,
        symbol: str,
        side: str,
        quantity: Any,
        notional: Any,
        order_id: str | None,
        reason_codes: list[str],
        limits: dict[str, Any],
        approved: bool,
        message: str,
        order_type: str,
        reference_price: Any,
        correlation_id: str | None,
        decision_ttl_minutes: int,
        decided_by: str,
        caller: str,
    ) -> RiskEnforcementResult:
        """Persist a decision record and build the enforcement result."""
        from finance.risk_decision import risk_decision_service

        try:
            record = risk_decision_service.record_decision(
                account_id=account_id,
                decision="approved" if approved else "rejected",
                policy_version=self.policy_version,
                # The binding, as columns a verifier can query — not only as
                # JSON inside `inputs` below, which nothing compares against.
                symbol=symbol,
                side=side,
                quantity=quantity,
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
                decision_ttl_minutes=float(decision_ttl_minutes) if _valid_decision_ttl(decision_ttl_minutes) else 0,
                decided_by=decided_by,
            )
            persisted_id = record.get("decision_id") if isinstance(record, dict) else None
            if not isinstance(persisted_id, str) or not persisted_id.strip():
                raise ValueError("decision store returned no valid decision id")
            decision_id = persisted_id
        except Exception as exc:
            raise RiskEnforcementError(f"Risk decision persistence failed: {exc}") from exc

        result = RiskEnforcementResult(
            approved=approved,
            decision_id=decision_id,
            approval_token="",  # No persisted, verifiable token is issued yet.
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
        symbol = kwargs.get("symbol", "")
        side = kwargs.get("side", "")
        quantity = kwargs.get("quantity")
        notional = kwargs.get("notional")
        order_id = kwargs.get("order_id")
        reason_codes: list[str] = []
        limits: dict[str, Any] = {}
        # FAIL-CLOSED default: approved is False until a validator affirms.
        approved = False
        message = ""

        # ── Fail-closed guard: no risk validator configured ───────────────
        if self._risk is None and self._gate is None:
            reason_codes.append("no_risk_manager_configured")
            message = "Risk enforcement fail-closed: no risk manager or gatekeeper configured"
            logger.critical(
                "Risk enforcement (async): rejecting order for account %s — no risk validator "
                "configured (fail-closed default)",
                account_id,
            )
            return self._persist_and_build(
                account_id,
                symbol,
                side,
                quantity,
                notional,
                order_id,
                reason_codes,
                limits,
                approved,
                message,
                kwargs.get("order_type", "market"),
                kwargs.get("reference_price"),
                kwargs.get("correlation_id"),
                kwargs.get("decision_ttl_minutes", DEFAULT_DECISION_TTL_MINUTES),
                kwargs.get("decided_by", "risk_enforcement"),
                kwargs.get("caller", "engine"),
            )

        gate_passed: bool | None = None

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
                    gate_passed = result.passed is True
                    if not gate_passed:
                        reason_codes.extend(getattr(result, "reasons", []) or [])
                        message = getattr(result, "message", "gatekeeper rejected")
                    limits["gatekeeper"] = self._extract_gate_limits(result)
                else:
                    gate_passed = result is True
                    if not gate_passed:
                        reason_codes.append("gatekeeper_rejected")
                        message = "gatekeeper rejected"
            except Exception as exc:
                gate_passed = False
                reason_codes.append(f"gatekeeper_error:{type(exc).__name__}")
                message = f"Gatekeeper evaluation failed: {exc}"

        # ── Risk manager (sync) ───────────────────────────────────────────
        rm_passed: bool | None = None
        if self._risk is not None:
            try:
                rm_result = self._evaluate_risk_manager(account_id, symbol, side, quantity, notional, order_id)
                if rm_result is not None:
                    rm_passed = rm_result.get("approved") is True
                    reason_codes.extend(rm_result.get("reason_codes", []))
                    limits.update(rm_result.get("limits", {}))
                    if not rm_passed and not message:
                        message = rm_result.get("message", "risk manager rejected")
            except Exception as exc:
                rm_passed = False
                reason_codes.append(f"risk_manager_error:{type(exc).__name__}")
                message = f"Risk manager evaluation failed: {exc}"

        # ── Compute fail-closed approval ───────────────────────────────────
        validators_evaluated = []
        if self._gate is not None:
            validators_evaluated.append(("gatekeeper", gate_passed))
        if self._risk is not None:
            validators_evaluated.append(("risk_manager", rm_passed))

        if not validators_evaluated:
            approved = False
        else:
            approved = all(v for _, v in validators_evaluated if v is not None)
            if any(v is None for _, v in validators_evaluated):
                approved = False
                reason_codes.append("validator_not_evaluated")

        if reason_codes:
            seen: set[str] = set()
            reason_codes = [c for c in reason_codes if not (c in seen or seen.add(c))]

        if approved and not _valid_decision_ttl(kwargs.get("decision_ttl_minutes", DEFAULT_DECISION_TTL_MINUTES)):
            approved = False
            reason_codes.append("invalid_decision_ttl")
            message = "Approval requires a positive finite expiry"

        # ── Persist via helper ───────────────────────────────────────────
        return self._persist_and_build(
            account_id,
            symbol,
            side,
            quantity,
            notional,
            order_id,
            reason_codes,
            limits,
            approved,
            message,
            kwargs.get("order_type", "market"),
            kwargs.get("reference_price"),
            kwargs.get("correlation_id"),
            kwargs.get("decision_ttl_minutes", DEFAULT_DECISION_TTL_MINUTES),
            kwargs.get("decided_by", "risk_enforcement"),
            kwargs.get("caller", "engine"),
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
                    kwargs = {
                        "account_id": account_id,
                        "symbol": symbol,
                        "side": side,
                        "quantity": quantity,
                        "notional": notional,
                        "order_id": order_id,
                    }
                    # Choose the legacy signature before invoking the validator.
                    # A TypeError raised inside it must never trigger a second call.
                    signature = inspect.signature(method)
                    try:
                        signature.bind(**kwargs)
                    except TypeError:
                        signature.bind(account_id, symbol, side)
                        result = method(account_id, symbol, side)
                    else:
                        result = method(**kwargs)
                    if inspect.iscoroutine(result):
                        result.close()
                        return None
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
                    return {"approved": False, "reason_codes": ["risk_manager_rejected"], "limits": {}}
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

        Returns True only if the stored decision is approved and unexpired.
        This is not a token check or an atomic single-use authorization.
        """
        from finance.risk_decision import risk_decision_service

        try:
            return risk_decision_service.is_decision_valid(decision_id) is True
        except Exception as exc:
            logger.error("Risk enforcement: verify_approval failed: %s", exc)
            return False


#: Module-level singleton
risk_enforcement_service = RiskEnforcementService()
