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

`execution.accounting_bridge.post_fill` remains the single spec of the postings
and is deliberately dependency-free, so both routes still share one definition.
"""

from __future__ import annotations

from typing import Any

__all__ = ["record_fill_in_one_transaction"]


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
    from finance.posting_spec import ACCOUNTING_POSTED, ACCOUNTING_UNCONFIRMED, post_fill

    if session_factory is None:
        from database.session import SessionLocal as _SessionLocal

        session_factory = _SessionLocal

    if not order_ref:
        return ACCOUNTING_UNCONFIRMED, "no order reference; a fill cannot be recorded without one"

    session = session_factory()
    try:
        from database.models import Trade, TradeStatus

        fill = Trade(
            trade_id=str(order_ref),
            client_order_id=str(order_ref),
            symbol=symbol,
            side=str(side).upper(),
            entry_price=float(price),
            entry_quantity=float(quantity),
            size=float(quantity),
            status=TradeStatus.OPEN if entry_type == "trade_open" else TradeStatus.CLOSED,
            commission=float(commission or 0.0),
        )
        session.add(fill)

        state, error = post_fill(
            order_ref=order_ref,
            account_id=account_id,
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=price,
            commission=commission,
            realized_pnl=realized_pnl,
            entry_type=entry_type,
            entry_price=entry_price,
            service=LedgerService(session_factory=sessionmaker(bind=session.get_bind())),
            # THE SAME SESSION, not a factory that opens a second one. A factory
            # here would post the ledger on a connection this transaction cannot
            # roll back — the rollback below would then undo the fill row and
            # leave the postings committed, which is the split state this
            # function exists to prevent. Verified: with a factory the failed
            # insert left margin at 1,500 and zero fill rows.
            session=session,
        )
        if state != ACCOUNTING_POSTED:
            # The fill row is rolled back WITH the failed post. A local record
            # that claims a fill we could not account for is the split state this
            # function exists to prevent.
            session.rollback()
            return ACCOUNTING_UNCONFIRMED, error

        session.commit()
        return ACCOUNTING_POSTED, None
    except Exception as exc:
        session.rollback()
        return ACCOUNTING_UNCONFIRMED, f"{type(exc).__name__}: {exc}"
    finally:
        session.close()
