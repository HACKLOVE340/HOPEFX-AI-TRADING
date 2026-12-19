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

import hashlib
import json
import logging
import math
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

logger = logging.getLogger(__name__)


class RiskDecisionError(Exception):
    """Raised when a risk decision operation fails."""


class RiskDecisionStoreUnreadable(RiskDecisionError):
    """The decision store could not be read, so no answer is known.

    Distinct from "unknown decision" on purpose. ``is_decision_valid`` answers
    ``False`` only when the store was read and the decision is absent, not
    approved or expired. A missing table, a lost connection or a refused query
    is not that answer: returning ``False`` would make an outage look like an
    unknown id, and returning ``True`` would make it an approval. Callers that
    authorise execution must refuse on this and say the store was unreadable.
    """


def _as_utc(moment: datetime) -> datetime:
    """An expiry read back from the store, made comparable with an aware now.

    ``record_decision`` writes ``datetime.now(UTC) + ttl``. PostgreSQL returns it
    aware; SQLite drops the offset and returns it naive, and comparing that with
    ``datetime.now(UTC)`` raises ``TypeError``. The value was written as UTC, so a
    naive one is read as UTC rather than as local time.
    """
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


# The private capability is tied to this stored snapshot, not only its ID.
_CAPABILITY_SNAPSHOT_FIELDS = (
    "decision_id",
    "decision",
    "account_id",
    "order_id",
    "symbol",
    "side",
    "quantity",
    "policy_version",
    "inputs_json",
    "limits_evaluated",
    "reason_codes",
    "decided_by",
    "decided_at",
    "decision_expires_at",
)


