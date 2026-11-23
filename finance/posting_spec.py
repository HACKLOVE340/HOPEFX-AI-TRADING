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
from decimal import ROUND_HALF_EVEN, Decimal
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
    "FILL_QUANTITY_KEY_DECIMALS",
    "fill_idempotency_key",
    "legacy_fill_idempotency_keys",
    "post_fill",
]

#: Decimal places a fill quantity is quantized to when it forms part of a ledger
#: idempotency key. Defined ONCE, here.
#:
#: Why a constant and not the instrument's lot step: the lot table
#: (`min_lot`) lives in `api/trading.py`, and `finance` may not import `api`
#: (`package_register.toml`). Its finest step is 0.01, so eight places is six
#: orders of magnitude finer than any tradable increment — a real difference in
#: size always survives — and far coarser than float noise (~1e-16 at these
#: magnitudes), which is what the key must NOT see. Rounding is ROUND_HALF_EVEN.
FILL_QUANTITY_KEY_DECIMALS = 8
_QTY_QUANTUM = Decimal(1).scaleb(-FILL_QUANTITY_KEY_DECIMALS)


def _ref_tag(fill_ref: str | None) -> str:
    """The per-fill discriminator appended to an idempotency key.

    Empty when the caller has no distinct fill identity, so an existing retry
    keys exactly as it did before and the guarantee does not weaken for callers
    that cannot supply one.
    """
    return f":{fill_ref}" if fill_ref else ""


def _qty_tag(quantity: float) -> str:
    """The LEGACY rendering of a fill quantity, as stored keys were written.

    It is NOT quantized. Its docstring used to say it rounded to eight places;
    it never did: `0.1 + 0.2` renders as `0.30000000000000004`, so a retry whose
    quantity went through float arithmetic keyed differently from the original
    and posted twice. Kept only so `legacy_fill_idempotency_keys` can find rows
    written under it — owner decision: stored keys are never rewritten. New keys
    use :func:`_quantized_qty_tag`.
    """
    return f"{Decimal(str(quantity)).normalize():f}"


def _quantized_qty_tag(quantity: Any) -> str:
    """A fill quantity quantized to `FILL_QUANTITY_KEY_DECIMALS`, trailing zeros removed.

    `1.5` renders `1.5` (as the legacy tag did), `0.1 + 0.2` renders `0.3`, and
    `1.00000001` stays `1.00000001`. Normalising after the quantize keeps the
    common case byte-identical to the legacy key.
    """
    value = Decimal(str(quantity)).quantize(_QTY_QUANTUM, rounding=ROUND_HALF_EVEN).normalize()
    return f"{value:f}"


def fill_idempotency_key(prefix: str, order_ref: str, quantity: Any, fill_ref: str | None) -> str:
    """The idempotency key a NEW fill posting is written under.

    The venue's own fill / execution id is the identity when the caller has one:
    it distinguishes two equal partial fills, and it cannot drift with the
    quantity's float representation. Without one, the quantized quantity is used.
    """
    if fill_ref:
        return f"{prefix}:{order_ref}:fill:{fill_ref}"
    return f"{prefix}:{order_ref}:{_quantized_qty_tag(quantity)}"


def legacy_fill_idempotency_keys(prefix: str, order_ref: str, quantity: Any, fill_ref: str | None) -> list[str]:
    """Every key the pre-2026-11-23 code could have written for this same fill.

    The legacy form was `{prefix}:{ref}:{unquantized qty}{:fill_ref}`. Both the
    raw and the quantized quantity are tried, because the original post and this
    replay may have computed the quantity differently. A match means the fill is
    already in the book.
    """
    keys = []
    for tag in (_qty_tag(quantity), _quantized_qty_tag(quantity)):
        key = f"{prefix}:{order_ref}:{tag}{_ref_tag(fill_ref)}"
        if key not in keys and key != fill_idempotency_key(prefix, order_ref, quantity, fill_ref):
            keys.append(key)
    return keys


