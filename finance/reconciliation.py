# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""finance/reconciliation.py
============================
Broker reconciliation domain service.

The broker is authoritative for what it reports about its own account.
HOPEFX is authoritative for its internal records. This service compares
broker-reported snapshots with internal ledger state and records
discrepancies rather than silently overwriting either side.

Invariant E: A broker snapshot must be compared with the corresponding
internal account state using consistent timestamps, currencies,
valuation conventions and account scope.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)


class ReconciliationError(Exception):
    """Raised when a reconciliation operation fails."""


class ReconciliationService:
    """Broker-vs-internal reconciliation domain service."""

    def __init__(self, session_factory: Any = None) -> None:
        self._session_factory = session_factory

    def _session(self) -> Any:
        if self._session_factory is not None:
            return self._session_factory()
        from database.connection import SessionLocal

        return SessionLocal()

    @staticmethod
    def _to_decimal(value: Any) -> Decimal:
        if isinstance(value, Decimal):
            return value
        if isinstance(value, (int, str)):
            return Decimal(value)
        if isinstance(value, float):
            return Decimal(str(value))
        return Decimal(0)

    def record_broker_snapshot(
        self,
        *,
        account_id: str,
        broker_name: str,
        reported_equity: Any,
        reported_balance: Any,
        reported_margin_used: Any = 0,
        reported_free_margin: Any = 0,
        currency: str = "USD",
        observed_at: datetime | None = None,
        provider: str | None = None,
    ) -> dict[str, Any]:
        """Record a broker-reported account snapshot for reconciliation."""
        session = self._session()
        try:
            from database.models import BrokerSnapshot

            snapshot_id = str(uuid.uuid4())
            snapshot = BrokerSnapshot(
                snapshot_id=snapshot_id,
                account_id=account_id,
                broker_name=broker_name,
                reported_equity=self._to_decimal(reported_equity),
                reported_balance=self._to_decimal(reported_balance),
                reported_margin_used=self._to_decimal(reported_margin_used),
                reported_free_margin=self._to_decimal(reported_free_margin),
                currency=currency,
                observed_at=observed_at or datetime.now(UTC),
                provider=provider,
            )
            session.add(snapshot)
            session.commit()
            return {
                "snapshot_id": snapshot_id,
                "account_id": account_id,
                "broker_name": broker_name,
                "reported_equity": str(snapshot.reported_equity),
                "reported_balance": str(snapshot.reported_balance),
                "observed_at": snapshot.observed_at.isoformat(),
            }
        except Exception as exc:
            session.rollback()
            raise ReconciliationError(f"Failed to record broker snapshot: {exc}") from exc
        finally:
            session.close()

    def reconcile(
        self,
        *,
        account_id: str,
        broker_name: str,
        snapshot_id: str,
        internal_equity: Any,
        internal_balance: Any,
        equity_tolerance: Any = Decimal("0.01"),
        balance_tolerance: Any = Decimal("0.01"),
    ) -> dict[str, Any]:
        """Compare a broker snapshot with internal ledger state.

        Parameters
        ----------
        account_id
            The account being reconciled.
        broker_name
            Broker that reported the snapshot.
        snapshot_id
            The BrokerSnapshot to compare against.
        internal_equity
            HOPEFX's internal equity figure for this account.
        internal_balance
            HOPEFX's internal balance for this account.
        equity_tolerance
            Maximum difference allowed before flagging a discrepancy.
        balance_tolerance
            Maximum difference allowed before flagging a discrepancy.

        Returns
        -------
        dict with reconciliation_id, status, differences, and details.
        """
        session = self._session()
        try:
            from database.models import BrokerSnapshot, Reconciliation

            snapshot = (
                session.query(BrokerSnapshot)
                .filter(BrokerSnapshot.snapshot_id == snapshot_id)
                .first()
            )
            if not snapshot:
                raise ReconciliationError(f"Broker snapshot not found: {snapshot_id}")

            internal_eq = self._to_decimal(internal_equity)
            internal_bal = self._to_decimal(internal_balance)
            broker_eq = snapshot.reported_equity
            broker_bal = snapshot.reported_balance

            eq_diff = internal_eq - broker_eq
            bal_diff = internal_bal - broker_bal

            eq_ok = abs(eq_diff) <= self._to_decimal(equity_tolerance)
            bal_ok = abs(bal_diff) <= self._to_decimal(balance_tolerance)

            if eq_ok and bal_ok:
                status = "matched"
                reason = None
            else:
                status = "discrepancy"
                reasons = []
                if not eq_ok:
                    reasons.append(f"equity_difference={eq_diff} exceeds tolerance {equity_tolerance}")
                if not bal_ok:
                    reasons.append(f"balance_difference={bal_diff} exceeds tolerance {balance_tolerance}")
                reason = "; ".join(reasons)

            reconciliation_id = str(uuid.uuid4())
            record = Reconciliation(
                reconciliation_id=reconciliation_id,
                account_id=account_id,
                broker_name=broker_name,
                snapshot_id=snapshot_id,
                status=status,
                internal_equity=internal_eq,
                broker_equity=broker_eq,
                equity_difference=eq_diff,
                internal_balance=internal_bal,
                broker_balance=broker_bal,
                balance_difference=bal_diff,
                discrepancy_reason=reason,
                completed_at=datetime.now(UTC),
            )
            session.add(record)
            session.commit()

            return {
                "reconciliation_id": reconciliation_id,
                "status": status,
                "account_id": account_id,
                "broker_name": broker_name,
                "internal_equity": str(internal_eq),
                "broker_equity": str(broker_eq),
                "equity_difference": str(eq_diff),
                "internal_balance": str(internal_bal),
                "broker_balance": str(broker_bal),
                "balance_difference": str(bal_diff),
                "discrepancy_reason": reason,
                "completed_at": record.completed_at.isoformat(),
            }
        except ReconciliationError:
            raise
        except Exception as exc:
            session.rollback()
            raise ReconciliationError(f"Reconciliation failed: {exc}") from exc
        finally:
            session.close()

    def resolve_discrepancy(
        self,
        *,
        reconciliation_id: str,
        resolution_note: str,
        resolved_by: str,
    ) -> dict[str, Any]:
        """Mark a discrepancy reconciliation as resolved."""
        session = self._session()
        try:
            from database.models import Reconciliation

            record = (
                session.query(Reconciliation)
                .filter(Reconciliation.reconciliation_id == reconciliation_id)
                .first()
            )
            if not record:
                raise ReconciliationError(f"Reconciliation not found: {reconciliation_id}")

            if record.status not in ("discrepancy", "escalated"):
                raise ReconciliationError(
                    f"Cannot resolve reconciliation in status {record.status!r}"
                )

            record.status = "resolved"
            record.resolution_note = resolution_note
            record.resolved_by = resolved_by
            record.completed_at = datetime.now(UTC)
            session.commit()

            return {
                "reconciliation_id": reconciliation_id,
                "status": "resolved",
                "resolution_note": resolution_note,
                "resolved_by": resolved_by,
            }
        except ReconciliationError:
            raise
        except Exception as exc:
            session.rollback()
            raise ReconciliationError(f"Failed to resolve discrepancy: {exc}") from exc
        finally:
            session.close()

    def get_reconciliation(self, reconciliation_id: str) -> dict[str, Any] | None:
        """Retrieve a reconciliation record."""
        session = self._session()
        try:
            from database.models import Reconciliation

            record = (
                session.query(Reconciliation)
                .filter(Reconciliation.reconciliation_id == reconciliation_id)
                .first()
            )
            if not record:
                return None
            return {
                "reconciliation_id": record.reconciliation_id,
                "account_id": record.account_id,
                "broker_name": record.broker_name,
                "status": record.status,
                "internal_equity": str(record.internal_equity) if record.internal_equity else None,
                "broker_equity": str(record.broker_equity) if record.broker_equity else None,
                "equity_difference": str(record.equity_difference) if record.equity_difference else None,
                "discrepancy_reason": record.discrepancy_reason,
                "resolution_note": record.resolution_note,
                "resolved_by": record.resolved_by,
                "completed_at": record.completed_at.isoformat() if record.completed_at else None,
            }
        finally:
            session.close()


