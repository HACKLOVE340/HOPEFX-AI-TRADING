"""D3: the double-entry ledger never recorded a trade on a database that enforces foreign keys.

`LedgerService.create_transaction` added the `LedgerTransaction` and its
`LedgerEntry` rows to one session with no ORM relationship between them, so the
unit of work was free to INSERT an entry before the transaction it references.
SQLite with `PRAGMA foreign_keys=ON` (and PostgreSQL, where the FK is always
enforced) refuses that: `FOREIGN KEY constraint failed` on `ledger_entries`,
every paper open came back `accounting_state: "unconfirmed"`.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.unit


def _factory(tmp_path):
    from database.models import Base

    engine = create_engine(f"sqlite:///{tmp_path / 'ledger.sqlite3'}")

    @event.listens_for(engine, "connect")
    def _fk(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine)


def _entries():
    return [
        {"entry_type": "debit", "amount": Decimal("10"), "ledger_account": "position_margin", "currency": "USD"},
        {"entry_type": "credit", "amount": Decimal("10"), "ledger_account": "trading_capital", "currency": "USD"},
    ]


def test_a_balanced_transaction_posts_with_foreign_keys_enforced(tmp_path):
    from finance.ledger import LedgerService

    engine, factory = _factory(tmp_path)
    out = LedgerService(factory).create_transaction(
        account_id="paper-u1", reference="ord-1", idempotency_key="trade_open:ord-1:1.0", entries=_entries()
    )
    assert out["status"] == "posted"
    with engine.connect() as conn:
        assert conn.execute(text("select count(*) from ledger_entries")).scalar() == 2


def test_it_also_posts_inside_a_caller_owned_session(tmp_path):
    from finance.ledger import LedgerService

    engine, factory = _factory(tmp_path)
    session = factory()
    LedgerService(factory).create_transaction(
        account_id="paper-u1", reference="ord-2", idempotency_key="k2", entries=_entries(), session=session
    )
    session.commit()
    with engine.connect() as conn:
        assert conn.execute(text("select count(*) from ledger_entries")).scalar() == 2


def test_reversal_and_reads_work_under_enforced_foreign_keys(tmp_path):
    from finance.ledger import LedgerService

    engine, factory = _factory(tmp_path)
    svc = LedgerService(factory)
    posted = svc.create_transaction(account_id="paper-u1", reference="ord-3", idempotency_key="k3", entries=_entries())
    txn = svc.get_transaction(posted["transaction_id"])
    assert txn is not None
    assert svc.get_account_balance("paper-u1", ledger_account="position_margin") == Decimal("10")
    assert svc.unclassified_total("paper-u1") == Decimal("0")
    rev = svc.reverse_transaction(
        original_transaction_id=posted["transaction_id"], account_id="paper-u1", reason="test"
    )
    assert rev["status"] == "posted"
    # The post-reversal balance is asserted in
    # test_a_reversed_posting_nets_to_zero_in_the_balance.
    assert svc.get_transaction("missing") is None


@pytest.mark.parametrize(
    "entries",
    [
        [],
        [{"entry_type": "sideways", "amount": Decimal("1"), "ledger_account": "trading_capital", "currency": "USD"}],
        [{"entry_type": "debit", "amount": Decimal("-1"), "ledger_account": "trading_capital", "currency": "USD"}],
        [{"entry_type": "debit", "amount": "abc", "ledger_account": "trading_capital", "currency": "USD"}],
        [{"entry_type": "debit", "amount": Decimal("5"), "ledger_account": "trading_capital", "currency": "USD"}],
    ],
)
def test_invalid_postings_are_refused_before_any_write(tmp_path, entries):
    from finance.ledger import LedgerService, LedgerTransactionError

    engine, factory = _factory(tmp_path)
    with pytest.raises(LedgerTransactionError):
        LedgerService(factory).create_transaction(account_id="a", entries=entries)
    with engine.connect() as conn:
        assert conn.execute(text("select count(*) from ledger_transactions")).scalar() == 0


def test_reversing_an_unknown_transaction_is_refused(tmp_path):
    from finance.ledger import LedgerService, LedgerTransactionError

    _, factory = _factory(tmp_path)
    with pytest.raises(LedgerTransactionError):
        LedgerService(factory).reverse_transaction(original_transaction_id="nope", account_id="a", reason="r")


def test_a_reversed_posting_nets_to_zero_in_the_balance(tmp_path):
    """Finding from 6f8d14377: after reverse_transaction a +10 margin posting read -10.

    The original is marked "reversed" and the balance counted only "posted"
    transactions, so the original's entries dropped out while the reversal's
    opposite entries stayed in.
    """
    from finance.ledger import LedgerService

    _, factory = _factory(tmp_path)
    svc = LedgerService(factory)
    posted = svc.create_transaction(account_id="paper-u1", reference="ord-9", idempotency_key="k9", entries=_entries())
    svc.reverse_transaction(original_transaction_id=posted["transaction_id"], account_id="paper-u1", reason="t")
    assert svc.get_account_balance("paper-u1", ledger_account="position_margin") == Decimal("0")
    assert svc.get_account_balance("paper-u1", ledger_account="trading_capital") == Decimal("0")
