# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The one place a fill becomes a ledger transaction.

Why this module exists
----------------------
There were two execution routes and only one of them kept books.

`TradeExecutor` posts every fill through `_post_trade_to_ledger` — a balanced
double-entry pair, a deterministic idempotency key derived from the order
reference, an explicit ledger account on every line. The REST route
(`api/trading.py:place_order` -> `_record_fill`) called the broker, recorded a
position, broadcast a fill, sent a push, incremented metrics and returned
`status: success`. It never wrote to the ledger. Not "wrote and swallowed the
error" — never wrote. A caller using REST therefore accumulated fills, positions
and dashboards with no double-entry book behind any of it, and nothing in the
response said so.

Duplicating the postings in a second module would fix today and drift tomorrow,
so both routes call this. A spec of the postings lives here once.

What it is not
--------------
It is not a transaction boundary. The broker has already filled by the time this
runs, so a failure here cannot un-execute anything. It returns the accounting
state so the caller can report it honestly; the same-transaction design is a
separate, larger change (own the local fill record before the broker call).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

ACCOUNTING_POSTED = "posted"
ACCOUNTING_UNCONFIRMED = "unconfirmed"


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
    service: Any = None,
) -> tuple[str, str | None]:
    """Post one fill to the authoritative ledger. Returns (state, error|None).

    Every line names the PART of the book it moves. Without that dimension the
    pair still balances — both rows carry the same `account_id` — and a balance
    over the account sums to zero however much was traded.

    `position_margin` is debit-normal: margin reserved on open, released on
    close. `trading_capital` is the wash account every posting balances against.
    `realized_pnl` is credit-normal, so a profit is a credit and a loss is a
    debit. Commission is a cost: debited to `commission`, credited from capital.

    The idempotency key is derived from (entry_type, order_ref), so replaying a
    fill whose response was lost cannot double-post it. A genuinely separate
    partial fill must carry a distinct order reference — silently reusing one
    reference for two real fills would understate the book, which is why the
    caller builds `order_ref` rather than this function inventing one.
    """
    try:
        if service is None:
            from finance.ledger import LedgerService

            service = LedgerService()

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
            idem = f"trade_open:{order_ref}"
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
            idem = f"trade_close:{order_ref}"
            desc = f"Trade close: {symbol} x{quantity} @ {price}"

        service.create_transaction(
            account_id=account_id,
            entries=entries,
            reference=order_ref,
            idempotency_key=idem,
            description=desc,
            created_by="execution",
        )
        return ACCOUNTING_POSTED, None
    except Exception as exc:
        # Deliberately broad: a financial post can fail in the ledger, in the DB,
        # in the Decimal conversion or in an import, and every one of those means
        # the same thing to the caller. Returning the reason is the contract; the
        # one thing this must never do is return as though it worked.
        return ACCOUNTING_UNCONFIRMED, f"{type(exc).__name__}: {exc}"
