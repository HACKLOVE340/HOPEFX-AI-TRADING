"""Second, independent guard test for Stripe webhook replay.

The existing replay test passes through the Python pre-check
(``api.billing._already_credited``). This one DISABLES that check, which is the
real-world race (two concurrent deliveries both see "not yet credited"), and
shows the database constraint ``uq_wallet_txn_user_reference`` alone keeps the
second delivery from moving money.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.unit

USER = "user-replay-db-1"


def _event(pi_id: str, cents: int, user_id: str = USER) -> dict:
    return {
        "id": pi_id,
        "amount": cents,
        "currency": "usd",
        "customer": "cus_x",
        "metadata": {"user_id": user_id, "reference": "DEP-X"},
    }


@pytest.fixture
def ledger(sync_db_engine, db_tables, monkeypatch):
    from core.app_state import app_state
    from database.models import WalletTransaction
    from payments.wallet import WalletManager

    factory = sessionmaker(bind=sync_db_engine)
    with factory() as s:
        s.query(WalletTransaction).delete()
        s.commit()
    wm = WalletManager(session_factory=factory)
    monkeypatch.setattr(app_state, "wallet_manager", wm, raising=False)

    def rows(user_id=USER):
        with factory() as s:
            return s.query(WalletTransaction).filter_by(user_id=user_id).all()

    return wm, rows


def test_the_constraint_alone_stops_a_replay_when_the_precheck_says_not_credited(ledger, monkeypatch):
    from api import billing

    wm, rows = ledger
    first = billing._credit_confirmed_deposit(_event("pi_race", 5000))
    assert first.get("credited") is True
    balance = wm.get_balance(USER)

    monkeypatch.setattr(billing, "_already_credited", lambda *_a, **_k: False)
    second = billing._credit_confirmed_deposit(_event("pi_race", 5000))

    assert second.get("credited") is not True, "a replay must never report a second credit"
    assert len(rows()) == 1, "the database constraint must leave exactly one ledger row"
    assert wm.get_balance(USER) == balance, "the balance must not move on the refused duplicate"
    assert Decimal(str(rows()[0].amount)) == Decimal("50.00")


def test_the_reference_is_the_stripe_payment_id_so_the_constraint_can_fire(ledger):
    from api import billing

    _wm, rows = ledger
    billing._credit_confirmed_deposit(_event("pi_ref", 1234))
    assert [r.reference for r in rows()] == ["stripe:pi_ref"]


def test_a_replay_for_a_different_amount_is_still_the_same_payment(ledger, monkeypatch):
    # Stripe re-sends the same payment id; a (hypothetically altered) amount must not mint capital.
    from api import billing

    wm, rows = ledger
    billing._credit_confirmed_deposit(_event("pi_amt", 1000))
    balance = wm.get_balance(USER)
    monkeypatch.setattr(billing, "_already_credited", lambda *_a, **_k: False)
    billing._credit_confirmed_deposit(_event("pi_amt", 999_999))
    assert len(rows()) == 1
    assert wm.get_balance(USER) == balance


def test_a_different_payment_id_for_the_same_user_still_credits(ledger, monkeypatch):
    from api import billing

    _wm, rows = ledger
    monkeypatch.setattr(billing, "_already_credited", lambda *_a, **_k: False)
    billing._credit_confirmed_deposit(_event("pi_a", 1000))
    billing._credit_confirmed_deposit(_event("pi_b", 1000))
    assert len(rows()) == 2
