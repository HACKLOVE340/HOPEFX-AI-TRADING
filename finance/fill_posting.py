# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The fill record and its ledger postings, written in one transaction.

Why this lives in `finance` and not in `execution`
--------------------------------------------------
`package_register.toml` records the reviewed import graph, and `execution` may
not import `database`. That is not bureaucracy: the fill row is a financial
record, and the transaction that owns it has to be owned by the layer that owns
the books. Putting it in `execution` produced a real gate failure the moment it
was written (`gate_package_ownership`: execution -> database is not allowed), and
the correct response to a layering gate is to move the code, not to add the edge.

`finance.posting_spec.post_fill` is the single spec of the postings
and is deliberately dependency-free, so both routes still share one definition.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

__all__ = ["record_fill_in_one_transaction", "resolve_trade_account_pk"]

logger = logging.getLogger(__name__)


def resolve_trade_account_pk(session: Any, account_id: str) -> int | None:
    """The `trades.account_id` integer FK for a ledger account string, or None.

    Kept as a named function because existing callers and tests import it, but it
    now delegates to `finance.account_identity` rather than carrying a second
    copy of the resolution rules. There is ONE resolution; this is a view of it.

    It returns None when the identity cannot be resolved, which is honest:
    `trades.account_id` is nullable, so an unresolved mapping loses the link but
    not the trade. What it must NOT do is invent a row — a fabricated account
    would make every later reconciliation compare against a book that describes
    nobody.
    """
    from finance.account_identity import resolve_account_identity

    if not account_id:
        return None
    identity = resolve_account_identity(session, account_id)
    return identity.account_pk if identity.resolved else None


def _default_session_factory() -> Any:
    """The process-wide session factory, resolved lazily and replaceable.

    A module-level seam rather than an inline import so tests can point the whole
    writer at an isolated database without monkeypatching `database.connection`
    itself — patching a shared module's attribute leaks into every other test in
    the session, which is how one suite's fixture starts corrupting another's.

    `database.session` does not exist. The original inline import was never
    exercised because this function had no production caller; the moment the
    executor was wired to it, seven tests failed with ModuleNotFoundError. The
    factories live in database/connection.py.
    """
    from database.connection import SessionLocal

    return SessionLocal


