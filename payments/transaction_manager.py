# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Transaction Manager Module

Handles complete transaction lifecycle including recording, validation,
status tracking, reversal, and reporting.
"""

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
from decimal import Decimal
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class TransactionType(Enum):
    """Transaction types"""

    DEPOSIT = "deposit"
    WITHDRAWAL = "withdrawal"
    PAYMENT = "payment"
    COMMISSION = "commission"
    TRANSFER = "transfer"
    REFUND = "refund"


class TransactionStatus(Enum):
    """Transaction status"""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REVERSED = "reversed"


#: Which status may follow which. Modelled on
#: `core/ai_contracts.py::_ALLOWED_TRANSITIONS`, which this audit identified as
#: the right shape for exactly this problem.
#:
#: `update_transaction_status` used to assign any status over any status.
#: `cancel` and `reverse` each guarded their own entry condition, but `complete`
#: and `fail` did not — so a REVERSED transaction could be completed again, and
#: then reversed again. Measured: one 100.00 deposit produced 200.00 of
#: reversals through the module's own public API, with no tampering and no race.
#:
#: COMPLETED's only exit is REVERSED, and REVERSED, FAILED and CANCELLED are
#: terminal. Settled money does not go backwards.
_ALLOWED_TRANSITIONS: dict[TransactionStatus, frozenset[TransactionStatus]] = {
    TransactionStatus.PENDING: frozenset(
        {
            TransactionStatus.PROCESSING,
            TransactionStatus.COMPLETED,
            TransactionStatus.FAILED,
            TransactionStatus.CANCELLED,
        }
    ),
    TransactionStatus.PROCESSING: frozenset({TransactionStatus.COMPLETED, TransactionStatus.FAILED}),
    TransactionStatus.COMPLETED: frozenset({TransactionStatus.REVERSED}),
    TransactionStatus.FAILED: frozenset(),
    TransactionStatus.CANCELLED: frozenset(),
    TransactionStatus.REVERSED: frozenset(),
}


@dataclass
class Transaction:
    """Transaction record"""

    transaction_id: str
    user_id: str
    wallet_id: str
    type: TransactionType
    amount: Decimal
    currency: str
    method: str
    wallet_type: str  # subscription or commission
    status: TransactionStatus = TransactionStatus.PENDING
    reference: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    completed_at: datetime | None = None
    failed_reason: str | None = None

    def to_dict(self) -> dict:
        """Convert to dictionary"""
        return {
            "transaction_id": self.transaction_id,
            "user_id": self.user_id,
            "wallet_id": self.wallet_id,
            "type": self.type.value,
            "amount": float(self.amount),
            "currency": self.currency,
            "method": self.method,
            "wallet_type": self.wallet_type,
            "status": self.status.value,
            "reference": self.reference,
            "metadata": self.metadata,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "failed_reason": self.failed_reason,
        }


class TransactionManager:
    """Manages transaction lifecycle and tracking"""

    def __init__(self):
        self.transactions: dict[str, Transaction] = {}
        self.user_transactions: dict[str, list[str]] = {}  # user_id -> [transaction_ids]

    def record_transaction(
        self,
        user_id: str,
        wallet_id: str,
        transaction_type: TransactionType,
        amount: Decimal,
        currency: str,
        method: str,
        wallet_type: str,
        reference: str | None = None,
        metadata: dict | None = None,
    ) -> Transaction:
        """
        Record a new transaction

        Args:
            user_id: User ID
            wallet_id: Wallet ID
            type: Transaction type
            amount: Transaction amount
            currency: Currency code
            method: Payment method
            wallet_type: Wallet type (subscription or commission)
            reference: External reference
            metadata: Additional metadata

        Returns:
            Transaction object
        """
        try:
            # Validate amount
            if amount <= 0:
                raise ValueError("Amount must be positive")

            # Generate transaction ID
            transaction_id = f"TXN-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"

            # Create transaction
            transaction = Transaction(
                transaction_id=transaction_id,
                user_id=user_id,
                wallet_id=wallet_id,
                type=transaction_type,
                amount=amount,
                currency=currency,
                method=method,
                wallet_type=wallet_type,
                reference=reference,
                metadata=metadata or {},
            )

            # Store transaction
            self.transactions[transaction_id] = transaction

            # Add to user transactions
            if user_id not in self.user_transactions:
                self.user_transactions[user_id] = []
            self.user_transactions[user_id].append(transaction_id)

            logger.info("Transaction recorded: %s for user %s", transaction_id, user_id)

            return transaction

        except Exception as e:
            logger.error("Error recording transaction: %s", e)

            raise

    def update_transaction_status(
        self,
        transaction_id: str,
        status: TransactionStatus,
        failed_reason: str | None = None,
    ) -> bool:
        """
        Update transaction status

        Args:
            transaction_id: Transaction ID
            status: New status
            failed_reason: Reason if failed

        Returns:
            Success boolean
        """
        try:
            transaction = self.transactions.get(transaction_id)
            if not transaction:
                logger.error("Transaction not found: %s", transaction_id)

                return False

            current = transaction.status
            # Re-asserting the same status is a no-op, not an illegal move: an
            # idempotent retry of a webhook must not read as tampering.
            if status is not current and status not in _ALLOWED_TRANSITIONS.get(current, frozenset()):
                logger.error(
                    "Refused illegal transaction transition %s -> %s for %s",
                    current.value,
                    status.value,
                    transaction_id,
                )

                return False

            transaction.status = status
            transaction.updated_at = datetime.now(UTC)

            if status == TransactionStatus.COMPLETED:
                transaction.completed_at = datetime.now(UTC)
            elif status == TransactionStatus.FAILED:
                transaction.failed_reason = failed_reason

            logger.info("Transaction %s status updated to %s", transaction_id, status.value)

            return True

        except Exception as e:
            logger.error("Error updating transaction status: %s", e)

            return False

    def complete_transaction(self, transaction_id: str) -> bool:
        """Mark transaction as completed"""
        return self.update_transaction_status(transaction_id, TransactionStatus.COMPLETED)

    def fail_transaction(self, transaction_id: str, reason: str) -> bool:
        """Mark transaction as failed"""
        return self.update_transaction_status(transaction_id, TransactionStatus.FAILED, reason)

    def cancel_transaction(self, transaction_id: str) -> bool:
        """Cancel a pending transaction"""
        transaction = self.transactions.get(transaction_id)
        if not transaction:
            return False

        if transaction.status != TransactionStatus.PENDING:
            logger.error("Cannot cancel non-pending transaction: %s", transaction_id)

            return False

        return self.update_transaction_status(transaction_id, TransactionStatus.CANCELLED)

    def reverse_transaction(self, transaction_id: str, reason: str) -> Transaction | None:
        """
        Reverse a completed transaction

        Creates a new reversal transaction and marks the original as reversed.

        Args:
            transaction_id: Original transaction ID
            reason: Reversal reason

        Returns:
            Reversal transaction or None
        """
        try:
            original = self.transactions.get(transaction_id)
            if not original:
                logger.error("Transaction not found for reversal: %s", transaction_id)

                return None

            if original.status != TransactionStatus.COMPLETED:
                logger.error("Can only reverse completed transactions: %s", transaction_id)

                return None

            # Create reversal transaction (opposite type)
            reversal_type = TransactionType.REFUND
            if original.type == TransactionType.DEPOSIT:
                reversal_type = TransactionType.WITHDRAWAL
            elif original.type == TransactionType.WITHDRAWAL:
                reversal_type = TransactionType.DEPOSIT

            reversal = self.record_transaction(
                user_id=original.user_id,
                wallet_id=original.wallet_id,
                transaction_type=reversal_type,
                amount=original.amount,
                currency=original.currency,
                method=original.method,
                wallet_type=original.wallet_type,
                reference=f"REVERSAL-{transaction_id}",
                metadata={
                    "original_transaction": transaction_id,
                    "reversal_reason": reason,
                    "reversed_at": datetime.now(UTC).isoformat(),
                },
            )

            # Through the transition table, not around it: an assignment here
            # would be a second way to change a status, and the first one is
            # what had to be fixed.
            if not self.update_transaction_status(transaction_id, TransactionStatus.REVERSED):
                logger.error("Refused to mark %s reversed", transaction_id)

                return None
            original.metadata["reversed_by"] = reversal.transaction_id
            original.metadata["reversal_reason"] = reason

            logger.info("Transaction %s reversed with %s", transaction_id, reversal.transaction_id)

            return reversal

        except Exception as e:
            logger.error("Error reversing transaction: %s", e)

            return None

    def get_transaction(self, transaction_id: str) -> Transaction | None:
        """Get transaction by ID"""
        return self.transactions.get(transaction_id)

    def get_user_transactions(
        self,
        user_id: str,
        transaction_type: TransactionType | None = None,
        status: TransactionStatus | None = None,
        limit: int = 100,
    ) -> list[Transaction]:
        """
        Get user's transactions

        Args:
            user_id: User ID
            type: Filter by type
            status: Filter by status
            limit: Maximum results

        Returns:
            List of transactions
        """
        transaction_ids = self.user_transactions.get(user_id, [])
        transactions = [self.transactions[tid] for tid in transaction_ids if tid in self.transactions]

        # Apply filters
        if transaction_type:
            transactions = [t for t in transactions if t.type == transaction_type]
        if status:
            transactions = [t for t in transactions if t.status == status]

        # Sort by created_at descending
        transactions.sort(key=lambda t: t.created_at, reverse=True)

        return transactions[:limit]

    def generate_statement(
        self,
        user_id: str,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> dict:
        """
        Generate transaction statement

        Args:
            user_id: User ID
            start_date: Start date (default: 30 days ago)
            end_date: End date (default: now)

        Returns:
            Statement dictionary
        """
        if not start_date:
            start_date = datetime.now(UTC) - timedelta(days=30)
        if not end_date:
            end_date = datetime.now(UTC)

        # Get all transactions in date range
        all_transactions = self.get_user_transactions(user_id, limit=10000)
        transactions = [t for t in all_transactions if start_date <= t.created_at <= end_date]

        # Calculate totals
        total_deposits = sum(
            t.amount
            for t in transactions
            if t.type == TransactionType.DEPOSIT and t.status == TransactionStatus.COMPLETED
        )
        total_withdrawals = sum(
            t.amount
            for t in transactions
            if t.type == TransactionType.WITHDRAWAL and t.status == TransactionStatus.COMPLETED
        )
        total_payments = sum(
            t.amount
            for t in transactions
            if t.type == TransactionType.PAYMENT and t.status == TransactionStatus.COMPLETED
        )
        total_commissions = sum(
            t.amount
            for t in transactions
            if t.type == TransactionType.COMMISSION and t.status == TransactionStatus.COMPLETED
        )

        return {
            "user_id": user_id,
            "period": {"start": start_date.isoformat(), "end": end_date.isoformat()},
            "summary": {
                "total_deposits": float(total_deposits),
                "total_withdrawals": float(total_withdrawals),
                "total_payments": float(total_payments),
                "total_commissions": float(total_commissions),
                "net_flow": float(total_deposits - total_withdrawals),
            },
            "transaction_count": len(transactions),
            "transactions": [t.to_dict() for t in transactions],
        }

    def get_statistics(self) -> dict:
        """Get overall transaction statistics"""
        total_transactions = len(self.transactions)

        if total_transactions == 0:
            return {
                "total_transactions": 0,
                "by_status": {},
                "by_type": {},
                "total_volume": 0.0,
            }

        by_status: dict[str, int] = {}
        by_type: dict[str, int] = {}
        total_volume = Decimal(0)

        for txn in self.transactions.values():
            # Count by status
            status_key = txn.status.value
            by_status[status_key] = by_status.get(status_key, 0) + 1

            # Count by type
            type_key = txn.type.value
            by_type[type_key] = by_type.get(type_key, 0) + 1

            # Sum volume (completed only)
            if txn.status == TransactionStatus.COMPLETED:
                total_volume += txn.amount

        return {
            "total_transactions": total_transactions,
            "by_status": by_status,
            "by_type": by_type,
            "total_volume": float(total_volume),
            "success_rate": by_status.get("completed", 0) / total_transactions if total_transactions > 0 else 0,
        }


# Global transaction manager instance
transaction_manager = TransactionManager()
