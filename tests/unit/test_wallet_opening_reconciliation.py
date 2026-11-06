"""A20 step 1: the wallet opening-entry reconciliation is read-only and fails closed.

The owner's rule (2026-10-24): one reconciled opening entry per account, taken
from the last balance users were shown, with a report of every change before
anything is posted. These tests pin the report. Posting is not in this module.
"""

from __future__ import annotations

import ast
import json
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from payments import wallet_opening_reconciliation as rec
from payments.wallet_opening_reconciliation import (
    STATUS_ADJUST,
    STATUS_NO_SHOWN,
    STATUS_PROPOSED,
    STATUS_REVIEW,
    LedgerState,
    ShownBalance,
    load_ledger_state,
    load_shown_balances,
    reconcile,
)

pytestmark = pytest.mark.unit

MODULE = Path(rec.__file__)


def _shown(user, amount, currency="USD", wallet="subscription"):
    return ShownBalance(
        user_id=user,
        wallet_type=wallet,
        amount=rec._decimal(amount),
        currency=currency,
        as_of="2026-10-24",
        raw=str(amount),
    )


def _ledger(user, balance, currency="USD", wallet="subscription", rows=3):
    return LedgerState(user, wallet, Decimal(str(balance)), currency, rows)


def _entry(report, user):
    return next(e for e in report["entries"] if e["user_id"] == user)


# ---- the rules -------------------------------------------------------------


def test_an_account_with_no_ledger_rows_opens_at_its_shown_balance():
    report = reconcile([_shown("u1", "250.00")], [])
    e = _entry(report, "u1")
    assert e["status"] == STATUS_PROPOSED
    assert e["proposed_amount"] == "250.00"


def test_an_account_with_ledger_rows_is_adjusted_to_the_shown_balance():
    report = reconcile([_shown("u2", "100.00")], [_ledger("u2", "80.00")])
    e = _entry(report, "u2")
    assert e["status"] == STATUS_ADJUST
    assert e["proposed_amount"] == "20.00"


def test_a_negative_adjustment_is_reported_as_a_negative_adjustment_not_hidden():
    report = reconcile([_shown("u3", "10.00")], [_ledger("u3", "25.00")])
    assert _entry(report, "u3")["proposed_amount"] == "-15.00"


def test_ledger_rows_without_a_snapshot_are_not_proposed():
    report = reconcile([], [_ledger("u4", "40.00")])
    e = _entry(report, "u4")
    assert e["status"] == STATUS_NO_SHOWN
    assert e["proposed_amount"] is None


def test_a_missing_or_unparseable_shown_amount_is_review_not_zero():
    report = reconcile([_shown("u5", None), _shown("u6", "not-a-number")], [])
    for user in ("u5", "u6"):
        e = _entry(report, user)
        assert e["status"] == STATUS_REVIEW
        assert e["proposed_amount"] is None, "unmeasured must stay absent, never zero"


def test_a_negative_shown_balance_is_review():
    report = reconcile([_shown("u7", "-5.00")], [])
    assert _entry(report, "u7")["status"] == STATUS_REVIEW


def test_a_currency_mismatch_with_the_ledger_is_review():
    report = reconcile([_shown("u8", "50.00", currency="EUR")], [_ledger("u8", "50.00", currency="USD")])
    e = _entry(report, "u8")
    assert e["status"] == STATUS_REVIEW
    assert "currency mismatch" in e["reason"]


def test_two_shown_rows_for_one_account_are_review_not_a_coin_toss():
    report = reconcile([_shown("u9", "10.00"), _shown("u9", "20.00")], [])
    e = _entry(report, "u9")
    assert e["status"] == STATUS_REVIEW
    assert e["proposed_amount"] is None


def test_wallet_types_are_kept_apart():
    report = reconcile(
        [_shown("u10", "30.00", wallet="subscription"), _shown("u10", "7.00", wallet="referral")],
        [],
    )
    rows = {e["wallet_type"]: e for e in report["entries"] if e["user_id"] == "u10"}
    assert rows["subscription"]["proposed_amount"] == "30.00"
    assert rows["referral"]["proposed_amount"] == "7.00"