def _existing_ledger_key(service: Any, session: Any, account_id: str, keys: list[str]) -> str | None:
    """The first of *keys* already stored for *account_id*, or None.

    Uses the caller's session when there is one, so a row flushed earlier in the
    same transaction is seen — the same rule the ledger's own idempotency probe
    follows. The account is canonicalised the way `create_transaction` does it,
    so the probe looks in the book the insert would write to.

    A failed lookup RAISES: treating "could not look" as "not there" would post a
    fill that may already be in the book, which is the duplicate this exists to
    prevent. The caller reports the fill `unconfirmed` instead.
    """
    if not keys:
        return None
    from database.models import LedgerTransaction
    from finance.account_identity import resolve_account_identity

    own = session is None
    s = service._session() if own else session
    try:
        identity = resolve_account_identity(s, account_id)
        book = identity.ledger_account if identity.resolved and identity.ledger_account else account_id
        row = (
            s.query(LedgerTransaction.idempotency_key)
            .filter(LedgerTransaction.account_id == book, LedgerTransaction.idempotency_key.in_(keys))
            .first()
        )
        return row[0] if row else None
    finally:
        if own:
            s.close()


#: How a close's `realized_pnl` was measured. GROSS is the owner's rule (fees are
#: their own lines). NET is accepted only where the source reports nothing else —
#: a venue that returns a single P&L figure — and every line it writes says so.
PNL_BASIS_GROSS = "gross"
PNL_BASIS_NET = "net"


def entry_fee_idempotency_key(order_ref: str) -> str:
    """The one key an order's ENTRY fee is posted under, at open or (transition) at close.

    One key per order reference, so the fee can be posted at most once whichever
    path posts it: the open, or the first close of a position opened before entry
    fees were posted at open. The unique (account_id, idempotency_key) constraint
    makes that a database fact, not a convention.
    """
    return f"entry_fee:{order_ref}"


def _fee_entries(amount: Decimal, symbol: str, label: str) -> list[dict[str, Any]]:
    """A fee: debited to `commission`, credited from capital."""
    return [
        {
            "entry_type": "debit",
            "amount": amount,
            "currency": "USD",
            "ledger_account": "commission",
            "memo": f"{label}: {symbol}",
        },
        {
            "entry_type": "credit",
            "amount": amount,
            "currency": "USD",
            "ledger_account": "trading_capital",
            "memo": f"{label} paid: {symbol}",
        },
    ]


def _post_entry_fee(
    *, service: Any, session: Any, account_id: str, order_ref: str, symbol: str, fee: Decimal, at: str
) -> bool:
    """Post an order's entry fee under its one key. Returns whether it was new."""
    result = service.create_transaction(
        account_id=account_id,
        entries=_fee_entries(fee, symbol, "Entry fee"),
        reference=order_ref,
        idempotency_key=entry_fee_idempotency_key(order_ref),
        description=f"Entry fee ({at}): {symbol} {order_ref}",
        created_by="execution",
        session=session,
    )
    return not (isinstance(result, dict) and result.get("idempotent_replay"))


