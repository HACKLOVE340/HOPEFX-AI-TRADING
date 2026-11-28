# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One account, one book — however the caller spells the account.

Three call sites named the same account three ways: the REST route the user id,
the executor a broker account id or the literal "default", reconciliation
whatever the broker reported. The ledger keys account_id as a STRING, so all
three "worked" and quietly created three books for one trader; trades.account_id
is an INTEGER FK, so the same three strings resolved to a row, a different row
and nothing at all.

Every writer now canonicalises through `finance.account_identity`. These tests
pin the properties that make that worth having:

* every alias of one account resolves to the SAME ledger string;
* an ambiguous identity (one user, several accounts) is REFUSED rather than
  guessed, because posting to whichever row the planner returned is a silent
  misposting;
* an unknown identity is unresolved, never defaulted to a shared bucket.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.unit

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture()
def session(tmp_path):
    url = f"sqlite:///{tmp_path / 'identity.db'}"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPO,
        env=dict(os.environ, DATABASE_URL=url),
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr[-800:]
    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def _fk(dbapi_conn, _rec):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    db = sessionmaker(bind=engine)()
    try:
        yield db
    finally:
        db.close()


def _user(db, *, user_id):
    """A real `users` row: `accounts.user_id` is a FK and FK enforcement is ON."""
    from database.user_models import User

    _existing = db.query(User).filter(User.id == user_id).first()
    if _existing is not None:
        return _existing
    row = User(
        id=user_id,
        email=f"{user_id}@example.test",
        username=user_id,
        hashed_password="x",
    )
    db.add(row)
    db.commit()
    return row


def _account(db, *, account_id, user_id):
    from database.models import Account

    _user(db, user_id=user_id)
    row = Account(
        account_id=account_id, user_id=user_id, broker="paper", balance=0.0, equity=0.0
    )
    db.add(row)
    db.commit()
    return row


def test_every_alias_of_one_account_resolves_to_the_same_ledger_string(session):
    from finance.account_identity import resolve_account_identity

    row = _account(session, account_id="acct-wayne-01", user_id="user-wayne")

    by_string = resolve_account_identity(session, "acct-wayne-01")
    by_pk = resolve_account_identity(session, str(row.id))
    by_pk_int = resolve_account_identity(session, row.id)
    by_user = resolve_account_identity(session, "user-wayne")

    for identity in (by_string, by_pk, by_pk_int, by_user):
        assert identity.resolved, identity.reason
        assert identity.ledger_account == "acct-wayne-01", (
            f"an alias resolved to {identity.ledger_account!r}, which is a different book"
        )
        assert identity.account_pk == row.id


def test_an_ambiguous_identity_is_refused_rather_than_guessed(session):
    """One user, two accounts: picking either one is a misposting, not a default."""
    from finance.account_identity import resolve_account_identity

    _account(session, account_id="acct-a", user_id="user-two-books")
    _account(session, account_id="acct-b", user_id="user-two-books")

    identity = resolve_account_identity(session, "user-two-books")

    assert not identity.resolved
    assert identity.ledger_account is None
    assert identity.account_pk is None
    assert "ambiguous" in (identity.reason or "")

    # And a caller that MUST have an account is stopped, not handed a guess.
    with pytest.raises(LookupError):
        identity.require()


def test_an_unknown_identity_never_defaults_to_a_shared_bucket(session):
    """`"default"` used to be a real ledger account for every unattributed fill."""
    from finance.account_identity import LEGACY_DEFAULT, resolve_account_identity

    identity = resolve_account_identity(session, LEGACY_DEFAULT)
    assert not identity.resolved, (
        "the legacy 'default' spelling resolved to an account; unattributed fills would share one book"
    )
    assert identity.ledger_account is None

    empty = resolve_account_identity(session, None)
    assert not empty.resolved
    assert "no account identity" in (empty.reason or "")


def test_two_spellings_of_one_account_are_recognised_as_the_same_book(session):
    """The check reconciliation needs: not string equality, book equality."""
    from finance.account_identity import same_book

    row = _account(session, account_id="acct-x", user_id="user-x")

    assert same_book(session, "acct-x", str(row.id))
    assert same_book(session, "acct-x", "user-x")
    # Genuinely different accounts must not be conflated.
    other = _account(session, account_id="acct-y", user_id="user-y")
    assert not same_book(session, "acct-x", "acct-y")
    assert not same_book(session, str(row.id), str(other.id))


def test_a_fill_posts_under_the_canonical_string_whatever_alias_it_is_given(tmp_path):
    """End to end: the writer canonicalises, so the book has one spelling.

    This is the property that was broken. The same fill written under a user id
    and under an account id used to land in two different books, and a balance
    computed for either one omitted the other.
    """
    from decimal import Decimal

    from sqlalchemy import create_engine as _ce
    from sqlalchemy.orm import sessionmaker as _sm

    url = f"sqlite:///{tmp_path / 'post.db'}"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPO,
        env=dict(os.environ, DATABASE_URL=url),
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr[-800:]

    engine = _ce(url)

    @event.listens_for(engine, "connect")
    def _fk(dbapi_conn, _rec):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    sf = _sm(bind=engine)
    db = sf()
    try:
        from database.models import Account
        from finance.account_identity import resolve_account_identity
        from finance.fill_posting import record_fill_in_one_transaction
        from finance.ledger import LedgerService

        from database.user_models import User

        db.add(
            User(
                id="user-canon",
                email="user-canon@example.test",
                username="user-canon",
                hashed_password="x",
            )
        )
        db.commit()
        account = Account(
            account_id="acct-canon", user_id="user-canon", broker="paper", balance=0.0, equity=0.0
        )
        db.add(account)
        db.commit()

        service = LedgerService(session_factory=sf)
        service.create_transaction(
            account_id="acct-canon",
            idempotency_key="dep-canon",
            entries=[
                {"entry_type": "debit", "amount": Decimal("100000"), "ledger_account": "deposits"},
                {"entry_type": "credit", "amount": Decimal("100000"), "ledger_account": "trading_capital"},
            ],
        )

        # Post the SAME logical account by its user id — an alias, not the
        # canonical string.
        state, error = record_fill_in_one_transaction(
            order_ref="o-alias",
            account_id="user-canon",
            symbol="XAUUSD",
            side="BUY",
            quantity=1.0,
            price=1500.0,
            session_factory=sf,
        )
        assert state == "posted", error

        # Whatever the alias, the posting and the FK both name the one account.
        identity = resolve_account_identity(db, "acct-canon")
        assert identity.resolved
        balance = service.get_account_balance(identity.ledger_account, ledger_account="chk_sum")
        assert balance is not None  # the call succeeds on the canonical string

        from database.models import Trade

        trade = db.query(Trade).filter(Trade.client_order_id == "o-alias").first()
        assert trade is not None, "the fill row was not written"
        assert trade.account_id == account.id, (
            f"the trade points at account {trade.account_id}, not the canonical row {account.id}"
        )
    finally:
        db.close()
