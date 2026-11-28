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

import math
import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)


class ReconciliationError(Exception):
    """Raised when a reconciliation operation fails."""


class _JournalUnmeasured(Exception):
    """Internal: one signal of the unresolved-fill scan could not be measured.

    Not raised out of `find_unresolved_fills` — that method reports it in its
    per-signal outcome so the other signals are still returned. It exists so the
    journal branch can bail out of its own block without a bare `raise`, which
    would abort a scan whose other half succeeded.
    """


def ledger_account_figures(
    account_id: str,
    *,
    service: Any = None,
    currency: str = "USD",
) -> dict[str, Decimal]:
    """Derive the account's balance and equity from POSTED ledger entries.

    Why this exists
    ---------------
    ``run_forever`` compared the broker's reported balance against
    ``risk_manager.current_balance`` — a value held in process memory. In-memory
    state is not a record of anything: it is re-derived at startup, resets on
    restart, and is exactly what the ledger was built to outlive. Comparing a
    broker against it can only ever find differences that already announced
    themselves; it can never find the ones that matter, which are the movements
    that were never posted, posted twice, or posted to the wrong account. Those
    leave the in-memory figure untouched and the ledger wrong.

    So reconciliation reads the durable book.

    What "balance" and "equity" mean here
    -------------------------------------
    The ledger is debit-positive. Against the chart of accounts:

      trading_capital  credit-normal  — capital contributed, so its balance is
                                        NEGATIVE when capital is present
      position_margin  debit-normal   — margin tied up in open positions
      realized_pnl     credit-normal  — realised profit, negative when profitable

    Equity is the sum of the whole book: what the account is worth. Balance (the
    free cash a broker reports and a withdrawal draws against) is equity minus
    margin committed to open positions, which is the same identity
    ``finance/withdrawals`` relies on.

    A missing or unreadable ledger RAISES. Returning zeros here would produce a
    reconciliation that reports "clean" against a broker that also happens to be
    flat, and a clean report is a claim.
    """
    from finance.ledger import LedgerService

    svc = service or LedgerService()

    def _bal(account: str):
        return svc.get_account_balance(account_id, currency, ledger_account=account)

    deposits = _bal("deposits")
    withdrawals = _bal("withdrawals")
    realized = _bal("realized_pnl")
    commission = _bal("commission")
    fees = _bal("fees")
    margin = _bal("position_margin")

    # Equity is what the account is WORTH: what went in, less what came out, plus
    # profit, less costs.
    #
    #   deposits     debit-normal  positive
    #   withdrawals  debit-normal  positive, so subtracted
    #   realized_pnl credit-normal negative when profitable, so subtracted
    #   commission   debit-normal  positive, so subtracted
    #   fees         debit-normal  positive, so subtracted
    #
    # NOTE: `trading_capital` is NOT equity. It is the wash account every other
    # posting balances against, so its balance is the negative of the net effect
    # of all of them and says nothing on its own. Verified against a real
    # migrated ledger: deposit 100,000, open 1,500, close, +200 P&L, 15
    # commission leaves trading_capital at -99,815 while equity is 100,185. An
    # earlier version of this function summed the account balances and returned
    # -trading_capital; against a funded account with an open position it
    # reported 101,500 instead of 100,000, which would have made every
    # reconciliation a false discrepancy.
    equity = deposits - withdrawals - realized - commission - fees

    # Free balance is equity less margin committed to open positions — the same
    # identity finance/withdrawals draws against.
    balance = equity - margin

    return {
        "equity": equity,
        "balance": balance,
        "margin_used": margin,
        "realized_pnl": -realized,
        "commission": commission,
        "fees": fees,
        "deposits": deposits,
        "withdrawals": withdrawals,
    }