def _measured_fee(value: Any) -> Decimal | None:
    """A fee as an exact Decimal, or None when it was not measured. Never 0 for unknown."""
    if value is None:
        return None
    fee = Decimal(str(value))
    if not fee.is_finite() or fee < 0:
        raise ValueError(f"a fee must be a finite, non-negative amount, got {value!r}")
    return fee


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
    entry_commission: float | None = None,
    pnl_basis: str = PNL_BASIS_GROSS,
    service: Any = None,
    session: Any = None,
) -> tuple[str, str | None]:
    """Post one fill to the authoritative ledger. Returns (state, error|None).

    FEES (owner decision 2026-11-23). `realized_pnl` is GROSS, and each fee is its
    own ledger line: on an OPEN, *commission* is the entry fee, posted under
    :func:`entry_fee_idempotency_key`; on a CLOSE, *commission* is the EXIT fee
    only. *entry_commission* on a close is the position's outstanding entry fee:
    it is posted under the same entry-fee key, so it lands only when the open
    never posted one (positions opened before this change) and never twice. A fee
    of None is UNKNOWN: nothing is posted for it and a warning says so — an
    unknown fee is never booked as 0.00. *pnl_basis* ``"net"`` marks a close whose
    source reported only P&L net of fees.

    Every line names the PART of the book it moves. Without that dimension the
    pair still balances — both rows carry the same `account_id` — and a balance
    over the account sums to zero however much was traded.

    `position_margin` is debit-normal: margin reserved on open, released on
    close. `trading_capital` is the wash account every posting balances against.
    `realized_pnl` is credit-normal, so a profit is a credit and a loss is a
    debit. Commission is a cost: debited to `commission`, credited from capital.

    The idempotency key is :func:`fill_idempotency_key`: the venue fill id when
    given, else the quantity quantized to `FILL_QUANTITY_KEY_DECIMALS`; the legacy
    key form is probed first, so replaying a fill whose response was lost cannot
    double-post it, whichever form it was first written under.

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
        if pnl_basis not in (PNL_BASIS_GROSS, PNL_BASIS_NET):
            return ACCOUNTING_UNCONFIRMED, f"unrecognised P&L basis {pnl_basis!r}; a close is not posted on a guess"
        fee = _measured_fee(commission)
        position_entry_fee = _measured_fee(entry_commission)
        if fee is None:
            logger.warning(
                "%s %s: its fee is UNKNOWN, so no fee line is posted; the books understate cost "
                "until the fee is measured and posted",
                entry_type,
                order_ref,
            )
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
            prefix = "trade_open"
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
            basis_note = " (NET of fees, as reported by the venue)" if pnl_basis == PNL_BASIS_NET else ""
            if realized_pnl is not None:
                pnl_dec = Decimal(str(realized_pnl))
                if pnl_dec > 0:
                    entries.append(
                        {
                            "entry_type": "debit",
                            "amount": pnl_dec,
                            "currency": "USD",
                            "ledger_account": "trading_capital",
                            "memo": f"Realized P&L: {symbol}{basis_note}",
                        }
                    )
                    entries.append(
                        {
                            "entry_type": "credit",
                            "amount": pnl_dec,
                            "currency": "USD",
                            "ledger_account": "realized_pnl",
                            "memo": f"P&L credit: {symbol}{basis_note}",
                        }
                    )
                elif pnl_dec < 0:
                    entries.append(
                        {
                            "entry_type": "debit",
                            "amount": abs(pnl_dec),
                            "currency": "USD",
                            "ledger_account": "realized_pnl",
                            "memo": f"Realized P&L loss: {symbol}{basis_note}",
                        }
                    )
                    entries.append(
                        {
                            "entry_type": "credit",
                            "amount": abs(pnl_dec),
                            "currency": "USD",
                            "ledger_account": "trading_capital",
                            "memo": f"P&L debit: {symbol}{basis_note}",
                        }
                    )
            # The EXIT fee, its own line in the close. The entry fee is not here:
            # it was posted at open (or is posted once below, for an older position).
            if fee is not None and fee > 0:
                entries.extend(_fee_entries(fee, symbol, "Exit fee"))
            # Same reasoning, and the same measured failure, on the close side.
            prefix = "trade_close"
            desc = f"Trade close: {symbol} x{quantity} @ {price}"

        idem = fill_idempotency_key(prefix, order_ref, quantity, fill_ref)
        # LEGACY PROBE (owner decision 2026-11-23): a fill posted before the key
        # was corrected is stored under the old form. Finding it means this is a
        # replay; the stored key is left exactly as it is.
        if _existing_ledger_key(
            service, session, account_id, legacy_fill_idempotency_keys(prefix, order_ref, quantity, fill_ref)
        ):
            return ACCOUNTING_ALREADY_POSTED, None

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

        # The ENTRY fee, its own transaction under the order's one entry-fee key.
        # At open it is this fill's fee. At close it is posted only if the open
        # never posted one: the ledger's own key probe (same session, canonical
        # account) finds an existing line and the call is a no-op.
        if entry_type == "trade_open":
            if fee is not None and fee > 0:
                _post_entry_fee(
                    service=service,
                    session=session,
                    account_id=account_id,
                    order_ref=order_ref,
                    symbol=symbol,
                    fee=fee,
                    at="open",
                )
        elif position_entry_fee is not None and position_entry_fee > 0:
            posted_now = _post_entry_fee(
                service=service,
                session=session,
                account_id=account_id,
                order_ref=order_ref,
                symbol=symbol,
                fee=position_entry_fee,
                at="posted at close: the open never posted one",
            )
            if posted_now:
                logger.info("entry fee for %s posted at close: its open never posted one", order_ref)
        return ACCOUNTING_POSTED, None
    except Exception as exc:
        # Deliberately broad: a financial post can fail in the ledger, in the DB,
        # in the Decimal conversion or in an import, and every one of those means
        # the same thing to the caller. Returning the reason is the contract; the
        # one thing this must never do is return as though it worked.
        return ACCOUNTING_UNCONFIRMED, f"{type(exc).__name__}: {exc}"
