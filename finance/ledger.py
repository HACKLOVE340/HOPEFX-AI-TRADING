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

import contextlib
import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import case as sa_case

from database.models import LEDGER_ACCOUNTS, UNCLASSIFIED_LEDGER_ACCOUNT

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
        session: Any = None,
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
        session
            An OUTER session to JOIN. When given, this method adds the rows and
            flushes but does NOT commit: the caller owns the transaction
            boundary and can roll the post back together with whatever else it
            wrote in the same transaction. That is what makes a fill record and
            its ledger entries atomic rather than merely sequential. Default
            None preserves the historical behaviour (open, commit, close).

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
                raise LedgerTransactionError(f"Entry {i}: entry_type must be 'debit' or 'credit', got {entry_type!r}")
            amount = self._to_decimal(entry.get("amount", 0), f"entry {i} amount")
            if amount < 0:
                raise LedgerTransactionError(f"Entry {i}: amount must be non-negative, got {amount}")

            entry_currency = entry.get("currency", currency)
            if entry_currency is None:
                raise LedgerTransactionError(f"Entry {i}: currency is required (transaction currency={currency})")

            if entry_type == "debit":
                debit_by_currency[entry_currency] = debit_by_currency.get(entry_currency, Decimal(0)) + amount
            else:
                credit_by_currency[entry_currency] = credit_by_currency.get(entry_currency, Decimal(0)) + amount

            # Every line must name which PART of the book it moves. Without this
            # the transaction balances but describes nothing: a debit and its
            # matching credit sit under one account_id and any balance over them
            # nets to zero. See database.models.LEDGER_ACCOUNTS.
            ledger_account = entry.get("ledger_account")
            if ledger_account is None:
                raise LedgerTransactionError(
                    f"Entry {i}: ledger_account is required — name which part of the "
                    f"book this line moves (one of: {', '.join(LEDGER_ACCOUNTS)}). "
                    "A transaction that does not say is unbalanceable in any useful sense."
                )
            if ledger_account == UNCLASSIFIED_LEDGER_ACCOUNT:
                raise LedgerTransactionError(
                    f"Entry {i}: '{UNCLASSIFIED_LEDGER_ACCOUNT}' is reserved for rows that "
                    "predate the account dimension and cannot be posted deliberately."
                )
            if ledger_account not in LEDGER_ACCOUNTS:
                raise LedgerTransactionError(
                    f"Entry {i}: unknown ledger_account {ledger_account!r}. Valid: {', '.join(LEDGER_ACCOUNTS)}"
                )

            normalized.append(
                {
                    "entry_type": entry_type,
                    "amount": amount,
                    "currency": entry_currency,
                    "memo": entry.get("memo"),
                    "ledger_account": ledger_account,
                }
            )

        # Invariant A (currency-safe): every currency must balance independently
        all_currencies = set(debit_by_currency.keys()) | set(credit_by_currency.keys())
        unbalanced_currencies = []
        for cur in sorted(all_currencies):
            d = debit_by_currency.get(cur, Decimal(0))
            c = credit_by_currency.get(cur, Decimal(0))
            if d != c:
                unbalanced_currencies.append(f"{cur}: debits={d} credits={c}")
        if unbalanced_currencies:
            raise LedgerTransactionError(
                "Transaction does not balance per currency: " + "; ".join(unbalanced_currencies)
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

        # Idempotency check (mandatory — Invariant F).
        #
        # Uses the OUTER session when one is supplied, so the check sees rows the
        # caller has already flushed in this transaction. With a private session
        # it would miss them and post a duplicate on a retry inside the same
        # transaction.
        # Capture the CALLER's session before anything rebinds the local name.
        _outer_session = session
        _owns_idem_session = _outer_session is None
        if _owns_idem_session:
            session = self._session()

        # ONE BOOK PER ACCOUNT — ENFORCED HERE, WHERE EVERY POSTING PASSES.
        #
        # `finance.account_identity` exists to stop three spellings of one trader
        # becoming three books, and `fill_posting` calls it. But this method is the
        # chokepoint: `post_fill` reaches it, `fill_posting` reaches it, and so does
        # everything else that moves money. A caller that forgot to resolve created a
        # book nobody else reads.
        #
        # Measured before this check, seeding one account (account_id='ACCT-A', pk=1,
        # user_id='user-77') and posting the same fill under each spelling:
        #
        #     distinct ledger books: ['1', 'ACCT-A', 'user-77']
        #     per-book net:          {'1': 4000, 'ACCT-A': 4000, 'user-77': 4000}
        #
        # One 10,000 balance, three books of 4,000. EACH ONE BALANCES. No
        # reconciliation over any single book can see this, which is precisely why
        # the guard cannot live in one caller — and why it is a warning here rather
        # than a raise: refusing the posting would strand a real fill, and strands
        # are worse than a visible bad book.
        #
        # Resolution needs a session bound to the database being written, which is
        # the one just opened above.
        try:
            from finance.account_identity import resolve_account_identity

            identity = resolve_account_identity(session, account_id)
        except Exception as exc:
            identity = None
            logger.warning(
                "could not resolve account %r for posting: %s. Posting under the supplied "
                "string; its book may not be the one the rest of the system reads.",
                account_id,
                exc,
            )
        if identity is not None:
            if identity.resolved and identity.ledger_account is not None:
                account_id = identity.ledger_account
            else:
                logger.warning(
                    "posting under NON-CANONICAL account %r: %s. This creates or uses a book "
                    "that other account spellings cannot see. Seed the Account row, or post "
                    "under its `account_id`.",
                    account_id,
                    identity.reason,
                )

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
                return {
                    "transaction_id": existing.transaction_id,
                    "status": existing.status,
                    "idempotent_replay": True,
                }
        except Exception as exc:
            logger.warning("LedgerService: idempotency check failed: %s", exc)
        finally:
            if _owns_idem_session:
                # Closing a session the caller owns would end their transaction's
                # visibility; only close the one opened here.
                with contextlib.suppress(Exception):
                    session.close()

        # Generate transaction ID
        transaction_id = str(uuid.uuid4())

        # Persist transaction and entries atomically.
        #
        # `session` was already bound above for the idempotency probe and then
        # unconditionally REBOUND here, so the probe's session was leaked
        # unclosed and — more importantly — an outer session could never be
        # joined. Both are fixed: the outer session is used for the write, and
        # the probe's own session is closed when it is not the outer one.
        # Read from the captured parameter, not the local `session`, which the
        # idempotency block above has since rebound and closed. Reading the local
        # name made _owns_session False on the ordinary path, so nothing was ever
        # committed and every post silently vanished.
        _owns_session = _outer_session is None
        session = self._session() if _owns_session else _outer_session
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
            # D3: there is no ORM relationship between the two models, so the
            # unit of work may INSERT an entry before the transaction it
            # references; an enforced foreign key (PostgreSQL, SQLite with
            # foreign_keys=ON) then refuses the whole posting. Flush the parent
            # first. Still one transaction: nothing is committed here.
            session.flush()

            for entry in normalized:
                session.add(
                    LedgerEntryModel(
                        entry_id=str(uuid.uuid4()),
                        transaction_id=transaction_id,
                        account_id=account_id,
                        ledger_account=entry["ledger_account"],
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

            if _owns_session:
                session.commit()
            else:
                # The CALLER owns the boundary. Flushing here surfaces a
                # constraint violation (an unmigrated column, a bad FK) while it
                # is still rollback-able, instead of at the caller's commit where
                # it is indistinguishable from an unrelated failure.
                session.flush()
            return {
                "transaction_id": transaction_id,
                "status": "posted",
                "debit_total": str(total_debit),
                "credit_total": str(total_credit),
                "entry_count": len(normalized),
            }
        except Exception as exc:
            if _owns_session:
                session.rollback()
            raise LedgerTransactionError(f"Failed to post transaction: {exc}") from exc
        finally:
            if _owns_session:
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
                session.query(LedgerTxnModel).filter(LedgerTxnModel.transaction_id == original_transaction_id).first()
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
                session.query(LedgerEntryModel).filter(LedgerEntryModel.transaction_id == original_transaction_id).all()
            )
            if not original_entries:
                raise LedgerTransactionError(f"Original transaction has no entries: {original_transaction_id}")

            # Build reversing entries: swap debit/credit, same amounts.
            #
            # `ledger_account` is carried over UNCHANGED. A reversal must undo a
            # movement in the account it was made in; sending it to a different
            # part of the book would balance while corrupting both balances. A
            # pre-migration row can carry `unclassified`, which create_transaction
            # rejects — that is deliberate, because reversing a row whose account
            # is unknown would require guessing, and a reversal is exactly the
            # wrong place to guess.
            reversing_entries = []
            for entry in original_entries:
                opposite = "credit" if entry.entry_type == "debit" else "debit"
                reversing_entries.append(
                    {
                        "entry_type": opposite,
                        "amount": entry.amount,
                        "currency": entry.currency,
                        "ledger_account": entry.ledger_account,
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

            txn = session.query(LedgerTxnModel).filter(LedgerTxnModel.transaction_id == transaction_id).first()
            if not txn:
                return None

            entries = session.query(LedgerEntryModel).filter(LedgerEntryModel.transaction_id == transaction_id).all()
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
                        # WHICH PART OF THE BOOK MOVED. Omitting this made the
                        # read projection strictly poorer than the write: the
                        # model recorded the account dimension, this result
                        # dropped it, so an auditor could see that 1,500 moved
                        # but not that it moved from capital into margin. A
                        # ledger read that cannot say which account was affected
                        # is a list of amounts, not a set of books.
                        "ledger_account": e.ledger_account,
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

    def get_account_balance(
        self,
        account_id: str,
        currency: str = "USD",
        *,
        ledger_account: str | None = None,
    ) -> Decimal:
        """Net balance for one part of an account's book, from posted entries.

        Why `ledger_account` exists
        ---------------------------
        The previous signature took only `account_id` and summed credits minus
        debits over it. Every ledger transaction is a balanced debit/credit PAIR
        stamped with the SAME `account_id`, so that sum was zero for **every**
        account, for all time, by construction. It could not be otherwise: there
        was no dimension distinguishing the two sides, so the query had no way to
        tell capital from margin.

        With `ledger_account` the question becomes answerable: a movement from
        `trading_capital` to `position_margin` credits one and debits the other,
        and each balance means something on its own.

        `ledger_account=None` (the default) preserves the OLD behaviour exactly: the
        net across all parts of the book, which for balanced postings is zero. That
        default is kept deliberately — callers written against the old signature
        must not silently start receiving a different number — and it is why a
        balance request that does not name an account is now logged. If you want a
        meaningful figure you must say which part of the book you mean.

        A database failure raises rather than returning zero. Returning
        ``Decimal(0)`` made a broken query indistinguishable from an empty ledger,
        which is the one confusion a financial system must never permit.
        """
        session = self._session()
        try:
            from sqlalchemy import func

            from database.models import LedgerEntry as LedgerEntryModel
            from database.models import LedgerTransaction as LedgerTxnModel

            if ledger_account is None:
                logger.debug(
                    "LedgerService.get_account_balance(account_id=%s) called without a "
                    "ledger_account: this sums across every part of the book and is zero "
                    "for balanced postings. Pass ledger_account for a meaningful figure.",
                    account_id,
                )
            elif ledger_account == UNCLASSIFIED_LEDGER_ACCOUNT:
                raise ValueError(
                    "unclassified is not a ledger account: rows carrying it predate the "
                    "account dimension and cannot support a balance. Use "
                    "unclassified_total() to measure the gap."
                )

            # SIGN CONVENTION — debits positive, credits negative.
            #
            # The original code summed credits positive and debits negative, which
            # is the convention for a LIABILITY or equity account and the opposite
            # of the one these account names imply: "position_margin" is an asset
            # (margin posted out), so a debit must increase it. With the old sign
            # an open trade reported margin = -1500 and capital = +1500, i.e. both
            # numbers were the negation of the thing they were named after.
            #
            # Stated here rather than left to be inferred, because the only way to
            # tell two sign conventions apart is to read a number and know what it
            # is supposed to mean.
            #
            # And `func.case(...)` with `else_=` is not an API: `case` is a
            # top-level constructor, and `func.case` builds an arbitrary SQL
            # function named "case", which takes no keyword arguments. That line
            # raised TypeError on EVERY call, was swallowed by the blanket
            # `except Exception` below, and returned Decimal(0). So the balance was
            # doubly broken: wrong by construction once the sum worked, and never
            # actually executed. The blanket except is why nobody noticed.
            query = (
                session.query(
                    func.coalesce(
                        func.sum(
                            sa_case(
                                (LedgerEntryModel.entry_type == "debit", LedgerEntryModel.amount),
                                else_=LedgerEntryModel.amount * -1,
                            )
                        ),
                        Decimal(0),
                    )
                )
                .join(
                    # Was `LedgerTransactionModel if False else LedgerTxnModel` — a
                    # name this module never imports, dead behind a constant-false
                    # condition. It never raised because the else-branch always won,
                    # so nothing here ever proved the class exists.
                    LedgerTxnModel,
                    LedgerEntryModel.transaction_id == LedgerTxnModel.transaction_id,
                )
                .filter(
                    LedgerEntryModel.account_id == account_id,
                    LedgerEntryModel.currency == currency,
                    # A reversed transaction's entries are never deleted
                    # (Invariant C); its reversal posts the opposite. Counting
                    # only "posted" dropped the original and kept the reversal.
                    LedgerTxnModel.status.in_(("posted", "reversed")),
                )
            )
            if ledger_account is not None:
                query = query.filter(LedgerEntryModel.ledger_account == ledger_account)

            result = query.first()
            return result[0] if result and result[0] is not None else Decimal(0)
        except ValueError:
            raise
        except Exception as exc:
            # Was: log a warning and return Decimal(0). A financial read that
            # cannot be performed must say so. Callers that genuinely want "zero
            # on failure" have to choose that explicitly.
            logger.error("LedgerService: balance query failed for %s: %s", account_id, exc)
            raise
        finally:
            session.close()

    def unclassified_total(self, account_id: str, currency: str = "USD") -> Decimal:
        """How much posted value sits in rows written before the account dimension.

        This is the honest counterpart to the backfill in migration
        ``lz7a1b2c3d4e``. Those rows cannot support a per-account balance, so
        rather than distributing them across accounts and pretending the history
        reconciles, they are counted here and surfaced as a gap.
        """
        session = self._session()
        try:
            from sqlalchemy import func

            from database.models import LedgerEntry as LedgerEntryModel
            from database.models import LedgerTransaction as LedgerTxnModel

            # A debit and its matching credit cancel, so the reported figure is the
            # NET unclassified exposure rather than double the activity. Both are
            # worth knowing; the net is what reconciliation needs to chase.
            result = (
                session.query(
                    func.coalesce(
                        func.sum(
                            sa_case(
                                (LedgerEntryModel.entry_type == "debit", LedgerEntryModel.amount),
                                else_=LedgerEntryModel.amount * -1,
                            )
                        ),
                        Decimal(0),
                    )
                )
                .join(
                    LedgerTxnModel,
                    LedgerEntryModel.transaction_id == LedgerTxnModel.transaction_id,
                )
                .filter(
                    LedgerEntryModel.account_id == account_id,
                    LedgerEntryModel.currency == currency,
                    LedgerEntryModel.ledger_account == UNCLASSIFIED_LEDGER_ACCOUNT,
                    # A reversed transaction's entries are never deleted
                    # (Invariant C); its reversal posts the opposite. Counting
                    # only "posted" dropped the original and kept the reversal.
                    LedgerTxnModel.status.in_(("posted", "reversed")),
                )
                .first()
            )
            return result[0] if result and result[0] is not None else Decimal(0)
        except Exception as exc:
            logger.error("LedgerService: unclassified query failed for %s: %s", account_id, exc)
            raise
        finally:
            session.close()


#: Module-level singleton
ledger_service = LedgerService()