#: Module-level singleton
reconciliation_service = ReconciliationService()


async def run_forever(
    interval_seconds: float = 300.0,
    broker: Any = None,
    risk_manager: Any = None,
    stop_event: Any = None,
) -> None:
    """Background loop: periodically reconcile broker state against internal ledger.

    This is the operational wiring for the ReconciliationService. Without
    this loop, the service's reconcile() method exists but nothing calls it,
    meaning broker/internal discrepancies would never be detected automatically.

    Each cycle:
    1. Read the broker's reported account state (balance, equity).
    2. Read the internal risk manager's equity/balance figures.
    3. Record a BrokerSnapshot.
    4. Run reconciliation (Decimal-based comparison with tolerance).
    5. On discrepancy, log at ERROR and leave the record unresolved for
       operator action — the service never auto-resolves financial discrepancies.

    Defensive: any failure in a cycle is logged and the loop continues.
    A reconciliation failure must not crash the trading system.
    """
    import asyncio as _asyncio
    import logging as _logging

    logger = _logging.getLogger(__name__)
    service = reconciliation_service

    while True:
        try:
            if broker is None or risk_manager is None:
                # Try to resolve from app state if not provided directly.
                if broker is None:
                    try:
                        from core.startup_factories import get_state

                        state = get_state()
                        broker = getattr(state, "broker", None)
                    except Exception:
                        broker = None
                if risk_manager is None:
                    try:
                        from core.startup_factories import get_state

                        state = get_state()
                        risk_manager = getattr(state, "risk_manager", None)
                    except Exception:
                        risk_manager = None

            if broker is None or risk_manager is None:
                logger.debug(
                    "Reconciliation: broker or risk_manager unavailable — "
                    "skipping cycle, will retry in %ss", interval_seconds,
                )
                if stop_event is not None:
                    await _asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
                    return
                await _asyncio.sleep(interval_seconds)
                continue

            # 1. Read broker account state
            account_info = None
            try:
                if hasattr(broker, "get_account_info"):
                    if _asyncio.iscoroutinefunction(broker.get_account_info):
                        account_info = await broker.get_account_info()
                    else:
                        account_info = broker.get_account_info()
                elif hasattr(broker, "get_account"):
                    if _asyncio.iscoroutinefunction(broker.get_account):
                        account_info = await broker.get_account()
                    else:
                        account_info = broker.get_account()
            except Exception as exc:
                logger.warning("Reconciliation: broker account read failed: %s", exc)
                if stop_event is not None:
                    await _asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
                    return
                await _asyncio.sleep(interval_seconds)
                continue

            if account_info is None:
                logger.debug("Reconciliation: broker returned no account info — skipping")
                if stop_event is not None:
                    await _asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
                    return
                await _asyncio.sleep(interval_seconds)
                continue

            broker_balance = getattr(account_info, "balance", 0.0)
            broker_equity = getattr(account_info, "equity", 0.0)
            broker_margin = getattr(account_info, "margin_used", 0.0)
            broker_free_margin = getattr(account_info, "margin_available", 0.0)
            account_id = getattr(account_info, "account_id", "unknown")

            # 2. Read internal figures
            internal_equity = getattr(risk_manager, "account_equity", None)
            if internal_equity is None:
                internal_equity = getattr(risk_manager, "current_equity", None)
            if internal_equity is None:
                internal_equity = getattr(risk_manager, "current_balance", 0.0)
            internal_balance = getattr(risk_manager, "current_balance", 0.0)

            # 3. Record broker snapshot
            try:
                snapshot = service.record_broker_snapshot(
                    account_id=str(account_id),
                    broker_name=broker.__class__.__name__,
                    reported_equity=broker_equity,
                    reported_balance=broker_balance,
                    reported_margin_used=broker_margin,
                    reported_free_margin=broker_free_margin,
                )
            except Exception as exc:
                logger.warning("Reconciliation: broker snapshot record failed: %s", exc)
                if stop_event is not None:
                    await _asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
                    return
                await _asyncio.sleep(interval_seconds)
                continue

            # 4. Run reconciliation
            try:
                result = service.reconcile(
                    account_id=str(account_id),
                    broker_name=broker.__class__.__name__,
                    snapshot_id=snapshot["snapshot_id"],
                    internal_equity=internal_equity,
                    internal_balance=internal_balance,
                )
                if result.get("status") == "discrepancy":
                    logger.error(
                        "Reconciliation: DISCREPANCY detected for account=%s "
                        "broker=%s — equity_diff=%s balance_diff=%s "
                        "(reconciliation_id=%s)",
                        account_id,
                        broker.__class__.__name__,
                        result.get("equity_difference"),
                        result.get("balance_difference"),
                        result.get("reconciliation_id"),
                    )
                else:
                    logger.info(
                        "Reconciliation: clean for account=%s broker=%s "
                        "(reconciliation_id=%s)",
                        account_id,
                        broker.__class__.__name__,
                        result.get("reconciliation_id"),
                    )
            except Exception as exc:
                logger.warning("Reconciliation: reconcile call failed: %s", exc)

        except Exception as exc:
            logger.error("Reconciliation: unexpected error in cycle: %s", exc)

        # Wait for next cycle
        if stop_event is not None:
            try:
                await _asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
                return
            except _asyncio.TimeoutError:
                continue
        else:
            await _asyncio.sleep(interval_seconds)