def test_the_report_declares_it_wrote_nothing():
    report = reconcile([_shown("u11", "1.00")], [])
    assert report["mode"] == "read_only"
    assert report["writes_performed"] is False
    assert report["accounts"] == 1
    assert report["counts"] == {STATUS_PROPOSED: 1}


# ---- snapshot parsing ------------------------------------------------------


def test_snapshot_loader_reads_jsonl_and_keeps_unparseable_amounts_as_none(tmp_path):
    path = tmp_path / "shown.jsonl"
    path.write_text(
        "\n".join(
            [
                json.dumps({"user_id": "a", "amount": "12.5", "currency": "usd"}),
                json.dumps({"user_id": "b", "amount": "oops", "currency": "USD", "wallet_type": "referral"}),
                "",
            ]
        ),
        encoding="utf-8",
    )
    rows = load_shown_balances(path)
    assert rows[0].amount == Decimal("12.5") and rows[0].currency == "USD"
    assert rows[0].wallet_type == "subscription"
    assert rows[1].amount is None and rows[1].wallet_type == "referral"


def test_snapshot_loader_refuses_a_row_missing_a_required_key(tmp_path):
    path = tmp_path / "shown.jsonl"
    path.write_text(json.dumps({"user_id": "a", "amount": "1"}) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="currency"):
        load_shown_balances(path)


# ---- ledger reader ---------------------------------------------------------


@pytest.fixture
def session_factory():
    from database.models import Base, WalletTransaction

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[WalletTransaction.__table__])
    factory = sessionmaker(bind=engine)
    with factory() as s:
        rows = [
            ("u1", "subscription", "10.00", "10.00", "USD", "t1"),
            ("u1", "subscription", "25.00", "35.00", "USD", "t2"),  # newest for u1/subscription
            ("u1", "referral", "5.00", "5.00", "USD", "t3"),
            ("u2", None, "9.00", "9.00", "USD", "t4"),  # legacy row, no wallet type
        ]
        for user, wallet, amount, after, currency, tid in rows:
            s.add(
                WalletTransaction(
                    transaction_id=tid,
                    user_id=user,
                    transaction_type="deposit",
                    amount=Decimal(amount),
                    balance_after=Decimal(after),
                    currency=currency,
                    notes=wallet,
                )
            )
        s.commit()
    return factory


def test_ledger_reader_takes_the_newest_balance_per_account_and_wallet_type(session_factory):
    states = {(s.user_id, s.wallet_type): s for s in load_ledger_state(session_factory)}
    assert states[("u1", "subscription")].balance == Decimal("35.00")
    assert states[("u1", "subscription")].rows == 2
    assert states[("u1", "referral")].balance == Decimal("5.00")
    assert states[("u2", "unknown")].balance == Decimal("9.00")


def test_ledger_reader_does_not_write(session_factory):
    class _NoWrites:
        """Wraps a real session. Any write method on it fails the test."""

        def __init__(self, inner):
            self._inner = inner

        def __enter__(self):
            self._inner = self._inner.__enter__()
            return self

        def __exit__(self, *exc):
            return self._inner.__exit__(*exc)

        def __getattr__(self, name):
            if name in {"add", "add_all", "commit", "delete", "merge", "flush", "bulk_save_objects"}:
                raise AssertionError(f"read-only reader called {name}")
            return getattr(self._inner, name)

    def factory():
        return _NoWrites(session_factory())

    states = load_ledger_state(factory)
    assert len(states) == 3


# ---- static guard ----------------------------------------------------------

_WRITE_CALLS = {
    "add",
    "add_all",
    "commit",
    "delete",
    "merge",
    "flush",
    "bulk_save_objects",
    "execute",
    "insert",
    "update",
}


def test_the_module_contains_no_write_call():
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in _WRITE_CALLS:
            found.append((node.attr, node.lineno))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"insert", "update"}:
            found.append((node.func.id, node.lineno))
    assert found == [], f"write-capable call sites in the reconciliation module: {found}"
