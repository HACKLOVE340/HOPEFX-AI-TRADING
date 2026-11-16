# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""finance/risk_decision.py
==========================
Risk decision domain service.

Every risk authorization decision is persisted with its inputs, the
policy version that applied, reason codes, evaluated limits, and an
expiry. A previously approved decision does not remain valid indefinitely
— for high-risk actions, risk must be evaluated against current state
immediately before submission.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

logger = logging.getLogger(__name__)


class RiskDecisionError(Exception):
    """Raised when a risk decision operation fails."""


class RiskDecisionService:
    """Persist and query risk authorization decisions."""

    def __init__(self, session_factory: Any = None) -> None:
        self._session_factory = session_factory

    def _session(self) -> Any:
        if self._session_factory is not None:
            return self._session_factory()
        from database.connection import SessionLocal

        return SessionLocal()

    def record_decision(
        self,
        *,
        account_id: str,
        decision: str,
        policy_version: str,
        reason_codes: list[str] | None = None,
        inputs: dict[str, Any] | None = None,
        limits_evaluated: dict[str, Any] | None = None,
        order_id: str | None = None,
        decision_ttl_minutes: float = 0,
        decided_by: str | None = None,
        symbol: str | None = None,
        side: str | None = None,
        quantity: float | None = None,
    ) -> dict[str, Any]:
        """Record a risk authorization decision.

        Parameters
        ----------
        account_id
            The account this decision applies to.
        decision
            'approved', 'rejected', or 'suspended'.
        policy_version
            The risk policy version that was evaluated.
        reason_codes
            List of reason codes explaining the decision.
        inputs
            JSON-serializable dict of inputs used in the evaluation.
        limits_evaluated
            JSON-serializable dict of limits that were checked.
        order_id
            Optional order this decision applies to.
        decision_ttl_minutes
            If > 0, the decision expires after this many minutes.
            Approved decisions should not remain valid indefinitely.
        decided_by
            The identity (user or system) that made the decision.
        symbol, side, quantity
            What the decision approved. Recorded so the authorisation can be
            bound to the order it was issued for: without them a token attests
            that a decision happened, not what it approved, and a single
            approval would authorise any order within its TTL.

        Returns
        -------
        dict with decision_id and details.
        """
        if decision not in ("approved", "rejected", "suspended"):
            raise RiskDecisionError(f"Invalid decision: {decision!r}")

        session = self._session()
        try:
            from database.models import RiskDecision

            decision_id = str(uuid.uuid4())
            expires_at = None
            if decision_ttl_minutes > 0:
                expires_at = datetime.now(UTC) + timedelta(minutes=decision_ttl_minutes)

            record = RiskDecision(
                decision_id=decision_id,
                account_id=account_id,
                order_id=order_id,
                decision=decision,
                policy_version=policy_version,
                reason_codes=json.dumps(reason_codes or []),
                inputs_json=json.dumps(inputs or {}),
                limits_evaluated=json.dumps(limits_evaluated or {}),
                decision_expires_at=expires_at,
                decided_by=decided_by,
                decided_at=datetime.now(UTC),
                symbol=str(symbol).strip().upper() if symbol else None,
                side=str(side).strip().upper() if side else None,
                quantity=float(quantity) if quantity is not None else None,
            )
            session.add(record)
            session.commit()

            return {
                "decision_id": decision_id,
                "account_id": account_id,
                "order_id": order_id,
                "symbol": (str(symbol).strip().upper() if symbol else None),
                "side": (str(side).strip().upper() if side else None),
                "quantity": (float(quantity) if quantity is not None else None),
                "decision": decision,
                "policy_version": policy_version,
                "reason_codes": reason_codes or [],
                "decision_expires_at": expires_at.isoformat() if expires_at else None,
                "decided_by": decided_by,
            }
        except RiskDecisionError:
            raise
        except Exception as exc:
            session.rollback()
            raise RiskDecisionError(f"Failed to record risk decision: {exc}") from exc
        finally:
            session.close()

    def is_decision_valid(self, decision_id: str) -> bool:
        """Check whether a risk decision is still valid (not expired)."""
        session = self._session()
        try:
            from database.models import RiskDecision

            record = (
                session.query(RiskDecision)
                .filter(RiskDecision.decision_id == decision_id)
                .first()
            )
            if not record:
                return False
            if record.decision != "approved":
                return False
            if record.decision_expires_at is None:
                return True
            return record.decision_expires_at > datetime.now(UTC)
        finally:
            session.close()

    def get_decision(self, decision_id: str) -> dict[str, Any] | None:
        """Retrieve a risk decision record."""
        session = self._session()
        try:
            from database.models import RiskDecision

            record = (
                session.query(RiskDecision)
                .filter(RiskDecision.decision_id == decision_id)
                .first()
            )
            if not record:
                return None
            return {
                "decision_id": record.decision_id,
                "account_id": record.account_id,
                "order_id": record.order_id,
                "decision": record.decision,
                "policy_version": record.policy_version,
                "reason_codes": json.loads(record.reason_codes or "[]"),
                "inputs": json.loads(record.inputs_json or "{}"),
                "limits_evaluated": json.loads(record.limits_evaluated or "{}"),
                "decision_expires_at": record.decision_expires_at.isoformat()
                if record.decision_expires_at
                else None,
                "decided_by": record.decided_by,
                "decided_at": record.decided_at.isoformat() if record.decided_at else None,
            }
        finally:
            session.close()


#: Module-level singleton
risk_decision_service = RiskDecisionService()
