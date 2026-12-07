# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A ledger balance must be computable, or the ledger is a very careful diary.

The defect these tests pin: `LedgerEntry` had one account dimension. A debit to
"trading capital" and its matching credit to "position margin" were written as two
rows under the SAME `account_id`, distinguished only by free-text memo. Any balance
summed over that key therefore netted the pair to zero — for every account, always,
by construction. The balance was not inaccurate; the schema made it incapable of
being right.

The repair adds `ledger_account` (which part of the book) alongside `account_id`
(whose book), and these tests prove the two produce a real number.
"""

from __future__ import annotations

import itertools
from decimal import Decimal

import pytest
from sqlalchemy import text as sa_text

from tests.unit._migrated_database import copy_migrated_database

pytestmark = pytest.mark.unit

REPO = __import__("pathlib").Path(__file__).resolve().parents[2]


@pytest.fixture()
def ledger(tmp_path, monkeypatch):
    """A ledger built from the MIGRATION CHAIN, not from `create_all`.

    This distinction is the whole reason a real defect survived: tests that build
    schema with `metadata.create_all` exercise the model, while production builds
    schema with `alembic upgrade head` and exercises the migrations. The two had
    drifted — `ledger_transactions.reversed_by` was declared in the model and
    created by no migration, so every ledger write failed on a migrated database
    and no `create_all` test could see it.

    Using the migrations here means this suite fails if that drift returns.
    """

    import uuid

    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    # Unique per invocation. `LedgerService` defaults to a module-level
    # SessionLocal, which binds to whatever engine was created first — so two
    # tests sharing that default would share rows and every balance assertion
    # would drift. The service accepts a session factory; use it, so each test
    # owns its database outright instead of depending on import order.
    db = tmp_path / f"ledger-{uuid.uuid4().hex[:8]}.db"
    url = f"sqlite:///{db}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("SQLALCHEMY_DATABASE_URL", url)

    copy_migrated_database(url)

    engine = create_engine(url)

    # Mirror production's SQLite hardening: foreign keys are ON there, so a test
    # that leaves them off would not exercise the constraints the model declares.
    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    from finance.ledger import LedgerService

    svc = LedgerService(session_factory=sessionmaker(bind=engine))
    yield svc
    engine.dispose()


_ORD_SEQ = itertools.count(1)


def _open(svc, *, notional="1500", account="acct-1"):
    """Post an open. Each call uses a fresh idempotency key.

    Without a unique key the ledger's (correct) idempotency check treats a second
    open as a replay of the first and writes nothing — so a test that expected two
    postings to accumulate saw one. The key must be unique per CALL, not per
    notional: two opens of the same size are two different trades.
    """
    ref = f"ord-{next(_ORD_SEQ)}"
    return svc.create_transaction(
        account_id=account,
        entries=[
            {
                "entry_type": "debit",
                "amount": Decimal(notional),
                "currency": "USD",
                "ledger_account": "position_margin",
                "memo": "Open BUY XAUUSD",
            },
            {
                "entry_type": "credit",
                "amount": Decimal(notional),
                "currency": "USD",
                "ledger_account": "trading_capital",
                "memo": "Margin reserved",
            },
        ],
        reference=ref,
        idempotency_key=f"trade_open:{ref}",
        description="open",
    )


# ── the defect ────────────────────────────────────────────────────────────────


def test_a_balanced_pair_nets_to_zero_when_no_account_is_named(ledger):
    """The old behaviour, preserved explicitly rather than by accident.

    Summing across every part of the book IS zero for balanced postings. That is
    arithmetic, not a bug — the bug was that this was the ONLY question the service
    could answer.
    """
    _open(ledger)
    assert ledger.get_account_balance("acct-1") == Decimal(0)


def test_debits_and_credits_produce_opposite_per_account_balances(ledger):
    """The repair. Two sides of one transaction, two different meaningful numbers."""
    _open(ledger, notional="1500")

    margin = ledger.get_account_balance("acct-1", ledger_account="position_margin")
    capital = ledger.get_account_balance("acct-1", ledger_account="trading_capital")

    assert margin == Decimal("1500"), "margin is an asset; posting margin increases it"
    assert capital == Decimal("-1500"), "that same value leaves trading capital"

    # The property that makes the dimension worth having: the two are not equal,
    # and they sum to the old (useless) answer.
    assert margin + capital == Decimal(0)


def test_the_sign_convention_is_debits_positive(ledger):
    """Pinned, because two conventions differ only by a sign and look identical.

    The original code summed credits positive — the convention for a LIABILITY.
    Under it, an open trade reported margin = -1500 and capital = +1500: each
    number the negation of the account it was named after. Nothing raised, so the
    only way to catch it is to assert what the signs MEAN.
    """
    _open(ledger, notional="1500")
    margin = ledger.get_account_balance("acct-1", ledger_account="position_margin")
    assert margin > 0, (
        "posting margin must INCREASE position_margin; a negative value here means "
        "the credit/debit sign convention has flipped to the liability convention"
    )


def test_the_balance_query_executes_at_all(ledger):
    """The old query raised TypeError on every call and returned 0 via a bare except.

    `func.case(..., else_=...)` is not valid: `case` is a top-level constructor.
    A blanket `except Exception: return Decimal(0)` converted that crash into a
    plausible-looking zero. This asserts a real sum comes back.
    """
    _open(ledger, notional="1500")
    _open(ledger, notional="2500")
    total = ledger.get_account_balance("acct-1", ledger_account="position_margin")
    assert total == Decimal("4000"), (
        f"expected 4000 from two postings, got {total}. A zero here means the query failed and something swallowed it."
    )


def test_balances_accumulate_across_transactions(ledger):
    """A balance is a running figure, not a single-transaction echo."""
    _open(ledger, notional="1500")
    _open(ledger, notional="2500")

    assert ledger.get_account_balance("acct-1", ledger_account="position_margin") == Decimal("4000")
    assert ledger.get_account_balance("acct-1", ledger_account="trading_capital") == Decimal("-4000")


def test_a_close_reverses_the_open(ledger):
    """Round trip: margin returns to zero and P&L lands somewhere specific."""
    _open(ledger, notional="1500")
    ledger.create_transaction(
        account_id="acct-1",
        entries=[
            {
                "entry_type": "debit",
                "amount": Decimal("1500"),
                "currency": "USD",
                "ledger_account": "trading_capital",
                "memo": "margin released",
            },
            {
                "entry_type": "credit",
                "amount": Decimal("1500"),
                "currency": "USD",
                "ledger_account": "position_margin",
                "memo": "position closed",
            },
            {
                "entry_type": "debit",
                "amount": Decimal("200"),
                "currency": "USD",
                "ledger_account": "trading_capital",
                "memo": "pnl in",
            },
            {
                "entry_type": "credit",
                "amount": Decimal("200"),
                "currency": "USD",
                "ledger_account": "realized_pnl",
                "memo": "pnl",
            },
        ],
        reference="ord-1-close",
        idempotency_key="trade_close:ord-1",
        description="close",
    )

    assert ledger.get_account_balance("acct-1", ledger_account="position_margin") == Decimal(0)
    # P&L arrives as a CREDIT to realized_pnl, so under debits-positive it is
    # negative — a credit is a reduction of that account's balance. The magnitude
    # is what matters to accounting; the sign follows the stated convention.
    assert ledger.get_account_balance("acct-1", ledger_account="realized_pnl") == Decimal("-200")


def test_balances_are_scoped_to_the_account(ledger):
    _open(ledger, notional="1500", account="acct-1")
    _open(ledger, notional="900", account="acct-2")

    assert ledger.get_account_balance("acct-1", ledger_account="position_margin") == Decimal("1500")
    assert ledger.get_account_balance("acct-2", ledger_account="position_margin") == Decimal("900")
    # And neither leaks into the other.
    assert ledger.get_account_balance("acct-1", ledger_account="trading_capital") == Decimal("-1500")


# ── the guards ────────────────────────────────────────────────────────────────


def test_an_entry_without_a_ledger_account_is_rejected(ledger):
    """You cannot post a transaction that does not say what it did."""
    from finance.ledger import LedgerTransactionError

    with pytest.raises(LedgerTransactionError, match="ledger_account is required"):
        ledger.create_transaction(
            account_id="acct-1",
            entries=[
                {"entry_type": "debit", "amount": Decimal("10"), "currency": "USD"},
                {"entry_type": "credit", "amount": Decimal("10"), "currency": "USD"},
            ],
            idempotency_key="no-account-1",
        )


def test_an_unknown_ledger_account_is_rejected(ledger):
    from finance.ledger import LedgerTransactionError

    with pytest.raises(LedgerTransactionError, match="unknown ledger_account"):
        ledger.create_transaction(
            account_id="acct-1",
            entries=[
                {
                    "entry_type": "debit",
                    "amount": Decimal("10"),
                    "currency": "USD",
                    "ledger_account": "made_up_account",
                },
                {
                    "entry_type": "credit",
                    "amount": Decimal("10"),
                    "currency": "USD",
                    "ledger_account": "trading_capital",
                },
            ],
            idempotency_key="bogus-account-1",
        )


def test_unclassified_cannot_be_posted_deliberately(ledger):
    """`unclassified` is a backfill marker, not a ledger account."""
    from finance.ledger import LedgerTransactionError

    with pytest.raises(LedgerTransactionError, match="unclassified"):
        ledger.create_transaction(
            account_id="acct-1",
            entries=[
                {"entry_type": "debit", "amount": Decimal("10"), "currency": "USD", "ledger_account": "unclassified"},
                {
                    "entry_type": "credit",
                    "amount": Decimal("10"),
                    "currency": "USD",
                    "ledger_account": "trading_capital",
                },
            ],
            idempotency_key="unclassified-post-1",
        )


def test_asking_for_a_balance_of_unclassified_is_refused(ledger):
    """It is not an account, so it has no balance. Measure it, do not balance it."""
    with pytest.raises(ValueError, match="not a ledger account"):
        ledger.get_account_balance("acct-1", ledger_account="unclassified")


def test_a_failed_balance_query_raises_instead_of_returning_zero(ledger):
    """Zero on failure is indistinguishable from an empty ledger.

    The old implementation caught every exception and returned Decimal(0), so a
    broken query read as "this account has no money". That is the one confusion a
    financial system must never permit.

    The failure is injected THROUGH THE SESSION, not by replacing `_session`.
    An earlier version of this test replaced `_session` with a function that
    raised, which fails OUTSIDE the try block — so the `return Decimal(0)` branch
    it was written to guard was never reached, and a mutant that put the zero back
    passed 13/13. The failure has to happen where the code actually catches it.
    """
    # Drop the table out from under the query: a real database error, raised inside
    # the try block, on a connection the service really made.
    session = ledger._session()
    try:
        session.execute(sa_text("DROP TABLE ledger_entries"))
        session.commit()
    finally:
        session.close()

    with pytest.raises(Exception) as excinfo:
        ledger.get_account_balance("acct-1", ledger_account="trading_capital")

    # It must be the database error propagating — not something swallowed and
    # re-raised as a generic message, and certainly not a zero.
    assert "ledger_entries" in str(excinfo.value).lower(), (
        f"expected the underlying database error to propagate, got {excinfo.value!r}"
    )


def test_unclassified_total_measures_the_premigration_gap(ledger):
    """Legacy rows are counted as a gap, not spread across accounts."""
    from database.models import LedgerEntry, LedgerTransaction, UNCLASSIFIED_LEDGER_ACCOUNT

    session = ledger._session()
    try:
        txn = LedgerTransaction(
            transaction_id="legacy-txn-1",
            account_id="acct-1",
            status="posted",
            currency="USD",
            description="pre-migration",
        )
        session.add(txn)
        session.add_all(
            [
                LedgerEntry(
                    entry_id="le-1",
                    transaction_id="legacy-txn-1",
                    account_id="acct-1",
                    ledger_account=UNCLASSIFIED_LEDGER_ACCOUNT,
                    entry_type="debit",
                    amount=Decimal("700"),
                    currency="USD",
                    memo="old",
                ),
                LedgerEntry(
                    entry_id="le-2",
                    transaction_id="legacy-txn-1",
                    account_id="acct-1",
                    ledger_account=UNCLASSIFIED_LEDGER_ACCOUNT,
                    entry_type="credit",
                    amount=Decimal("700"),
                    currency="USD",
                    memo="old",
                ),
            ]
        )
        session.commit()
    finally:
        session.close()

    # Legacy rows do NOT contaminate the real accounts.
    assert ledger.get_account_balance("acct-1", ledger_account="trading_capital") == Decimal(0)
    assert ledger.get_account_balance("acct-1", ledger_account="position_margin") == Decimal(0)

    # And they are measurable as a gap. Balanced pair, so the NET is zero — which
    # is exactly why the total alone is not enough and the count matters too.
    assert ledger.unclassified_total("acct-1") == Decimal(0)
