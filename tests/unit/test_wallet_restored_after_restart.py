# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
A restarted process must see the balance the ledger holds.

Found on the dev server, 2026-10-28: after a restart a user whose journal
showed 40.00 was shown 0.00 (``balance_known: true``) and every withdrawal was
refused as "Wallet not found". ``create_wallet`` restores from the journal, but
nothing called it for an existing user. These tests simulate the restart with a
fresh ``WalletManager`` over the same database.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, WalletTransaction
from payments.wallet import WalletManager, WalletType

pytestmark = pytest.mark.unit


@pytest.fixture()
def session_factory():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[WalletTransaction.__table__])
    return sessionmaker(bind=engine)


def _journal(session_factory, user_id: str, balance_after: str, wallet_type: str, n: int) -> None:
    with session_factory() as s:
        s.add(
            WalletTransaction(
                transaction_id=f"TXN-test-{user_id}-{n}",
                user_id=user_id,
                transaction_type="deposit",
                amount=Decimal(balance_after),
                balance_after=Decimal(balance_after),
                currency="USD",
                reference="test",
                status="completed",
                notes=wallet_type,
                created_at=datetime(2026, 10, 28, 12, 0, n),
            )
        )
        s.commit()


def test_a_restarted_process_shows_the_balance_the_journal_holds(session_factory):
    _journal(session_factory, "u-funded", "40.00", WalletType.SUBSCRIPTION, 1)

    restarted = WalletManager(session_factory=session_factory)  # empty memory, as after a restart

    assert restarted.get_wallet("u-funded") is not None
    balance = restarted.get_balance("u-funded", WalletType.SUBSCRIPTION)
    assert balance["balance"] == pytest.approx(40.0)


def test_a_user_with_no_ledger_rows_still_has_no_wallet(session_factory):
    restarted = WalletManager(session_factory=session_factory)

    assert restarted.get_wallet("u-never-funded") is None
    ok, message, _txn = restarted.debit_wallet(
        "u-never-funded", Decimal("1.00"), WalletType.SUBSCRIPTION, reference="wdr-x"
    )
    assert ok is False
    assert message == "Wallet not found"


def test_a_debit_after_restart_is_checked_against_the_restored_balance(session_factory):
    _journal(session_factory, "u-funded", "40.00", WalletType.SUBSCRIPTION, 1)
    restarted = WalletManager(session_factory=session_factory)

    ok_big, _msg, _txn = restarted.debit_wallet(
        "u-funded", Decimal("50.00"), WalletType.SUBSCRIPTION, reference="wdr-big"
    )
    ok_small, _msg, _txn = restarted.debit_wallet(
        "u-funded", Decimal("10.00"), WalletType.SUBSCRIPTION, reference="wdr-small"
    )

    assert ok_big is False  # refused: 50 is more than the restored 40
    assert ok_small is True
    assert restarted.get_balance("u-funded", WalletType.SUBSCRIPTION)["balance"] == pytest.approx(30.0)
