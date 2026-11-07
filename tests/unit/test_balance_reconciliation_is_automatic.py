# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The ledger seeds itself from whatever answered, and the flag follows the rows.

`BALANCE-SOURCE-SPLIT` was `PARTIAL` because its last step needed the broker
balances only an operator could read: export them, review them, apply them, then
flip `WITHDRAWAL_DEBITS_LEDGER`. Every one of those steps is a reason the split
stays open — a queue with a human at the end of it.

Owner decision 2026-11-04: reconcile automatically, from **whatever broker is
connected**, attributed to the class that answered. This file pins the properties
that make that safe, because "it writes money rows on a read" is exactly the kind
of sentence that deserves evidence:

* one write, ever, per account (`plan` skips a ledger that already has history and
  `apply` re-checks it before writing);
* the row says which broker class answered, not merely "broker";
* a figure no source established is never seeded — an unattributed opening balance
  is indistinguishable from invented money;
* a dry run reports what it would write and writes nothing.

And separately, `resolve_withdrawal_mode`: the flag is no longer the only input.
An explicit value wins in both directions; otherwise the ledger is used for an
account it holds history for, which is the same condition the display uses.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from payments import wallet_reconciliation as wr
from payments.withdrawal_mode import resolve_withdrawal_mode, withdrawals_debit_ledger


class FakeWalletManager:
    """Enough of `WalletManager` for the reconciler, with the writes recorded."""

    def __init__(self, balances: dict[str, str] | None = None, history: set[str] | None = None):
        self.balances = {uid: Decimal(v) for uid, v in (balances or {}).items()}
        self.history = set(history or ())
        self.writes: list[dict] = []

    def has_ledger_history(self, user_id: str) -> bool:
        return user_id in self.history

    def credit_wallet(self, user_id, amount, transaction_type="", method="", reference=""):
        self.writes.append(
            {
                "user_id": user_id,
                "amount": Decimal(amount),
                "transaction_type": transaction_type,
                "method": method,
                "reference": reference,
            }
        )
        self.history.add(user_id)
        self.balances[user_id] = self.balances.get(user_id, Decimal("0")) + Decimal(amount)
        return True, "credited", object()


class OANDABroker:
    """A broker whose class name is the attribution."""


class MT5Broker:
    """A second venue, to prove the label is read rather than hard-coded."""


# --------------------------------------------------------------------------
# One write, attributed
# --------------------------------------------------------------------------


def test_the_first_read_seeds_the_ledger_from_the_broker_that_answered():
    manager = FakeWalletManager()
    result = wr.auto_reconcile(
        manager,
        [wr.LegacyBalance("u1", Decimal("40.00"), "broker", attribution=wr.broker_label(OANDABroker()))],
        apply_writes=True,
    )

    assert result["written"] == 1
    assert len(manager.writes) == 1
    row = manager.writes[0]
    assert row["amount"] == Decimal("40.00")
    assert row["transaction_type"] == wr.OPENING_BALANCE_TYPE
    assert row["reference"] == "reconciliation:broker:OANDABroker"


def test_the_reference_names_the_broker_class_not_the_word_broker():
    """Two venues are different claims about one account; the row must say which."""
    manager = FakeWalletManager()
    wr.auto_reconcile(
        manager,
        [wr.LegacyBalance("u1", Decimal("10.00"), "broker", attribution=wr.broker_label(MT5Broker()))],
        apply_writes=True,
    )

    assert manager.writes[0]["reference"].endswith(":MT5Broker")
    assert wr.broker_label(None) == ""
    assert wr.broker_label(OANDABroker()) == "OANDABroker"


def test_a_second_read_writes_nothing():
    """Idempotent, which is the property a read path cannot do without."""
    manager = FakeWalletManager()
    candidate = [wr.LegacyBalance("u1", Decimal("40.00"), "broker")]

    first = wr.auto_reconcile(manager, candidate, apply_writes=True)
    second = wr.auto_reconcile(manager, candidate, apply_writes=True)

    assert first["written"] == 1
    assert second["written"] == 0
    assert len(manager.writes) == 1
    assert any("already holds history" in s["reason"] for s in second["skipped"])


def test_a_figure_no_source_established_is_never_seeded():
    """The source timed out. That is 'unknown', not zero, and not invented."""
    manager = FakeWalletManager()

    result = wr.auto_reconcile(
        manager,
        [wr.LegacyBalance("u1", None, wr.UNKNOWN_SOURCE, detail="broker timed out")],
        apply_writes=True,
    )

    assert result["written"] == 0
    assert manager.writes == []
    assert any("no source established" in s["reason"] for s in result["skipped"])


def test_a_zero_balance_is_not_seeded():
    manager = FakeWalletManager()

    result = wr.auto_reconcile(manager, [wr.LegacyBalance("u1", Decimal("0.00"), "broker")], apply_writes=True)

    assert result["written"] == 0
    assert manager.writes == []


