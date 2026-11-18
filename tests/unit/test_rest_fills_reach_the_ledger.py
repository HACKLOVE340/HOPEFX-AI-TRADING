# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One spec of postings, shared by both execution routes.

The defect this pins: the REST order route placed orders, recorded positions,
broadcast fills, sent notifications, incremented metrics and returned
`status: success` — and never wrote a ledger entry. The executor route did. So
the same trade, placed two different ways, produced two different books, and
only one of them existed.

These tests exercise the bridge against a REAL migrated SQLite database rather
than a mock, because the thing worth proving is that the postings balance and
that the resulting balances mean something. A mock would agree with any
arithmetic I wrote.
"""

from __future__ import annotations

import os
import subprocess
import sys
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.unit

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture()
def ledger(tmp_path, monkeypatch):
    """A database built by the REAL migration chain, plus a LedgerService on it."""
    db = tmp_path / "books.db"
    url = f"sqlite:///{db}"
    env = dict(os.environ, DATABASE_URL=url)
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPO,
        env=env,
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, f"migration failed: {result.stderr[-800:]}"

    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def _fk(dbapi_conn, _rec):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    from finance.ledger import LedgerService

    return LedgerService(session_factory=sessionmaker(bind=engine))


def _post(ledger, **kw):
    from finance.posting_spec import post_fill

    args = {
        "order_ref": "ord-1",
        "account_id": "trader-1",
        "symbol": "XAUUSD",
        "side": "BUY",
        "quantity": 1.0,
        "price": 1500.0,
        "entry_type": "trade_open",
    }
    args.update(kw)
    return post_fill(service=ledger, **args)


# ── the postings balance ─────────────────────────────────────────────────────

def test_an_open_post_reserves_margin_and_nets_to_zero(ledger):
    state, error = _post(ledger)
    assert state == "posted", error
    margin = ledger.get_account_balance("trader-1", ledger_account="position_margin")
    capital = ledger.get_account_balance("trader-1", ledger_account="trading_capital")
    assert margin == Decimal("1500"), "margin reserved on open is debit-normal"
    assert capital == Decimal("-1500"), "capital is the wash account"
    assert margin + capital == 0, "the pair must balance"


def test_a_close_releases_margin_and_books_profit(ledger):
    _post(ledger, order_ref="o1")
    state, error = _post(
        ledger, order_ref="o2", entry_type="trade_close", realized_pnl=200.0
    )
    assert state == "posted", error
    assert ledger.get_account_balance("trader-1", ledger_account="position_margin") == 0
    # Credit-normal: a profit is a credit, so the balance is negative.
    assert ledger.get_account_balance("trader-1", ledger_account="realized_pnl") == Decimal("-200")


def test_a_loss_is_a_debit_to_realized_pnl(ledger):
    _post(ledger, order_ref="o1")
    state, error = _post(
        ledger, order_ref="o2", entry_type="trade_close", realized_pnl=-200.0
    )
    assert state == "posted", error
    assert ledger.get_account_balance("trader-1", ledger_account="realized_pnl") == Decimal("200")


def test_commission_is_booked_as_a_cost(ledger):
    _post(ledger, order_ref="o1")
    state, error = _post(
        ledger, order_ref="o2", entry_type="trade_close", realized_pnl=0.0, commission=15.0
    )
    assert state == "posted", error
    assert ledger.get_account_balance("trader-1", ledger_account="commission") == Decimal("15")


def test_every_posted_transaction_is_balanced(ledger):
    """No posting may leave the book out of balance, whatever the inputs."""
    _post(ledger, order_ref="a")
    _post(ledger, order_ref="b", quantity=2.0, price=1600.0)
    _post(ledger, order_ref="c", entry_type="trade_close", realized_pnl=-75.5, commission=3.2)
    # Sum over every account must be zero for balanced double-entry.
    total = sum(
        ledger.get_account_balance("trader-1", ledger_account=acct)
        for acct in (
            "trading_capital",
            "position_margin",
            "realized_pnl",
            "commission",
            "fees",
            "deposits",
            "withdrawals",
        )
    )
    assert total == 0, f"the book is out of balance by {total}"


def test_a_close_releases_the_margin_it_reserved(ledger):
    """Margin is reserved at the ENTRY price and must be released at that price.

    Releasing at the exit price looks harmless and is not. The difference lands
    in the wash account and never reaches realized_pnl, so the same profit is
    counted twice: once as released margin, once as booked P&L. On a real
    ledger, open 1 @ 1500 then close 1 @ 1550 with +50 P&L left margin at -50
    instead of 0 and free balance permanently wrong by the size of the move.
    """
    _post(ledger, order_ref="o1", price=1500.0)
    state, error = _post(
        ledger, order_ref="o1", entry_type="trade_close", price=1550.0,
        entry_price=1500.0, realized_pnl=50.0,
    )
    assert state == "posted", error
    assert ledger.get_account_balance("trader-1", ledger_account="position_margin") == 0, (
        "margin was not released at the notional it was reserved at"
    )


def test_the_profit_is_counted_once_not_twice(ledger):
    """End to end: deposit 100,000, +50 profit, 2 commission leaves 100,048."""
    from finance.reconciliation import ledger_account_figures

    ledger.create_transaction(
        account_id="trader-1",
        idempotency_key="dep",
        entries=[
            {"entry_type": "debit", "amount": Decimal("100000"), "ledger_account": "deposits"},
            {"entry_type": "credit", "amount": Decimal("100000"), "ledger_account": "trading_capital"},
        ],
    )
    _post(ledger, order_ref="o1", price=1500.0)
    _post(ledger, order_ref="o1", entry_type="trade_close", price=1550.0,
          entry_price=1500.0, realized_pnl=50.0, commission=2.0)

    figures = ledger_account_figures("trader-1", service=ledger)
    assert figures["equity"] == Decimal("100048")
    assert figures["balance"] == Decimal("100048"), "nothing is open, so all equity is free"
    assert figures["margin_used"] == 0


# ── idempotency ──────────────────────────────────────────────────────────────

def test_replaying_the_same_fill_does_not_double_post(ledger):
    """A lost response and a retry must not create two margin reservations."""
    _post(ledger, order_ref="same")
    _post(ledger, order_ref="same")  # a replay
    assert ledger.get_account_balance("trader-1", ledger_account="position_margin") == Decimal("1500")


def test_distinct_partial_fills_post_separately(ledger):
    """Real fills that share an order must carry distinct refs, and then both count."""
    _post(ledger, order_ref="part-1", quantity=0.4)
    _post(ledger, order_ref="part-2", quantity=0.6)
    assert ledger.get_account_balance("trader-1", ledger_account="position_margin") == Decimal("1500")


# ── refusals carry a reason ──────────────────────────────────────────────────

def test_a_zero_notional_fill_is_refused_not_posted(ledger):
    """A zero-value row reconciles against nothing; it must not enter the book."""
    state, error = _post(ledger, price=0.0)
    assert state == "unconfirmed"
    assert error and "zero notional" in error
    assert ledger.get_account_balance("trader-1", ledger_account="position_margin") == 0


def test_a_ledger_failure_returns_unconfirmed_with_the_reason(ledger, monkeypatch):
    """The caller must learn the books do not contain this fill."""
    def boom(*_a, **_k):
        raise RuntimeError("disk full")

    monkeypatch.setattr(ledger, "create_transaction", boom)
    state, error = _post(ledger)
    assert state == "unconfirmed"
    assert "disk full" in (error or "")


# ── both routes go through it ────────────────────────────────────────────────

def test_the_rest_route_posts_to_the_ledger():
    """The route that never wrote a ledger entry now does."""
    import inspect

    from api import trading

    src = inspect.getsource(trading._record_fill)
    assert "record_fill_in_one_transaction" in src or "post_fill" in src, (
        "the REST fill path does not post to the ledger"
    )
    assert '"accounting_state"' in src, "the response must say whether the books recorded it"
    assert '"accounting_error"' in src


def test_the_executor_posts_through_the_same_bridge():
    """Two implementations of one set of postings is how books diverge."""
    import inspect

    from execution.trade_executor import TradeExecutor

    src = inspect.getsource(TradeExecutor._post_trade_to_ledger)
    # The executor now uses the ATOMIC writer, which itself calls the shared
    # spec — one definition of the postings, reached through one boundary.
    assert (
        "record_fill_in_one_transaction" in src or "post_fill" in src
    ), "the executor posts nothing"
    assert "LedgerService()" not in src, "the executor still holds its own posting code"


def test_the_response_does_not_dress_an_unbooked_fill_as_fully_successful():
    """`status` describes the broker; accounting is reported separately."""
    import inspect

    from api import trading

    src = inspect.getsource(trading._record_fill)
    # The broker status must not be silently downgraded...
    assert '"success" if result_status == "filled"' in src
    # ...but an unbooked fill must be visibly distinguishable.
    assert '("posted" if accounting_state == "posted" else "unconfirmed")' in src
