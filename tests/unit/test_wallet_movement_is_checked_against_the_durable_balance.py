# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A wallet movement is refused when the durable ledger moved underneath it (FIN-09).

`WalletManager` serialises movements with a `threading.RLock` and checks a debit
against the balance cached in THIS process. Two API workers each hold their own
cache, so both can approve a debit against the same 100.00 and the account is
overdrawn: the lock protects a process, not the account.

The ledger write now runs a compare-and-set in the same database transaction:
the newest `balance_after` for (user, wallet) must equal the balance this
movement started from, or the movement is refused and the process's copy is
rolled back. On PostgreSQL the check is serialised per (user, wallet) with a
transaction-scoped advisory lock; SQLite serialises writers itself.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, WalletTransaction
from payments.wallet import WalletManager, WalletType

pytestmark = pytest.mark.unit


@pytest.fixture()
def session_factory(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'wallet.db'}")
    Base.metadata.create_all(engine, tables=[WalletTransaction.__table__])
    return sessionmaker(bind=engine)


def _rows(sf):
    with sf() as s:
        return [
            (r.transaction_type, Decimal(str(r.amount)), Decimal(str(r.balance_after)))
            for r in s.query(WalletTransaction).order_by(WalletTransaction.id)
        ]


def test_two_workers_cannot_both_spend_the_same_balance(session_factory):
    worker_a = WalletManager(session_factory=session_factory)
    worker_b = WalletManager(session_factory=session_factory)
    ok, msg, _ = worker_a.credit_wallet("u1", Decimal("100.00"))
    assert ok, msg
    # Worker B loads the wallet now and caches 100.00.
    assert worker_b.get_wallet("u1").subscription_balance == Decimal("100.00")

    ok_a, _, _ = worker_a.debit_wallet("u1", Decimal("80.00"), transaction_type="fee")
    ok_b, msg_b, _ = worker_b.debit_wallet("u1", Decimal("80.00"), transaction_type="fee")

    assert ok_a is True
    assert ok_b is False, "the second worker spent money the ledger no longer holds"
    assert "ledger" in msg_b.lower()
    assert _rows(session_factory)[-1][2] == Decimal("20.00"), "the durable balance is never negative"
    # The refused worker drops its stale copy and reads the ledger again, so it
    # is not left at -60 and is not refused for ever.
    assert worker_b.get_wallet("u1").subscription_balance == Decimal("20.00")
    assert worker_b.debit_wallet("u1", Decimal("15.00"), transaction_type="fee")[0] is True
    assert _rows(session_factory)[-1][2] == Decimal("5.00")


def test_a_stale_credit_cannot_overwrite_another_workers_movement(session_factory):
    worker_a = WalletManager(session_factory=session_factory)
    worker_b = WalletManager(session_factory=session_factory)
    assert worker_a.credit_wallet("u1", Decimal("100.00"))[0]
    worker_b.get_wallet("u1")
    assert worker_a.credit_wallet("u1", Decimal("50.00"))[0]
    ok, _, _ = worker_b.credit_wallet("u1", Decimal("10.00"))
    assert ok is False, "a credit computed from a stale balance would write balance_after=110, losing 50"
    assert _rows(session_factory)[-1][2] == Decimal("150.00")


def test_a_single_worker_moves_money_as_before(session_factory):
    worker = WalletManager(session_factory=session_factory)
    assert worker.credit_wallet("u1", Decimal("100.00"))[0]
    assert worker.debit_wallet("u1", Decimal("30.00"), transaction_type="fee")[0]
    assert worker.credit_wallet("u1", Decimal("5.00"), wallet_type=WalletType.COMMISSION)[0]
    assert worker.debit_wallet("u1", Decimal("70.00"), transaction_type="fee")[0]
    assert [r[2] for r in _rows(session_factory)] == [
        Decimal("100.00"),
        Decimal("70.00"),
        Decimal("5.00"),
        Decimal("0.00"),
    ]