class ReconciliationService:
    """Broker-vs-internal reconciliation domain service."""

    def __init__(
        self,
        session_factory: Any = None,
        *,
        intent_reader: Any = None,
    ) -> None:
        """*intent_reader* returns journalled order intents (a zero-argument callable).

        Injected rather than imported because the journal lives in `execution`
        and `finance` may not import it. Without one, the unresolved-fill scan
        reports that signal as NOT MEASURED instead of assuming it is clean.
        """
        self._session_factory = session_factory
        self._intent_reader = intent_reader

    def _session(self) -> Any:
        if self._session_factory is not None:
            return self._session_factory()
        from database.connection import SessionLocal

        return SessionLocal()

    @staticmethod
    def _to_decimal(value: Any) -> Decimal:
        """Convert a measured figure. An UNMEASURED one is not zero.

        This returned ``Decimal(0)`` for anything it did not recognise, so a
        broker that omitted its equity, a field that arrived as ``None`` and a
        genuinely flat account were all the same number. A reconciliation built on
        that cannot distinguish "the venue reported zero" from "the venue did not
        report", and the second is the case where something is wrong.

        Raises ``ValueError`` instead. Callers that have a legitimate zero pass
        ``0`` and get ``Decimal("0")`` — the type is what is checked, not the
        value.
        """
        if isinstance(value, bool):
            # bool is an int subclass; `True` is not an amount of money.
            raise ValueError("a boolean is not a monetary measurement")
        if isinstance(value, Decimal):
            # A Decimal is not automatically an amount. Measured 2026-11-14:
            # `Decimal("NaN")` and `Decimal("Infinity")` passed this branch
            # untouched, because the finite check existed only on the float and
            # str paths — and those are the two types this function is most
            # likely to RECEIVE from a driver, since SQLAlchemy Numeric columns
            # hand back Decimal. `abs(Decimal("NaN"))` raises InvalidOperation,
            # so a NaN broker equity made `reconcile()` throw, roll back, and
            # write no row at all: the reconciliation silently did not happen,
            # which is indistinguishable from it never having been attempted.
            # Infinity took the other branch: recorded as an enormous
            # "discrepancy", a wrong diagnosis of a broken measurement.
            if not value.is_finite():
                raise ValueError(f"non-finite measurement {value!r} is not an amount")
            return value
        if isinstance(value, int):
            return Decimal(value)
        if isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError(f"non-finite measurement {value!r} is not an amount")
            return Decimal(str(value))
        if isinstance(value, str):
            try:
                parsed = Decimal(value.strip())
            except (ArithmeticError, ValueError) as exc:
                raise ValueError(f"unparseable measurement {value!r}") from exc
            if not parsed.is_finite():
                raise ValueError(f"non-finite measurement {value!r} is not an amount")
            return parsed
        raise ValueError(
            f"UNMEASURED: {type(value).__name__} is not a monetary figure — this is not zero, "
            "it is an absent measurement and reconciliation must not proceed as if it were flat"
        )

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

            snapshot = session.query(BrokerSnapshot).filter(BrokerSnapshot.snapshot_id == snapshot_id).first()
            if not snapshot:
                raise ReconciliationError(f"Broker snapshot not found: {snapshot_id}")

            internal_eq = self._to_decimal(internal_equity)
            internal_bal = self._to_decimal(internal_balance)
            # The broker's figures come from a Numeric column, i.e. Decimal, and
            # are converted here rather than trusted. `_to_decimal` now refuses a
            # non-finite Decimal, so a NaN equity is reported as an unmeasured
            # broker figure instead of raising inside the tolerance comparison.
            broker_eq = self._to_decimal(snapshot.reported_equity)
            broker_bal = self._to_decimal(snapshot.reported_balance)

            eq_diff = internal_eq - broker_eq
            bal_diff = internal_bal - broker_bal

            eq_tol = self._to_decimal(equity_tolerance)
            bal_tol = self._to_decimal(balance_tolerance)
            # A NEGATIVE tolerance is not a stricter tolerance, it is an
            # impossible one: `abs(x) <= -1` is False for every x, so every
            # account would be reported as a discrepancy and the report would be
            # useless in a way that looks like the books are broken.
            for name, tol in (("equity_tolerance", eq_tol), ("balance_tolerance", bal_tol)):
                if tol < 0:
                    raise ReconciliationError(
                        f"{name}={tol} is negative; an absolute difference cannot be "
                        "within a negative tolerance, so this would flag every account"
                    )

            eq_ok = abs(eq_diff) <= eq_tol
            bal_ok = abs(bal_diff) <= bal_tol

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

    # ── Recovery for fills the venue made and the books did not ─────────────
    #
    # Every write path in this platform can end in exactly one honest state:
    # "the broker filled and we could not record it". The executor reports
    # `unconfirmed`, the REST routes report `accounting_state: unconfirmed`, and
    # `record_fill_in_one_transaction` rolls both the row and the posting back.
    # None of that RECOVERS anything — it only refuses to lie. Until this
    # existed, an unconfirmed fill stayed unconfirmed for ever, and the only
    # signal was a log line and an equity difference that looks exactly like a
    # dozen other causes.
    #
    # Recovery is deliberately not automatic. It replays a broker-reported fill
    # into the books, which is a mutation of the authoritative record: it needs
    # the broker's own figures, it must be idempotent, and it must be
    # attributable to whoever ran it. So it is a two-step, auditable operation
    # rather than something a scheduled job does behind an operator's back.

    def find_unresolved_fills(self, *, account_id: str) -> dict[str, Any]:
        """Fills the venue reported that the books have no posting for.

        Detection is deliberately conservative and states its own limit: it can
        only see fills the broker TOLD us about. A fill that produced neither a
        local row nor a broker report is invisible here and must be found by
        comparing positions, which `reconcile` does.

        The three signals, in order of confidence:

        1. an order-intent journal row still at `intent`/`unknown` — a
           write-ahead record with no terminal state,
        2. a broker-reported fill whose `order_ref` has no ledger postings,
        3. a Trade row with `is_open` true whose broker position is gone.

        Each returned entry names which signal found it, so an operator can see
        how much to trust it.

        RETURNS A REPORT, NOT A BARE LIST, and the difference is the point. This
        scan has two independent sources and they fail independently: the Redis
        journal can be unreachable while the database is fine. A bare list cannot
        express "I found nothing" versus "I could not look", and the earlier
        draft of this method — which raised when the journal was missing — made
        the whole recovery path unusable precisely when Redis was down, which is
        when recovery is most needed. The report carries `complete` and a
        per-signal outcome, so an empty `unresolved` NEVER reads as clean on its
        own.
        """
        from database.models import Trade

        found: list[dict[str, Any]] = []
        signals: dict[str, str] = {}
        session = self._session()
        try:
            # Signal 3: a local open position the broker no longer holds. This is
            # the shape of a close we failed to record.
            open_trades = session.query(Trade).filter(Trade.is_open.is_(True)).all()
            signals["local_open_trade"] = "measured"
            for trade in open_trades:
                found.append(
                    {
                        "signal": "local_open_trade",
                        "order_ref": trade.client_order_id or trade.trade_id,
                        "symbol": trade.symbol,
                        "side": trade.side,
                        "quantity": float(trade.entry_quantity or 0.0),
                        "entry_price": float(trade.entry_price or 0.0),
                        "account_id": str(trade.account_id) if trade.account_id else None,
                        "note": (
                            "a local open trade exists; if the broker does not hold this position "
                            "it was closed and the close was never recorded"
                        ),
                    }
                )
        except Exception as exc:
            raise ReconciliationError(f"Could not scan for unresolved fills: {exc}") from exc
        finally:
            session.close()

        # Signal 1: write-ahead order intents that never reached a terminal state.
        #
        # The journal belongs to the EXECUTOR, and `finance` may not import
        # `execution` — the package register forbids the edge and the ownership
        # gate enforces it (this file violated it on the first attempt, and the
        # gate caught it: `finance/reconciliation.py:433 finance -> execution is
        # not allowed`). So the reader is INJECTED by whoever has both: the
        # caller passes `intent_reader`, a zero-argument callable returning
        # journalled order intents. Constructing a `ReconciliationService` with
        # no reader is legal — the signal is then reported NOT MEASURED rather
        # than guessed. An earlier draft called a `read_pending_intents()`
        # helper that does not exist, which would have reported "no unresolved
        # fills" for ever, which is precisely the failure this work is about.
        try:
            load = self._intent_reader
            if load is None:
                signals["pending_order_intent"] = (
                    "NOT MEASURED: no order-intent reader was supplied, so journalled intents were not checked"
                )
                raise _JournalUnmeasured(signals["pending_order_intent"])
            signals["pending_order_intent"] = "measured"
            for intent in load() or []:
                status = str(intent.get("status") or "").lower()
                if status not in {"intent", "unknown", "pending"}:
                    continue
                found.append(
                    {
                        "signal": "pending_order_intent",
                        "order_ref": intent.get("client_order_id") or intent.get("id"),
                        "symbol": intent.get("symbol"),
                        "side": intent.get("side"),
                        "quantity": intent.get("quantity"),
                        "entry_price": None,
                        "account_id": account_id,
                        "note": (
                            "a write-ahead order intent never reached a terminal state; the order "
                            "may or may not have filled and must be checked at the venue"
                        ),
                    }
                )
        except _JournalUnmeasured as unmeasured:
            # Recorded above; the scan continues so the database signal is still
            # reported. `complete` below carries the consequence.
            logger.warning("pending-intent scan did not run: %s", unmeasured)
        except Exception as exc:
            signals["pending_order_intent"] = f"NOT MEASURED: scan failed ({type(exc).__name__})"
            logger.warning("pending-intent scan failed: %s", exc)

        # Signal 4: a fill the venue executed whose ledger posting FAILED.
        #
        # `record_fill_in_one_transaction` rolls the local row back when the ledger
        # cannot post — correct, because a row saying "booked" beside a ledger that
        # does not contain it is worse than no row. But the rollback leaves nothing
        # for the three signals above to find, so the fill was invisible to this
        # scan: measured before this signal existed, an `unconfirmed` posting left
        # zero unresolved entries. The trace file written outside that transaction is
        # the only durable evidence the event happened.
        #
        # `finance` may read this because the writer is `finance.fill_posting`, a
        # same-package import; the package register forbids `finance -> execution`,
        # which is why the intent journal above is injected instead.
        try:
            import functools

            from finance.fill_posting import _default_session_factory
            from finance.fill_posting import read_unconfirmed_fills as _read_traces

            # The database copy as well as this host's file: a fill traced in
            # another pod is otherwise invisible here.
            read_unconfirmed_fills = functools.partial(
                _read_traces, session_factory=self._session_factory or _default_session_factory()
            )
            traces = read_unconfirmed_fills(account_id)
            signals["unconfirmed_fill_posting"] = "measured"
            for trace in traces:
                found.append(
                    {
                        "signal": "unconfirmed_fill_posting",
                        "order_ref": trace.get("order_ref"),
                        "symbol": trace.get("symbol"),
                        "side": trace.get("side"),
                        "quantity": trace.get("quantity"),
                        "entry_price": trace.get("price"),
                        "account_id": trace.get("account_id"),
                        # The handle `resolve_unconfirmed_fill(trace_id=...)` takes,
                        # and the only one a fill with no order reference has.
                        "trace_id": trace.get("trace_id"),
                        "note": (
                            "the venue filled this order and the ledger posting failed "
                            f"({trace.get('reason')}); the books do not contain it"
                        ),
                    }
                )
        except Exception as exc:
            signals["unconfirmed_fill_posting"] = (
                f"NOT MEASURED: could not read the unconfirmed-fill trace ({type(exc).__name__})"
            )
            logger.warning("unconfirmed-fill scan failed: %s", exc)

        return {
            "account_id": account_id,
            "unresolved": found,
            "signals": signals,
            "complete": all(v == "measured" for v in signals.values()),
            "scanned_at": datetime.now(UTC).isoformat(),
            "note": (
                "An empty `unresolved` is only meaningful when `complete` is true. Otherwise one or "
                "more signals was not measured and the absence of a finding is the absence of a look."
            ),
        }

    def recover_fill(
        self,
        *,
        order_ref: str,
        account_id: str,
        symbol: str,
        side: str,
        quantity: Any,
        price: Any,
        realized_pnl: Any = None,
        entry_price: Any = None,
        entry_type: str = "trade_close",
        fill_ref: str | None = None,
        recovered_by: str,
        source: str,
    ) -> dict[str, Any]:
        """Replay a broker-reported fill into the books, idempotently.

        *recovered_by* and *source* are REQUIRED and not defaulted: replaying a
        fill mutates the authoritative record, and a change nobody signed is
        indistinguishable from a mistake later. *source* must say where the
        figures came from (a venue statement, an operator's read of the terminal)
        so the posting can be audited against it.

        Idempotent through the same key the writer uses, including `fill_ref`, so
        running recovery twice posts once. Recovering a fill that is already
        posted returns `already_recorded` rather than posting again — the caller
        learns it was a no-op instead of assuming work happened.
        """
        from finance.fill_posting import record_fill_in_one_transaction

        if not recovered_by or not source:
            raise ReconciliationError(
                "recovery requires `recovered_by` and `source`: an unattributed replay of a fill "
                "is indistinguishable from a fabrication"
            )

        state, error = record_fill_in_one_transaction(
            order_ref=str(order_ref),
            account_id=str(account_id),
            symbol=str(symbol or ""),
            side=str(side or ""),
            quantity=quantity,
            price=price,
            realized_pnl=realized_pnl,
            entry_type=entry_type,
            entry_price=entry_price,
            fill_ref=fill_ref,
        )

        result = {
            "order_ref": order_ref,
            "accounting_state": state,
            "error": error,
            "recovered_by": recovered_by,
            "source": source,
            "recovered_at": datetime.now(UTC).isoformat(),
        }
        if state == "posted":
            logger.warning(
                "RECOVERED a fill the books were missing: order_ref=%s source=%s by=%s",
                order_ref,
                source,
                recovered_by,
            )
            # The posting cleared the debt, so the durable trace must say so. Without
            # this the report could only ever grow: a fill recovered today would still
            # be listed as unresolved tomorrow, and an unreconcilable list is one
            # operators learn to ignore.
            try:
                from finance.fill_posting import resolve_unconfirmed_fill

                from finance.fill_posting import _default_session_factory

                resolved = resolve_unconfirmed_fill(
                    order_ref=str(order_ref),
                    account_id=str(account_id),
                    resolved_by=recovered_by,
                    source=source,
                    session_factory=self._session_factory or _default_session_factory(),
                )
            except Exception as exc:
                resolved = False
                logger.error("could not resolve the unconfirmed-fill trace: %s", exc)
            result["trace_resolved"] = resolved
        elif state == "already_posted":
            # Not an error and NOT a recovery. The fill was already in the book,
            # so this run changed nothing; saying "recovered" would claim work it
            # did not do, and saying "failed" would send someone to chase a fill
            # that is already accounted for.
            logger.info(
                "fill recovery was a no-op: order_ref=%s was already posted (by=%s)",
                order_ref,
                recovered_by,
            )
        else:
            logger.error(
                "fill recovery could NOT be posted: order_ref=%s state=%s error=%s — it remains "
                "unconfirmed and must not be reported as resolved",
                order_ref,
                state,
                error,
            )
        return result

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

            record = session.query(Reconciliation).filter(Reconciliation.reconciliation_id == reconciliation_id).first()
            if not record:
                raise ReconciliationError(f"Reconciliation not found: {reconciliation_id}")

            if record.status not in ("discrepancy", "escalated"):
                raise ReconciliationError(f"Cannot resolve reconciliation in status {record.status!r}")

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

            record = session.query(Reconciliation).filter(Reconciliation.reconciliation_id == reconciliation_id).first()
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
                        from core.app_state import get_app_state

                        broker = getattr(get_app_state(), "broker", None)
                    except Exception:
                        broker = None
                if risk_manager is None:
                    try:
                        from core.app_state import get_app_state

                        risk_manager = getattr(get_app_state(), "risk_manager", None)
                    except Exception:
                        risk_manager = None

            if broker is None or risk_manager is None:
                logger.debug(
                    "Reconciliation: broker or risk_manager unavailable — skipping cycle, will retry in %ss",
                    interval_seconds,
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

            # No `0.0` default. A broker that omits its balance has told us
            # NOTHING, and treating that as a flat account makes the comparison
            # pass against a real position or fail against a real zero — either
            # way the verdict describes our default, not the venue. The cycle is
            # skipped with an explicit reason instead.
            broker_balance = getattr(account_info, "balance", None)
            broker_equity = getattr(account_info, "equity", None)
            if broker_balance is None or broker_equity is None:
                logger.error(
                    "Reconciliation: broker reported no balance/equity for account=%s "
                    "(balance=%r equity=%r) — UNMEASURED, not zero. Skipping this cycle.",
                    getattr(account_info, "account_id", "unknown"),
                    broker_balance,
                    broker_equity,
                )
                if stop_event is not None:
                    await _asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
                    return
                await _asyncio.sleep(interval_seconds)
                continue
            broker_margin = getattr(account_info, "margin_used", 0.0)
            broker_free_margin = getattr(account_info, "margin_available", 0.0)
            account_id = getattr(account_info, "account_id", None)
            if not account_id:
                logger.error(
                    "Reconciliation: broker reported no account identity — an unattributable "
                    "comparison is not a check. Skipping this cycle."
                )
                # WAIT before the next cycle, like every other skip. A bare
                # `continue` here re-read the broker at once, for ever: a tight
                # loop that, with a synchronous broker, never yielded again, so
                # even the stop event could not end it.
                if stop_event is not None:
                    await _asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
                    return
                await _asyncio.sleep(interval_seconds)
                continue

            # 2. Read internal figures FROM THE DURABLE LEDGER.
            #
            # This read `risk_manager.current_balance` — process memory. Memory is
            # not a record: it is re-derived at startup, resets on restart, and is
            # untouched by the failures reconciliation exists to find (a movement
            # never posted, posted twice, or posted to the wrong account). Against
            # an in-memory figure, those all reconcile clean.
            ledger_source = "durable_ledger"
            # Declared as possibly-None UNION rather than inferred from the
            # first branch: the fallback path may legitimately find no figure,
            # and that must be representable instead of silently becoming zero.
            internal_equity: Any
            internal_balance: Any
            try:
                figures = ledger_account_figures(str(account_id), service=service)
                internal_equity = figures["equity"]
                internal_balance = figures["balance"]
            except Exception as exc:
                # Falling back is a real loss of assurance, not a detail. Say so
                # once per cycle at error level and record the source in the
                # result, so a "matched" verdict can never be read as having been
                # checked against the book when it was not.
                ledger_source = "risk_manager_memory"
                logger.error(
                    "Reconciliation: the durable ledger could not be read for account=%s (%s). "
                    "Falling back to the in-memory risk-manager figure, which cannot detect an "
                    "unposted or misposted movement — this cycle's verdict is WEAKER than a "
                    "ledger-backed one.",
                    account_id,
                    exc,
                )
                # Fall back through the risk manager's three spellings of
                # "equity", and require that SOME value was found. The chain used
                # to end at a literal `0.0`, so a risk manager exposing none of
                # the three produced an equity of zero — which reconciles against
                # a broker balance as a huge discrepancy, or worse, as a match
                # when the broker also reported near zero. `None` here is
                # unmeasurable and is handled below, not coerced to a number.
                _equity_candidates = (
                    getattr(risk_manager, "account_equity", None),
                    getattr(risk_manager, "current_equity", None),
                    getattr(risk_manager, "current_balance", None),
                )
                internal_equity = next((v for v in _equity_candidates if v is not None), None)
                internal_balance = getattr(risk_manager, "current_balance", None)
                if internal_equity is None or internal_balance is None:
                    raise ReconciliationError(
                        "the risk manager exposes no equity/balance figure, so this cycle cannot be "
                        "measured from it — skipping rather than comparing against zero"
                    ) from None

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
                result["internal_figures_source"] = ledger_source
                # A "matched" verdict computed from process memory is NOT a
                # ledger-backed match and must not carry the same word. The
                # comparison ran; what it checked against was not the book, so the
                # status says so rather than relying on a reader noticing the
                # source field.
                if result.get("status") == "matched" and ledger_source != "durable_ledger":
                    result["status"] = "matched_unverified_source"
                    result["discrepancy_reason"] = (
                        "figures came from process memory, not the durable ledger: a match here "
                        "cannot detect an unposted or misposted movement"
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
                elif result.get("status") == "matched_unverified_source":
                    logger.warning(
                        "Reconciliation: no discrepancy found for account=%s, but the internal "
                        "figures came from %s, NOT the durable ledger — this is not a "
                        "ledger-backed match",
                        account_id,
                        ledger_source,
                    )
                else:
                    logger.info(
                        "Reconciliation: clean for account=%s broker=%s (reconciliation_id=%s)",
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
            except TimeoutError:
                continue
        else:
            await _asyncio.sleep(interval_seconds)
