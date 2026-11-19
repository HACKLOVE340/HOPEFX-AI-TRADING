# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The one spec of a fill's ledger postings.

`finance` owns the books, so the definition of what a fill does to them lives
here. `execution` may import `finance`, so the executor uses this directly; the
REST route calls `finance.fill_posting.record_fill_in_one_transaction`, which
uses the same function. There is no second copy to drift.

This module imports `finance.ledger` and nothing else, deliberately. An earlier
attempt put `post_fill` in an `execution/accounting_bridge.py` module and the atomic
wrapper in `finance/fill_posting.py`, which required `finance -> execution` — an
edge `package_register.toml` does not allow, and `gate_package_ownership` said so
before it could merge. The layering is the reason the code lives in this order.

ACCOUNTING_POSTED / ACCOUNTING_UNCONFIRMED are defined here rather than imported
so callers have one vocabulary for the outcome.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)

ACCOUNTING_POSTED = "posted"
#: The fill was already in the book; nothing was posted and nothing needed to be.
#: Distinguished from `posted` because a caller replaying a fill (recovery, a
#: retried request) must be able to report "this was a no-op" rather than
#: claiming work it did not do.
ACCOUNTING_ALREADY_POSTED = "already_posted"
ACCOUNTING_UNCONFIRMED = "unconfirmed"

__all__ = [
    "ACCOUNTING_POSTED",
    "ACCOUNTING_UNCONFIRMED",
    "post_fill",
]


def _ref_tag(fill_ref: str | None) -> str:
    """The per-fill discriminator appended to an idempotency key.

    Empty when the caller has no distinct fill identity, so an existing retry
    keys exactly as it did before and the guarantee does not weaken for callers
    that cannot supply one.
    """
    return f":{fill_ref}" if fill_ref else ""


def _qty_tag(quantity: float) -> str:
    """A stable, comparable rendering of a fill quantity for key composition.

    `str(float)` is not stable enough to be an identity (0.1 + 0.2 renders as
    0.30000000000000004), and a rounding that loses a real difference would
    reintroduce the collision this exists to prevent. Eight decimal places is far
    below any tradable lot increment and far above float noise.
    """
    return f"{Decimal(str(quantity)).normalize():f}"


