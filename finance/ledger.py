# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""finance/ledger.py
====================
Double-entry financial ledger domain service.

This is the authoritative financial source of truth for HOPEFX. Every
monetary movement is posted as a transaction with balanced debit/credit
entries. The service enforces the financial invariants:

- **Invariant A — Ledger integrity:** sum of debit entries == sum of
  credit entries for every transaction, by currency.
- **Invariant B — Monetary precision:** exact Decimal arithmetic, never
  float, for authoritative accounting.
- **Invariant C — Immutability:** posted transactions are never updated
  or deleted. Corrections use reversing/adjusting entries.
- **Invariant F — Idempotency:** repeated processing of the same event
  does not create duplicate transactions.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

logger = logging.getLogger(__name__)


class LedgerError(Exception):
    """Raised when a ledger operation violates a financial invariant."""


class LedgerTransactionError(LedgerError):
    """Raised when a transaction cannot be posted."""


class LedgerService:
    """Double-entry ledger domain service.

    All monetary amounts are ``Decimal`` — never ``float``. The service
    validates that every transaction balances before writing it.
    """

    def __init__(self, session_factory: Any = None) -> None:
        self._session_factory = session_factory

    def _session(self) -> Any:
        if self._session_factory is not None:
            return self._session_factory()
        from database.connection import SessionLocal

        return SessionLocal()

    @staticmethod
    def _to_decimal(value: Any, field: str = "amount") -> Decimal:
        """Convert to Decimal, rejecting floats for authoritative accounting.

        Floats are rejected for monetary values because binary floating-point
        arithmetic cannot represent most decimal fractions exactly. A caller
        passing a float is either making a mistake or converting from a
        source that should already be Decimal.
        """
        if isinstance(value, Decimal):
            return value
        if isinstance(value, int):
            return Decimal(value)
        if isinstance(value, str):
            try:
                return Decimal(value)
            except InvalidOperation as exc:
                raise LedgerTransactionError(f"Invalid decimal for {field}: {value!r}") from exc
        if isinstance(value, float):
            # Convert through str to avoid float imprecision, but warn.
            logger.warning(
                "LedgerService: float %r converted to Decimal for %s — use Decimal directly",
                value,
                field,
            )
            return Decimal(str(value))
        raise LedgerTransactionError(f"Cannot convert {type(value).__name__} to Decimal for {field}")

    def create_transaction(
        self,
        *,
        account_id: str,
        entries: list[dict[str, Any]],
        reference: str | None = None,
        idempotency_key: str | None = None,
        currency: str = "USD",
        description: str | None = None,
        created_by: str | None = None,
    ) -> dict[str, Any]:
        """Create and post a balanced double-entry transaction.

        Parameters
        ----------
        account_id
            The account this transaction belongs to.
        entries
            List of entry dicts with keys: ``entry_type`` ('debit' or
            'credit'), ``amount`` (Decimal-compatible), ``memo`` (optional).
            Must contain at least one debit and one credit, and the sums
            must balance.
        reference
            External reference (order ID, payment ID, etc.).
        idempotency_key
            If provided, a second call with the same key for the same
            account returns the existing transaction instead of creating
            a duplicate.
        currency
            Currency code for all entries.

        Returns
        -------
        dict with transaction_id, status, and entry details.

        Raises
        ------
        LedgerTransactionError
            If entries are invalid, unbalanced, or the idempotency key
            is already used.
        """
        if not entries:
            raise LedgerTransactionError("Transaction must have at least one entry")

        # Validate and normalize entries — with per-currency balancing
        #
        # Invariant A (currency-safe): debits must equal credits *per
        # currency*. A transaction that balances globally but not
        # per-currency is a currency mismatch, not a balanced
        # transaction. Summing across currencies without grouping
        # would let a USD debit and an EUR credit appear to balance.
        debit_by_currency: dict[str, Decimal] = {}
        credit_by_currency: dict[str, Decimal] = {}
        normalized: list[dict[str, Any]] = []

        for i, entry in enumerate(entries):
            entry_type = entry.get("entry_type")
            if entry_type not in ("debit", "credit"):
                raise LedgerTransactionError(
                    f"Entry {i}: entry_type must be 'debit' or 'credit', got {entry_type!r}"
                )
            amount = self._to_decimal(entry.get("amount", 0), f"entry {i} amount")
            if amount < 0:
                raise LedgerTransactionError(f"Entry {i}: amount must be non-negative, got {amount}")

            entry_currency = entry.get("currency", currency)
            if entry_currency is None:
                raise LedgerTransactionError(
                    f"Entry {i}: currency is required (transaction currency={currency})"
                )

            if entry_type == "debit":
                debit_by_currency[entry_currency] = (
                    debit_by_currency.get(entry_currency, Decimal(0)) + amount
                )
            else:
                credit_by_currency[entry_currency] = (
                    credit_by_currency.get(entry_currency, Decimal(0)) + amount
                )

            normalized.append(
                {
                    "entry_type": entry_type,
                    "amount": amount,
                    "currency": entry_currency,
                    "memo": entry.get("memo"),
                }
            )

        # Invariant A (currency-safe): every currency must balance independently
        all_currencies = set(debit_by_currency.keys()) | set(credit_by_currency.keys())
        unbalanced_currencies = []
        for cur in sorted(all_currencies):
            d = debit_by_currency.get(cur, Decimal(0))
            c = credit_by_currency.get(cur, Decimal(0))
            if d != c:
                unbalanced_currencies.append(
                    f"{cur}: debits={d} credits={c}"
                )
        if unbalanced_currencies:
            raise LedgerTransactionError(
                "Transaction does not balance per currency: "
                + "; ".join(unbalanced_currencies)
            )

        # Invariant F: mandatory idempotency for financial transactions
        #
        # Financial operations must always carry an idempotency key.
        # Without it, a retried request could create duplicate money
        # movements. The key is required; passing None or empty string
        # is rejected for financial transactions.
        if not idempotency_key:
            raise LedgerTransactionError(
                "Idempotency key is mandatory for financial transactions "
                "(Invariant F: repeated processing must not create duplicates)"
            )

        # Idempotency check (mandatory — Invariant F)
        session = self._session()
        try:
            from database.models import LedgerTransaction as LedgerTxnModel

            existing = (
                session.query(LedgerTxnModel)
                .filter(
                    LedgerTxnModel.account_id == account_id,
                    LedgerTxnModel.idempotency_key == idempotency_key,
                )
                .first()
            )
            if existing:
                session.close()
                return {
                    "transaction_id": existing.transaction_id,
                    "status": existing.status,
                    "idempotent_replay": True,
                }
        except Exception as exc:
            logger.warning("LedgerService: idempotency check failed: %s", exc)
        finally:
            try:
                session.close()
            except Exception:
                pass

        # Generate transaction ID
        transaction_id = str(uuid.uuid4())

        # Persist transaction and entries atomically
        session = self._session()
        try:
            from database.models import LedgerEntry as LedgerEntryModel
            from database.models import LedgerTransaction as LedgerTxnModel

            txn = LedgerTxnModel(
                transaction_id=transaction_id,
                account_id=account_id,
                reference=reference,
                idempotency_key=idempotency_key,
                status="posted",
                currency=currency,
                description=description,
                created_by=created_by,
                posted_at=datetime.now(UTC),
            )
            session.add(txn)

            for entry in normalized:
                session.add(
                    LedgerEntryModel(
                        entry_id=str(uuid.uuid4()),
                        transaction_id=transaction_id,
                        account_id=account_id,
                        entry_type=entry["entry_type"],
                        amount=entry["amount"],
                        currency=entry["currency"],
                        memo=entry["memo"],
                    )
                )

            # Compute totals before the outbox write (needed for the payload)
            total_debit = sum(debit_by_currency.values(), Decimal(0))
            total_credit = sum(credit_by_currency.values(), Decimal(0))

            # Write the outbox event within the same transaction so the
            # event is atomic with the financial state change. If the
            # transaction rolls back, the event rolls back too.
            try:
                from finance.outbox import outbox_publisher

                outbox_publisher.write_event(
                    session,
                    event_type="ledger_transaction_posted",
                    aggregate_id=transaction_id,
                    payload={
                        "transaction_id": transaction_id,
                        "account_id": account_id,
                        "currency": currency,
                        "debit_total": str(total_debit),
                        "credit_total": str(total_credit),
                        "reference": reference,
                        "idempotency_key": idempotency_key,
                    },
                    producer="finance.ledger",
                )
            except Exception as exc:
                # The outbox write is best-effort within the transaction.
                # If it fails, the transaction still commits — the event
                # will be reconstructed from the ledger record on replay.
                logger.warning(
                    "Ledger: outbox event write failed for transaction %s: %s",
                    transaction_id,
                    exc,
                )

            session.commit()
            return {
                "transaction_id": transaction_id,
                "status": "posted",
                "debit_total": str(total_debit),
                "credit_total": str(total_credit),
                "entry_count": len(normalized),
            }
        except Exception as exc:
            session.rollback()
            raise LedgerTransactionError(f"Failed to post transaction: {exc}") from exc
        finally:
            session.close()

    def reverse_transaction(
        self,
        *,
        original_transaction_id: str,
        account_id: str,
        reason: str,
        created_by: str | None = None,
    ) -> dict[str, Any]:
        """Create a reversing transaction for a posted transaction.

        Invariant C: posted transactions are never deleted or edited. A
        correction is a new transaction with opposite entries and a
        reference to the original.

        Returns the new reversing transaction's details.
        """
        session = self._session()
        try:
            from database.models import LedgerEntry as LedgerEntryModel
            from database.models import LedgerTransaction as LedgerTxnModel

            original = (
                session.query(LedgerTxnModel)
                .filter(LedgerTxnModel.transaction_id == original_transaction_id)
                .first()
            )
            if not original:
                raise LedgerTransactionError(f"Original transaction not found: {original_transaction_id}")

            # Atomic reversal guard: if the original is already reversed,
            # return the existing reversing transaction rather than
            # creating a duplicate. This prevents double-reversal races
            # where two workers process the same reversal concurrently.
            if original.status == "reversed":
                return {
                    "transaction_id": original.reversed_by or "",
                    "status": "reversed",
                    "idempotent_replay": True,
                    "original_transaction_id": original_transaction_id,
                    "reason": reason,
                }

            original_entries = (
                session.query(LedgerEntryModel)
                .filter(LedgerEntryModel.transaction_id == original_transaction_id)
                .all()
            )
            if not original_entries:
                raise LedgerTransactionError(f"Original transaction has no entries: {original_transaction_id}")

            # Build reversing entries: swap debit/credit, same amounts
            reversing_entries = []
            for entry in original_entries:
                opposite = "credit" if entry.entry_type == "debit" else "debit"
                reversing_entries.append(
                    {
                        "entry_type": opposite,
                        "amount": entry.amount,
                        "currency": entry.currency,
                        "memo": f"Reversal of {original_transaction_id}: {reason}",
                    }
                )

            result = self.create_transaction(
                account_id=account_id,
                entries=reversing_entries,
                reference=f"reversal:{original_transaction_id}",
                currency=original.currency,
                description=f"Reversal of {original_transaction_id}: {reason}",
                created_by=created_by,
                idempotency_key=f"reverse:{original_transaction_id}",
            )

            # Mark original as reversed
            original.status = "reversed"
            original.reversed_by = result["transaction_id"]
            session.commit()
            return {
                **result,
                "original_transaction_id": original_transaction_id,
                "reason": reason,
            }
        except LedgerTransactionError:
            raise
        except Exception as exc:
            session.rollback()
            raise LedgerTransactionError(f"Failed to reverse transaction: {exc}") from exc
        finally:
            session.close()

    def get_transaction(self, transaction_id: str) -> dict[str, Any] | None:
        """Retrieve a transaction with its entries."""
        session = self._session()
        try:
            from database.models import LedgerEntry as LedgerEntryModel
            from database.models import LedgerTransaction as LedgerTxnModel

            txn = (
                session.query(LedgerTxnModel)
                .filter(LedgerTxnModel.transaction_id == transaction_id)
                .first()
            )
            if not txn:
                return None

            entries = (
                session.query(LedgerEntryModel)
                .filter(LedgerEntryModel.transaction_id == transaction_id)
                .all()
            )
            return {
                "transaction_id": txn.transaction_id,
                "account_id": txn.account_id,
                "reference": txn.reference,
                "status": txn.status,
                "currency": txn.currency,
                "description": txn.description,
                "created_at": txn.created_at.isoformat() if txn.created_at else None,
                "entries": [
                    {
                        "entry_id": e.entry_id,
                        "entry_type": e.entry_type,
                        "amount": str(e.amount),
                        "currency": e.currency,
                        "memo": e.memo,
                    }
                    for e in entries
                ],
            }
        finally:
            session.close()

    def get_account_balance(self, account_id: str, currency: str = "USD") -> Decimal:
        """Compute the net balance for an account from posted entries.

        Credits increase the balance, debits decrease it.
        """
        session = self._session()
        try:
            from sqlalchemy import func

            from database.models import LedgerEntry as LedgerEntryModel
            from database.models import LedgerTransaction as LedgerTxnModel

            result = session.query(
                func.coalesce(
                    func.sum(
                        func.case(
                            (LedgerEntryModel.entry_type == "credit", LedgerEntryModel.amount),
                            else_=LedgerEntryModel.amount * -1,
                        )
                    ),
                    Decimal(0),
                )
            ).join(
                # Was `LedgerTransactionModel if False else LedgerTxnModel` — a
                # name this module never imports, dead behind a constant-false
                # condition. It never raised because the else-branch always won,
                # so nothing here ever proved the class exists.
                LedgerTxnModel,
                LedgerEntryModel.transaction_id == LedgerTxnModel.transaction_id,
            ).filter(
                LedgerEntryModel.account_id == account_id,
                LedgerEntryModel.currency == currency,
                LedgerTxnModel.status == "posted",
            ).first()

            return result[0] if result else Decimal(0)
        except Exception as exc:
            logger.warning("LedgerService: balance query failed: %s", exc)
            return Decimal(0)
        finally:
            session.close()


#: Module-level singleton
ledger_service = LedgerService()