def _capability_snapshot(record: Any) -> tuple[dict[str, Any], str]:
    values = {field: getattr(record, field) for field in _CAPABILITY_SNAPSHOT_FIELDS}
    payload = json.dumps(values, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return values, hashlib.sha256(payload).hexdigest()


def _capability_deadline_clock(session: Any) -> Any:
    """Database-side conservative clock; reject dialects not reviewed here.

    SQLite's CURRENT_TIMESTAMP is truncated to seconds. Its next second is
    an upper bound for that clock sample, so near-expiry decisions may be
    rejected early. PostgreSQL's CURRENT_TIMESTAMP is fixed at transaction
    start, so use the wall-clock function instead. Neither protects against
    a bad database clock or a delay between the update and a broker send.
    """
    from sqlalchemy import func

    dialect = session.get_bind().dialect.name
    if dialect == "sqlite":
        return func.datetime(func.current_timestamp(), "+1 second")
    if dialect == "postgresql":
        return func.clock_timestamp()
    raise RiskDecisionError(f"unsupported capability database dialect: {dialect}")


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
            A record without an expiry is retained for audit but cannot verify
            as an authorization.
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
        if isinstance(inputs, dict) and "execution_intent_v1" in inputs:
            raise RiskDecisionError("reserved execution intent must be issued through the authorization service")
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

    def _record_authorized_execution(
        self, intent: dict[str, Any], *, policy_version: str, ttl_minutes: float, decided_by: str
    ) -> tuple[str, str]:
        """Persist the approved intent and its secret in one transaction.

        Internal to the risk enforcer: callers must first evaluate the complete
        intent. A commit error is ambiguous and never returns a usable token.
        """
        from database.models import RiskDecision
        from finance.execution_authorization import MAX_EXECUTION_TTL_MINUTES, canonical_intent, encode_intent

        order = canonical_intent(intent)
        if (
            isinstance(ttl_minutes, bool)
            or not math.isfinite(float(ttl_minutes))
            or not 0 < float(ttl_minutes) <= MAX_EXECUTION_TTL_MINUTES
        ):
            raise RiskDecisionError("execution authorization needs a TTL of at most two minutes")
        if not isinstance(policy_version, str) or not policy_version.strip():
            raise RiskDecisionError("execution authorization needs a policy version")
        token = "rda-" + secrets.token_urlsafe(32)
        decision_id = str(uuid.uuid4())
        now = datetime.now(UTC)
        session = self._session()
        try:
            record = RiskDecision(
                decision_id=decision_id,
                account_id=order["account_id"],
                order_id=order["order_id"],
                symbol=order["symbol"],
                side=order["side"],
                quantity=order["quantity"],
                decision="approved",
                policy_version=policy_version,
                inputs_json=encode_intent(order),
                reason_codes="[]",
                limits_evaluated="{}",
                decided_by=decided_by,
                decided_at=now,
                decision_expires_at=now + timedelta(minutes=float(ttl_minutes)),
                capability_digest=hashlib.sha256(token.encode("ascii")).hexdigest(),
                capability_order_key=hashlib.sha256(
                    json.dumps(
                        [order["account_id"], order["order_id"]], ensure_ascii=True, separators=(",", ":")
                    ).encode("utf-8")
                ).hexdigest(),
            )
            session.add(record)
            session.flush()
            session.refresh(record)
            _, record.capability_binding_digest = _capability_snapshot(record)
            session.commit()
            return decision_id, token
        except Exception as exc:
            session.rollback()
            raise RiskDecisionError("execution decision persistence failed") from exc
        finally:
            session.close()

    def _read(self, decision_id: str) -> Any:
        """The stored record for ``decision_id``, or ``None`` when the store has none.

        Raises :class:`RiskDecisionStoreUnreadable` when the store cannot answer
        (cannot be opened, table missing, query refused). ``SQLAlchemyError`` is
        caught rather than ``OperationalError`` alone because PostgreSQL reports a
        missing table as ``ProgrammingError``.
        """
        from sqlalchemy.exc import SQLAlchemyError

        from database.models import RiskDecision

        try:
            session = self._session()
        except Exception as exc:
            raise RiskDecisionStoreUnreadable(
                f"risk decision store could not be opened: {type(exc).__name__}: {exc}"
            ) from exc
        try:
            return session.query(RiskDecision).filter(RiskDecision.decision_id == decision_id).first()
        except SQLAlchemyError as exc:
            raise RiskDecisionStoreUnreadable(
                f"risk decision store could not be read: {type(exc).__name__}: {exc}"
            ) from exc
        finally:
            session.close()

    def _issue_execution_capability(self, decision_id: str) -> str | None:
        """Experimental storage primitive, not yet an execution authorization.

        Issue once, only for a currently approved, expiring, fully bound record.
        A lost token is deliberately not recoverable or reissued. Privacy is not
        an authorization boundary: any in-process caller with a decision ID can
        invoke this. Do not expose or wire it to execution; issuance must first
        be coupled securely to approved decision creation with full order binding.
        """
        from sqlalchemy import update

        from database.models import RiskDecision

        if not isinstance(decision_id, str) or not decision_id.strip():
            return None
        record = self._read(decision_id)
        if record is None or record.decision != "approved" or record.decision_expires_at is None:
            return None
        try:
            if "execution_intent_v1" in json.loads(record.inputs_json or "{}"):
                return None
        except (TypeError, ValueError):
            return None
        if any(
            not isinstance(value, str) or not value.strip() or value != value.strip()
            for value in (record.account_id, record.order_id, record.symbol)
        ):
            return None
        if record.side not in {"BUY", "SELL"}:
            return None
        try:
            quantity = float(record.quantity)
            if not math.isfinite(quantity) or quantity <= 0:
                return None
        except (TypeError, ValueError, OverflowError):
            return None
        snapshot, binding_digest = _capability_snapshot(record)
        token = "rda-" + secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        session = self._session()
        try:
            # Match the snapshot too: a concurrent policy or binding change
            # must not get a capability minted for the earlier record.
            result = session.execute(
                update(RiskDecision)
                .where(
                    *(getattr(RiskDecision, field) == value for field, value in snapshot.items()),
                    RiskDecision.decision_expires_at > _capability_deadline_clock(session),
                    RiskDecision.capability_digest.is_(None),
                    RiskDecision.capability_binding_digest.is_(None),
                    RiskDecision.capability_consumed_at.is_(None),
                    RiskDecision.capability_revoked_at.is_(None),
                )
                .values(capability_digest=digest, capability_binding_digest=binding_digest)
            )
            if result.rowcount != 1:
                session.rollback()
                return None
            session.commit()
            return token
        except Exception as exc:
            session.rollback()
            raise RiskDecisionError("execution capability issuance failed") from exc
        finally:
            session.close()

    def _consume_execution_capability(
        self,
        decision_id: str,
        token: str,
        *,
        account_id: str,
        order_id: str,
        symbol: str,
        side: str,
        quantity: Any,
        expected_inputs_json: str | None = None,
    ) -> bool:
        """Atomically consume the matching capability, once, in the database.

        This private primitive binds only the listed fields. It does not bind
        broker identity, order type, prices or the full execution intent; it
        MUST NOT be used to authorize a broker send without those checks.
        """
        from sqlalchemy import func, update

        from database.models import RiskDecision

        if any(
            not isinstance(value, str) or not value.strip() or value != value.strip()
            for value in (decision_id, token, account_id, order_id, symbol, side)
        ) or side not in {"BUY", "SELL"}:
            return False
        if isinstance(quantity, bool):
            return False
        try:
            decimal_quantity = Decimal(str(quantity))
            number = float(decimal_quantity)
            if (
                not decimal_quantity.is_finite()
                or not math.isfinite(number)
                or number <= 0
                or Decimal(str(number)) != decimal_quantity
            ):
                return False
            digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        except (InvalidOperation, TypeError, ValueError, OverflowError, UnicodeEncodeError):
            return False
        record = self._read(decision_id)
        if record is None:
            return False
        snapshot, binding_digest = _capability_snapshot(record)
        if expected_inputs_json is not None and record.inputs_json != expected_inputs_json:
            return False
        session = self._session()
        try:
            result = session.execute(
                update(RiskDecision)
                .where(
                    *(getattr(RiskDecision, field) == value for field, value in snapshot.items()),
                    RiskDecision.decision_id == decision_id,
                    RiskDecision.decision == "approved",
                    RiskDecision.account_id == account_id,
                    RiskDecision.order_id == order_id,
                    RiskDecision.symbol == symbol,
                    RiskDecision.side == side,
                    RiskDecision.quantity == number,
                    RiskDecision.decision_expires_at > _capability_deadline_clock(session),
                    RiskDecision.capability_digest == digest,
                    RiskDecision.capability_binding_digest == binding_digest,
                    RiskDecision.capability_consumed_at.is_(None),
                    RiskDecision.capability_revoked_at.is_(None),
                )
                .values(capability_consumed_at=func.current_timestamp())
            )
            if result.rowcount != 1:
                session.rollback()
                return False
            session.commit()
            return True
        except Exception as exc:
            session.rollback()
            raise RiskDecisionError("execution capability consumption failed") from exc
        finally:
            session.close()

    def _suspend_decision_and_capability(self, decision_id: str) -> bool:
        """Experimentally suspend an approval and permanently revoke its capability.

        A single conditional update serializes this transition against issue and
        consumption. A consumer which already committed may have acted; this
        cannot cancel an order. This private storage method is not wired to any
        public risk control, broker route, or distributed revocation protocol.
        Direct database writes can bypass it and require separate controls.
        """
        from sqlalchemy import func, update

        from database.models import RiskDecision

        if not isinstance(decision_id, str) or not decision_id.strip() or decision_id != decision_id.strip():
            return False
        session = self._session()
        try:
            result = session.execute(
                update(RiskDecision)
                .where(RiskDecision.decision_id == decision_id, RiskDecision.decision == "approved")
                .values(
                    decision="suspended",
                    capability_revoked_at=func.coalesce(RiskDecision.capability_revoked_at, func.current_timestamp()),
                )
            )
            if result.rowcount != 1:
                session.rollback()
                return False
            session.commit()
            return True
        except Exception as exc:
            session.rollback()
            raise RiskDecisionError("decision suspension failed") from exc
        finally:
            session.close()

    def is_decision_valid(self, decision_id: str) -> bool:
        """Check whether a risk decision is still valid (not expired).

        ``False`` means the store answered and the decision is unknown, not
        approved, lacks an expiry, or is expired. An unreadable store raises
        :class:`RiskDecisionStoreUnreadable`; it never reads as ``False`` or ``True``.
        """
        record = self._read(decision_id)
        if not record:
            return False
        if record.decision != "approved" or record.capability_revoked_at is not None:
            return False
        if record.decision_expires_at is None:
            return False
        return _as_utc(record.decision_expires_at) > datetime.now(UTC)

    def get_decision(self, decision_id: str) -> dict[str, Any] | None:
        """Retrieve a risk decision record, including what it approved.

        ``None`` means the store answered and has no such decision. An unreadable
        store raises :class:`RiskDecisionStoreUnreadable`.
        """
        record = self._read(decision_id)
        if not record:
            return None
        return {
            "decision_id": record.decision_id,
            "account_id": record.account_id,
            "order_id": record.order_id,
            # What the decision approved. ``ExecutionEngine`` binds an order to
            # these and refuses when any is missing, so a read that left them out
            # made every real decision unable to authorise anything.
            "symbol": record.symbol,
            "side": record.side,
            "quantity": record.quantity,
            "decision": record.decision,
            "policy_version": record.policy_version,
            "reason_codes": json.loads(record.reason_codes or "[]"),
            "inputs": json.loads(record.inputs_json or "{}"),
            "limits_evaluated": json.loads(record.limits_evaluated or "{}"),
            "decision_expires_at": record.decision_expires_at.isoformat() if record.decision_expires_at else None,
            "decided_by": record.decided_by,
            "decided_at": record.decided_at.isoformat() if record.decided_at else None,
        }


#: Module-level singleton
risk_decision_service = RiskDecisionService()