# --------------------------------------------------------------------------
# Dry run and off switch
# --------------------------------------------------------------------------


def test_a_dry_run_reports_what_it_would_write_and_writes_nothing():
    manager = FakeWalletManager()

    result = wr.auto_reconcile(manager, [wr.LegacyBalance("u1", Decimal("40.00"), "broker")], dry_run=True)

    assert manager.writes == []
    assert result["dry_run"] is True
    assert result["written"] == 0
    assert result["would_write"][0]["amount"] == "40.00"
    assert result["would_write"][0]["reference"].startswith("reconciliation:broker")


def test_the_env_var_can_turn_the_whole_thing_off(monkeypatch):
    manager = FakeWalletManager()
    monkeypatch.setenv(wr.AUTO_RECONCILE_ENV, "false")

    result = wr.auto_reconcile(manager, [wr.LegacyBalance("u1", Decimal("40.00"), "broker")])

    assert result["enabled"] is False
    assert manager.writes == []
    assert result["written"] == 0


def test_the_dry_run_env_var_is_read_too(monkeypatch):
    manager = FakeWalletManager()
    monkeypatch.setenv(wr.AUTO_RECONCILE_ENV, "true")
    monkeypatch.setenv(wr.AUTO_RECONCILE_DRY_RUN_ENV, "true")

    result = wr.auto_reconcile(manager, [wr.LegacyBalance("u1", Decimal("40.00"), "broker")])

    assert result["dry_run"] is True
    assert manager.writes == []


# --------------------------------------------------------------------------
# The flag follows the rows
# --------------------------------------------------------------------------


def test_an_explicit_true_is_honoured(monkeypatch):
    monkeypatch.setenv("WITHDRAWAL_DEBITS_LEDGER", "true")
    decided, why = resolve_withdrawal_mode(FakeWalletManager(), "u1")

    assert decided is True
    assert "explicit" in why


def test_an_explicit_false_is_honoured_even_with_history(monkeypatch):
    monkeypatch.setenv("WITHDRAWAL_DEBITS_LEDGER", "false")
    decided, why = resolve_withdrawal_mode(FakeWalletManager(history={"u1"}), "u1")

    assert decided is False
    assert "explicit" in why


def test_an_unreadable_value_is_off_and_says_so(monkeypatch):
    monkeypatch.setenv("WITHDRAWAL_DEBITS_LEDGER", "maybe")
    manager = FakeWalletManager(history={"u1"})

    decided, why = resolve_withdrawal_mode(manager, "u1")

    assert decided is False
    assert "not a boolean" in why
    assert withdrawals_debit_ledger() is False


def test_history_turns_it_on_without_the_flag(monkeypatch):
    monkeypatch.delenv("WITHDRAWAL_DEBITS_LEDGER", raising=False)

    decided, why = resolve_withdrawal_mode(FakeWalletManager(history={"u1"}), "u1")

    assert decided is True
    assert "holds history" in why


def test_no_history_leaves_the_account_on_the_legacy_path(monkeypatch):
    monkeypatch.delenv("WITHDRAWAL_DEBITS_LEDGER", raising=False)

    decided, why = resolve_withdrawal_mode(FakeWalletManager(), "u1")

    assert decided is False
    assert "no history" in why


def test_a_ledger_that_raises_is_not_permission(monkeypatch):
    class Broken(FakeWalletManager):
        def has_ledger_history(self, user_id):
            raise RuntimeError("db down")

    monkeypatch.delenv("WITHDRAWAL_DEBITS_LEDGER", raising=False)

    decided, why = resolve_withdrawal_mode(Broken(), "u1")

    assert decided is False
    assert "could not be asked" in why


def test_no_account_named_means_no_decision(monkeypatch):
    monkeypatch.delenv("WITHDRAWAL_DEBITS_LEDGER", raising=False)

    decided, why = resolve_withdrawal_mode(FakeWalletManager(history={"u1"}), None)

    assert decided is False
    assert "no ledger wired or no account named" in why


# --------------------------------------------------------------------------
# The endpoint uses this, rather than a second copy of it
# --------------------------------------------------------------------------


def test_the_balance_endpoint_reconciles_through_this_module():
    from pathlib import Path

    body = Path("api/billing.py").read_text(encoding="utf-8")

    assert "auto_reconcile(" in body
    assert "LegacyBalance(" in body
    assert "broker_class" in body, "the response must name which venue answered"


def test_the_withdrawal_path_resolves_rather_than_reads_the_flag():
    from pathlib import Path

    body = Path("api/payments.py").read_text(encoding="utf-8")

    assert "resolve_withdrawal_mode(" in body
    # The raw flag is still imported for the admin-facing summary; the money path
    # must not decide on it directly, or the receipt can contradict the debit.
    assert body.count("_withdrawal_received_message(") == 2