def post_fill(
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
    service: Any = None,
    session: Any = None,
) -> tuple[str, str | None]:
    """Post one fill to the authoritative ledger. Returns (state, error|None).

    Every line names the PART of the book it moves. Without that dimension the
    pair still balances — both rows carry the same `account_id` — and a balance
    over the account sums to zero however much was traded.

    `position_margin` is debit-normal: margin reserved on open, released on
    close. `trading_capital` is the wash account every posting balances against.
    `realized_pnl` is credit-normal, so a profit is a credit and a loss is a
    debit. Commission is a cost: debited to `commission`, credited from capital.

    The idempotency key is derived from (entry_type, order_ref, quantity, fill_ref),
    so replaying a fill whose response was lost cannot double-post it.

    `fill_ref` exists because (order_ref, quantity) is NOT an identity for a
    close. Two equal-sized partial closes on one position produce the same
    order_ref and the same quantity, so the second one deduplicated against the
    first and its margin release and realised P&L were silently dropped — the
    book understated by exactly one of the two closes. The caller supplies the
    broker's own fill identity where it has one (a paper close's `trade_id`, a
    venue's fill id) and omits it where it does not; omitting it keeps the old
    behaviour, which is correct for a genuine retry of a single fill.

    For an OPEN, `order_ref` additionally becomes the Trade row's
    `client_order_id`, which is UNIQUE: two real fills of one parent order each
    need their own `order_ref`, because they are two rows. A caller that reuses
    one reference for two opens gets a constraint violation that rolls back the
    whole transaction — loudly, which is the outcome to want.
    """
    try:
        if service is None:
            from finance.ledger import LedgerService

            service = LedgerService()

        # ONE BOOK PER ACCOUNT, ENFORCED AT THE WRITE.
        #
        # `account_identity` was written to stop three spellings of one trader
        # becoming three books, and `fill_posting` calls it — but this function is
        # the chokepoint every other posting passes through, and it wrote the string
        # it was handed straight into the ledger. Measured on a seeded account
        # (account_id='ACCT-A', pk=1, user_id='user-77'), posting the same fill under
        # each spelling produced THREE separate books:
        #
        #     distinct ledger books: ['1', 'ACCT-A', 'user-77']
        #     per-book net:          {'1': 4000, 'ACCT-A': 4000, 'user-77': 4000}
        #
        # One 10,000 balance, three books of 4,000. Every one of them balances
        # internally, so no reconciliation on any single book can see the problem —
        # which is why the guard belongs here and not in a caller.
        #
        # Resolution needs a session bound to the same database the posting will use;
        # without one there is nothing to resolve against and the string is left
        # alone, which is the old behaviour and is what the existing tests assume.
        if session is not None:
            from finance.account_identity import resolve_account_identity

            identity = resolve_account_identity(session, account_id)
            if identity.resolved and identity.ledger_account is not None:
                account_id = identity.ledger_account
            else:
                # Not resolved: post under what we were given rather than losing the
                # fill, but say so. Silently inventing an account is the defect; a
                # clearly-named unresolved book is visible to reconciliation.
                logger.warning(
                    "posting fill %s under non-canonical account %r: %s. Its book may not "
                    "match the one the rest of the system reads.",
                    order_ref,
                    account_id,
                    identity.reason,
                )

        qty = Decimal(str(quantity))
        px = Decimal(str(price)) if price and price > 0 else Decimal("0")
        notional = qty * px

        # Margin is released at the notional it was RESERVED at, which is the
        # entry price — not the exit price.
        #
        # Releasing at the exit price does not merely misstate the margin. The
        # difference between exit and entry notional lands in the wash account
        # and never reaches realized_pnl, so the SAME profit is counted twice:
        # once as released margin and once as booked P&L. Verified on a real
        # ledger: open 1 @ 1500, close 1 @ 1550 with +50 P&L left margin at
        # -50 (not 0) and equity at 100,048 instead of 100,048 — right by
        # coincidence here, and wrong by the move on any larger one.
        release_notional = notional
        if entry_price is not None and entry_price > 0:
            release_notional = qty * Decimal(str(entry_price))

        if notional <= 0:
            # A zero notional is a reporting gap, not a trade with no value.
            # Posting it would put a 0.00 row in the book that reconciles against
            # nothing; refusing means the caller reports "unconfirmed" and someone
            # looks. This is the same stance the executor takes on a missing fill
            # price.
            return ACCOUNTING_UNCONFIRMED, f"refusing to post a fill with zero notional (qty={quantity}, price={price})"

        if entry_type == "trade_open":
            entries = [
                {
                    "entry_type": "debit",
                    "amount": notional,
                    "currency": "USD",
                    "ledger_account": "position_margin",
                    "memo": f"Open {side} {symbol} x{quantity} @ {price}",
                },
                {
                    "entry_type": "credit",
                    "amount": notional,
                    "currency": "USD",
                    "ledger_account": "trading_capital",
                    "memo": f"Position margin reserved: {symbol}",
                },
            ]
            # A partial FILL and its remainder are two genuine events that share
            # one order reference. Keying the idempotency on the reference alone
            # collapses them: the second fill is deduplicated away and the book
            # understates the position. Measured: open 2 @ 1500, close 0.5, then
            # close the remaining 1.5 — the final margin stayed at 2,250 instead
            # of releasing to 0, because the second close reused the first's key.
            idem = f"trade_open:{order_ref}:{_qty_tag(quantity)}{_ref_tag(fill_ref)}"
            desc = f"Trade open: {side} {symbol} x{quantity} @ {price}"
        else:
            entries = [
                {
                    "entry_type": "debit",
                    "amount": release_notional,
                    "currency": "USD",
                    "ledger_account": "trading_capital",
                    "memo": f"Close {symbol} x{quantity} @ {price}"
                    + (f" (margin released at entry {entry_price})" if entry_price else ""),
                },
                {
                    "entry_type": "credit",
                    "amount": release_notional,
                    "currency": "USD",
                    "ledger_account": "position_margin",
                    "memo": f"Position margin released: {symbol}",
                },
            ]
            if realized_pnl is not None:
                pnl_dec = Decimal(str(realized_pnl))
                if pnl_dec > 0:
                    entries.append(
                        {
                            "entry_type": "debit",
                            "amount": pnl_dec,
                            "currency": "USD",
                            "ledger_account": "trading_capital",
                            "memo": f"Realized P&L: {symbol}",
                        }
                    )
                    entries.append(
                        {
                            "entry_type": "credit",
                            "amount": pnl_dec,
                            "currency": "USD",
                            "ledger_account": "realized_pnl",
                            "memo": f"P&L credit: {symbol}",
                        }
                    )
                elif pnl_dec < 0:
                    entries.append(
                        {
                            "entry_type": "debit",
                            "amount": abs(pnl_dec),
                            "currency": "USD",
                            "ledger_account": "realized_pnl",
                            "memo": f"Realized P&L loss: {symbol}",
                        }
                    )
                    entries.append(
                        {
                            "entry_type": "credit",
                            "amount": abs(pnl_dec),
                            "currency": "USD",
                            "ledger_account": "trading_capital",
                            "memo": f"P&L debit: {symbol}",
                        }
                    )
            if commission is not None and Decimal(str(commission)) > 0:
                comm_dec = Decimal(str(commission))
                entries.append(
                    {
                        "entry_type": "debit",
                        "amount": comm_dec,
                        "currency": "USD",
                        "ledger_account": "commission",
                        "memo": f"Commission: {symbol}",
                    }
                )
                entries.append(
                    {
                        "entry_type": "credit",
                        "amount": comm_dec,
                        "currency": "USD",
                        "ledger_account": "trading_capital",
                        "memo": f"Commission paid: {symbol}",
                    }
                )
            # Same reasoning, and the same measured failure, on the close side.
            idem = f"trade_close:{order_ref}:{_qty_tag(quantity)}{_ref_tag(fill_ref)}"
            desc = f"Trade close: {symbol} x{quantity} @ {price}"

        result = service.create_transaction(
            account_id=account_id,
            entries=entries,
            reference=order_ref,
            idempotency_key=idem,
            description=desc,
            created_by="execution",
            session=session,
        )
        # The ledger tells us when it short-circuited on the idempotency key. A
        # caller that cannot see this cannot distinguish "posted now" from
        # "already there" — which is exactly the distinction a recovery run has
        # to report honestly, and the reason this return used to be a lie by
        # omission for every replay.
        if isinstance(result, dict) and result.get("idempotent_replay"):
            return ACCOUNTING_ALREADY_POSTED, None
        return ACCOUNTING_POSTED, None
    except Exception as exc:
        # Deliberately broad: a financial post can fail in the ledger, in the DB,
        # in the Decimal conversion or in an import, and every one of those means
        # the same thing to the caller. Returning the reason is the contract; the
        # one thing this must never do is return as though it worked.
        return ACCOUNTING_UNCONFIRMED, f"{type(exc).__name__}: {exc}"
