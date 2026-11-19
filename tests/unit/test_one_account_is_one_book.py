"""One trader kept three books, and every one of them balanced.

`finance/account_identity.py` was written for exactly this: three call sites named
the same account three ways — the REST route passed the user's id, the executor
passed `broker.account_id` or the literal "default", reconciliation passed whatever
the broker reported — so one trader got three ledgers. `fill_posting` calls the
resolver. Nothing else had to.

Measured against a real migrated database, one seeded account
(`account_id='ACCT-A'`, `pk=1`, `user_id='user-77'`) and the same fill posted under
each of the three spellings:

    post_fill('ACCT-A'): ok
    post_fill('1'):      ok
    post_fill('user-77'):ok
    distinct ledger books: ['1', 'ACCT-A', 'user-77']
    per-book net:          {'1': 4000, 'ACCT-A': 4000, 'user-77': 4000}

One 10,000 balance, three books of 4,000 each. Every book balances internally, so
no reconciliation over any one of them can detect the split — `find_unresolved_fills`
for "ACCT-A" reports clean while two thirds of the account's activity sits in books
it never reads. That is worse than an error: an error gets fixed.

Resolution now happens in `LedgerService.create_transaction`, which is the chokepoint
every posting passes through, rather than in whichever callers remembered.

    distinct ledger books: ['ACCT-A']
    per-book net:          {'ACCT-A': '12000'}

`--id F274`
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


@pytest.fixture()
def ledger_db(tmp_path, monkeypatch):
    """A migrated database with the ledger module pointed at it."""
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

    sf = sessionmaker(bind=engine)
    # `LedgerService._session` imports SessionLocal inside the method (deliberately:
    # the module stays importable without a database), so the patch goes on the
    # module the import reads from, not on finance.ledger.
    import database.connection as connection_module

    monkeypatch.setattr(connection_module, "SessionLocal", sf)
    monkeypatch.setenv("DATABASE_URL", url)
    return sf


@pytest.fixture()
def account(ledger_db):
    """The account every test names three different ways."""
    from database.models import Account

    session = ledger_db()
    row = Account(
        account_id="ACCT-A",
        user_id="user-77",
        balance=10000.0,
        equity=10000.0,
        currency="USD",
        account_name="Main",
        broker="paper",
    )
    session.add(row)
    session.commit()
    pk = row.id
    session.close()
    return {"canonical": "ACCT-A", "pk": str(pk), "user_id": "user-77"}


def _post(account_id: str, ref: str):
    from finance.posting_spec import post_fill

    return post_fill(
        order_ref=ref,
        account_id=account_id,
        symbol="XAUUSD",
        side="BUY",
        quantity=1,
        price=2000,
        entry_type="trade_open",
    )


def _books(sf) -> list[str]:
    session = sf()
    try:
        rows = session.execute(
            text("select distinct account_id from ledger_transactions")
        ).fetchall()
        return sorted(str(r[0]) for r in rows)
    finally:
        session.close()


# ---------------------------------------------------------------------------
# The defect
# ---------------------------------------------------------------------------


def test_every_spelling_of_one_account_lands_in_one_book(ledger_db, account):
    """This is the whole finding. Before: three books. After: one."""
    _post(account["canonical"], "ord-canonical")
    _post(account["pk"], "ord-by-pk")
    _post(account["user_id"], "ord-by-user")

    assert _books(ledger_db) == ["ACCT-A"], (
        "one trader's fills were split across several books; each balances on its own, "
        "so no single-book reconciliation can see the split"
    )


def test_the_split_is_visible_in_the_balance(ledger_db, account):
    """The money test: three 4,000 books, or one 12,000 book."""
    for ident, ref in (
        (account["canonical"], "r1"),
        (account["pk"], "r2"),
        (account["user_id"], "r3"),
    ):
        _post(ident, ref)

    session = ledger_db()
    try:
        # Margin is debited on an open, so the total is what was reserved.
        total = session.execute(
            text("select sum(amount) from ledger_entries where account_id = 'ACCT-A'")
        ).scalar()
        rows = session.execute(
            text("select account_id, sum(amount) from ledger_entries group by account_id")
        ).fetchall()
    finally:
        session.close()

    assert len(rows) == 1, f"the balance is spread across {len(rows)} books: {rows}"
    assert float(total) == 12000.0, total


def test_a_replay_under_another_spelling_does_not_double_post(ledger_db, account):
    """Idempotency must survive the alias, or resolving the alias creates duplicates."""
    _post(account["canonical"], "ord-twice")
    second = _post(account["pk"], "ord-twice")

    # post_fill returns (status, detail) on some paths and a dict on others; the
    # assertion that matters is the row count.
    session = ledger_db()
    try:
        count = session.execute(
            text("select count(*) from ledger_transactions where account_id = 'ACCT-A'")
        ).scalar()
    finally:
        session.close()
    assert count == 1, f"a replay under an alias posted {count} times"
    assert second is not None


# ---------------------------------------------------------------------------
# What it must NOT do
# ---------------------------------------------------------------------------


def test_an_ambiguous_user_id_is_not_resolved_to_a_guess(ledger_db):
    """Two accounts for one user: picking either would silently post to the wrong one."""
    from database.models import Account

    session = ledger_db()
    for name in ("ACCT-A1", "ACCT-B1"):
        session.add(
            Account(
                account_id=name,
                user_id="u9",
                balance=1.0,
                equity=1.0,
                currency="USD",
                account_name=name,
                broker="paper",
            )
        )
    session.commit()
    session.close()

    _post("u9", "ord-ambiguous")

    # Neither real account was chosen. The fill landed under the literal string,
    # which is visibly wrong and reconcilable — as opposed to invisibly wrong.
    assert "ACCT-A1" not in _books(ledger_db)
    assert "ACCT-B1" not in _books(ledger_db)


def test_the_warning_names_the_unresolvable_account(ledger_db, caplog):
    """A bad book has to be findable. A silent one is the original defect."""
    import logging

    with caplog.at_level(logging.WARNING):
        _post("no-such-account", "ord-unknown")

    messages = [rec.getMessage() for rec in caplog.records]
    assert any("NON-CANONICAL" in m for m in messages), messages
    assert any("no-such-account" in m for m in messages), (
        f"the warning does not name the account, so it cannot be found: {messages}"
    )


def test_an_unresolved_account_still_posts(ledger_db):
    """Stranding a real fill is worse than a visible bad book.

    An unposted fill is recoverable through reconciliation; a fill that raised here
    would leave the venue having executed something the books never heard about.
    """
    _post("mystery", "ord-strand")
    assert _books(ledger_db) == ["mystery"]


def test_resolution_does_not_rewrite_an_already_canonical_account(ledger_db, account):
    """The common path must be a no-op, not a rename that looks like a fix."""
    _post(account["canonical"], "ord-plain")
    session = ledger_db()
    try:
        row = session.execute(
            text("select account_id from ledger_transactions")
        ).fetchone()
    finally:
        session.close()
    assert row[0] == "ACCT-A"


def test_the_identity_module_is_actually_called_by_the_ledger():
    """A guard nobody calls is a comment.

    Pins the wiring rather than the behaviour: the previous version of this problem
    was a resolver that existed, was correct, and was called by one of five writers.
    """
    source = (REPO / "finance" / "ledger.py").read_text()
    assert "resolve_account_identity" in source, (
        "LedgerService no longer resolves account identity, so any caller that forgets "
        "can recreate a second book for the same trader"
    )