def record_fill_in_one_transaction(
    *,
    order_ref: str,
    account_id: str,
    symbol: str,
    side: str,
    quantity: float,
    price: float,
    commission: float | None = None,
    realized_pnl: float | None = None,
    entry_type: str = "trade_open",
    entry_price: float | None = None,
    fill_ref: str | None = None,
    session_factory: Any = None,
) -> tuple[str, str | None]:
    """Record a local fill row AND its ledger postings in ONE transaction.

    The owner's decision was that a ledger failure must roll the fill record
    back, so the order reports `unconfirmed` rather than success. This is that
    boundary — with one thing stated plainly, because it bounds what the
    guarantee can mean:

    **The broker has already filled by the time this runs.** No local
    transaction can un-execute a fill at the venue. What rolls back is the local
    RECORD — and that is the right thing to make atomic, because the failure
    this prevents is subtle and expensive: a local row saying "this fill is
    booked" next to a ledger that does not contain it. That pair is worse than
    no record at all, because consensus downstream treats the row as truth.
    Rolling both back leaves the system in a state that says "this happened at
    the broker and we have not accounted for it", which is exactly what
    reconciliation is built to chase and what the caller now reports.

    The earlier best-effort version could produce the bad pair. It reported the
    accounting state honestly, which was necessary but not sufficient: honesty
    about a split write is not the same as not having one.

    `Trade` is the local fill record. Its `client_order_id` carries the order
    reference and its UNIQUE constraint means a retried post cannot create a
    second row — inside one transaction, a duplicate is a constraint violation
    that rolls the whole thing back, which is the behaviour we want.
    """
    from sqlalchemy.orm import sessionmaker

    from finance.ledger import LedgerService
    from finance.posting_spec import (
        ACCOUNTING_ALREADY_POSTED,
        ACCOUNTING_POSTED,
        ACCOUNTING_UNCONFIRMED,
        post_fill,
    )

    if session_factory is None:
        session_factory = _default_session_factory()

    if not order_ref:
        return ACCOUNTING_UNCONFIRMED, "no order reference; a fill cannot be recorded without one"

    session = session_factory()
    try:
        from database.models import Trade, TradeStatus
        from finance.account_identity import resolve_account_identity

        # CANONICALISE ONCE, HERE. The ledger keys account_id as a string and
        # trades.account_id as an integer FK, and the three call sites used to
        # supply three different vocabularies for one trader: the REST route a
        # user id, the executor a broker account id or "default", reconciliation
        # whatever the broker reported. Each spelling opened its own book. Every
        # writer now posts under the one canonical string, so a balance cannot
        # omit activity that was written under another name.
        identity = resolve_account_identity(session, account_id)
        ledger_account = identity.ledger_account or str(account_id)
        if not identity.resolved:
            logger.warning(
                "Fill for %s has an unresolved account %r (%s); posting under the supplied string "
                "so the fill is not lost, but its account link is unconfirmed",
                order_ref,
                account_id,
                identity.reason,
            )

        if entry_type == "trade_open":
            # An OPEN creates the authoritative record for this position.
            # `client_order_id` is UNIQUE, so `order_ref` is the row's identity.
            # Two real fills of one parent order therefore need two order_refs;
            # reusing one is a loud constraint violation, not a silent merge.
            #
            # A REPLAY of the same open is the one case that must not be loud: the
            # row already exists and the ledger already has the posting. Detected
            # here rather than left to blow up on the constraint, so a retried or
            # recovered open reports `already_posted` instead of an IntegrityError
            # that reads like a data fault.
            # Match on `client_order_id` ONLY, because that is the column this
            # function writes from `order_ref` and the one that is UNIQUE. An
            # earlier version also matched `trade_id`, which is the PRIMARY KEY
            # and can legitimately collide with an unrelated row: a test that
            # occupies `trade_id` to force an insert failure then looked like a
            # replay, and a fill that genuinely could not be recorded reported
            # `already_posted` — a false claim that the books had it.
            existing_open = (
                session.query(Trade).filter(Trade.client_order_id == str(order_ref)).first()
            )
            if existing_open is not None:
                session.rollback()
                return ACCOUNTING_ALREADY_POSTED, None
            fill = Trade(
                trade_id=str(order_ref),
                client_order_id=str(order_ref),
                # The resolved PK, not a second independent lookup: one
                # resolution, used for both the ledger string and the trade FK,
                # so the two cannot disagree.
                account_id=identity.account_pk if identity.resolved else None,
                symbol=symbol,
                side=str(side).upper(),
                entry_price=float(price),
                entry_quantity=float(quantity),
                size=float(quantity),
                status=TradeStatus.OPEN,
                is_open=True,
                commission=float(commission or 0.0),
            )
            session.add(fill)
        else:
            # A CLOSE UPDATES the position it closes. It does not insert a new
            # row: `client_order_id` is UNIQUE, so a close keyed on the same
            # order reference collided with its own open and rolled the whole
            # transaction back — measured, the close could not be recorded at
            # all. An earlier version also wrote the EXIT price into
            # `entry_price`, left `exit_price`/`exit_quantity`/`exit_time` NULL,
            # never recorded `realized_pnl`, and left `is_open` at the model
            # default of True. That is not a closed trade, it is a second open
            # one.
            fill = (
                session.query(Trade)
                .filter(
                    (Trade.client_order_id == str(order_ref))
                    | (Trade.trade_id == str(order_ref))
                )
                .first()
            )
            if fill is None:
                # Closing something we never opened is a data-integrity fault,
                # not an accounting entry. Refuse rather than invent an opening
                # record from the exit price.
                session.rollback()
                return (
                    ACCOUNTING_UNCONFIRMED,
                    f"no open trade record for {order_ref!r}; a close cannot be recorded "
                    "against a position that was never opened",
                )

            # STAGE the row change; do not apply it yet.
            #
            # Applying it before the post meant a REPLAY mutated the row anyway:
            # the ledger deduplicated the posting, but `exit_quantity` was added
            # a second time and the position looked twice as closed as it was.
            # A test caught it — `exit_quantity` read 2.0 after the same recovery
            # ran twice. So the values are computed here, and written only when
            # post_fill says something was actually posted.
            now = datetime.now(UTC)
            _prior_commission = float(getattr(fill, "commission", 0.0) or 0.0)

            # PARTIAL closes preserve the remainder. A close for the full size
            # ends the position; anything less leaves it open with the reduced
            # quantity so exposure, margin and the position count stay right.
            # NO `open_quantity` COLUMN EXISTS on Trade — an earlier version
            # invented one and every open failed with an invalid-keyword
            # TypeError. The authoritative quantities on the row are
            # `entry_quantity` (what was opened) and `exit_quantity` (what has
            # been closed so far), so the remainder is their difference.
            opened = float(fill.entry_quantity or 0.0)
            # On a re-read of a still-open row `exit_quantity` holds the prior
            # partial closes; on a first close it is unset.
            already_closed = float(getattr(fill, "exit_quantity", 0.0) or 0.0)
            remaining = opened - already_closed - float(quantity)
            tolerance = 1e-9
            # `exit_quantity` accumulates every close against this position, so a
            # partial close records its own size and leaves the position open.
            staged_exit_quantity = already_closed + float(quantity)
            if remaining > tolerance:
                staged_size = remaining
                staged_status = TradeStatus.OPEN
                staged_is_open = True
            else:
                staged_size = 0.0
                staged_status = TradeStatus.CLOSED
                staged_is_open = False

        state, error = post_fill(
            order_ref=order_ref,
            account_id=ledger_account,
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=price,
            commission=commission,
            realized_pnl=realized_pnl,
            entry_type=entry_type,
            entry_price=entry_price,
            fill_ref=fill_ref,
            service=LedgerService(session_factory=sessionmaker(bind=session.get_bind())),
            # THE SAME SESSION, not a factory that opens a second one. A factory
            # here would post the ledger on a connection this transaction cannot
            # roll back — the rollback below would then undo the fill row and
            # leave the postings committed, which is the split state this
            # function exists to prevent. Verified: with a factory the failed
            # insert left margin at 1,500 and zero fill rows.
            session=session,
        )
        if state == ACCOUNTING_ALREADY_POSTED:
            # The posting was already in the book. Undo the staged row change and
            # commit nothing: a replay must leave the position exactly as the
            # first post left it. Reporting `already_posted` rather than `posted`
            # is what lets a recovery run say "no work was needed" instead of
            # claiming one it did not do.
            session.rollback()
            return ACCOUNTING_ALREADY_POSTED, None

        if state != ACCOUNTING_POSTED:
            # The fill record is rolled back WITH the failed post. A local record
            # that claims a fill we could not account for is the split state this
            # function exists to prevent.
            session.rollback()
            return ACCOUNTING_UNCONFIRMED, error

        if entry_type != "trade_open":
            # NOW write the row change: the post is confirmed to be new, so this
            # is the first time it is applied. A replay rolled back above and
            # never reaches here.
            fill.exit_price = float(price)
            fill.exit_time = now
            fill.exit_quantity = staged_exit_quantity
            fill.realized_pnl = float(realized_pnl or 0.0)
            fill.total_pnl = float(realized_pnl or 0.0) - float(commission or 0.0)
            if commission is not None:
                # Fees on the closing leg are an addition to the position's cost,
                # not a replacement of what the open already paid.
                fill.commission = _prior_commission + float(commission)
            fill.size = staged_size
            fill.status = staged_status
            fill.is_open = staged_is_open

        session.commit()
        return ACCOUNTING_POSTED, None
    except Exception as exc:
        session.rollback()
        return ACCOUNTING_UNCONFIRMED, f"{type(exc).__name__}: {exc}"
    finally:
        session.close()
