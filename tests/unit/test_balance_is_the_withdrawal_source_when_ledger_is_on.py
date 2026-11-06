# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The balance shown is the balance a withdrawal is checked against.

BALANCE-SOURCE-SPLIT. ADR 0021 makes the fiat wallet ledger the record a withdrawal
debits, and `debit_wallet` checks against the subscription wallet by default. ADR
0028 (owner decision, 2026-11-04) makes that ledger authoritative for the display
too.

These tests used to be written around `WITHDRAWAL_DEBITS_LEDGER`: flag off meant
broker-first display, flag on meant ledger display. That is no longer the contract —
the display reads the ledger whenever the ledger can speak for the account, whatever
the flag says, because the flag governs the *withdrawal*, not the number shown. The
flag still parses in one place, and that half of the file is unchanged.

What decides the display now is ledger **maturity**: an account with at least one
ledger row is shown the ledger figure and the broker is not consulted; an account
with no rows is shown the legacy figure and labelled `needs_reconciliation`, because
a ledger that has never recorded anything cannot speak for it.

These tests do not seed the ledger or flip the flag in any environment. That is a
money migration and stays approval-gated: `scripts/wallet_reconciliation.py`.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from types import SimpleNamespace

import pytest

from payments.withdrawal_mode import withdrawals_debit_ledger


class _Broker:
    user_id = None

    def __init__(self, balance: float):
        self._balance = balance

    async def get_account(self):
        return {"balance": self._balance, "margin_used": 0}


class _Wallet:
    """Stands in for WalletManager: only the three calls the balance path makes."""

    def __init__(self, subscription: str | None, commission: str = "0.00", mature: bool = True):
        self._sub = None if subscription is None else Decimal(subscription)
        self._com = Decimal(commission)
        self._mature = mature
        self.debits: list[tuple[str, Decimal]] = []

    def get_wallet(self, user_id):
        return None if self._sub is None else object()

    def has_ledger_history(self, user_id):
        """Stands for "the ledger holds at least one row". Default: it does."""
        return self._sub is not None and self._mature

    def get_balance(self, user_id):
        sub = self._sub or Decimal("0")
        return {
            "subscription_balance": float(sub),
            "commission_balance": float(self._com),
            "total_balance": float(sub + self._com),
            "currency": "USD",
        }

    def debit_wallet(self, user_id, amount, transaction_type="withdrawal", reference=None, **_):
        if self._sub is None:
            return False, "Wallet not found", None
        if amount > self._sub:
            return False, "Insufficient subscription balance", None
        self.debits.append((user_id, amount))
        return True, "ok", {"id": "t"}


@pytest.fixture
def wired(monkeypatch):
    """Install a broker, a ledger and an empty subscription manager; return a setter."""
    from api import billing
    from core.account_registry import get_account_registry
    from core.app_state import app_state

    def _set(*, broker_balance: float | None, wallet: _Wallet | None):
        monkeypatch.setattr(
            app_state, "broker", None if broker_balance is None else _Broker(broker_balance), raising=False
        )
        monkeypatch.setattr(app_state, "wallet_manager", wallet, raising=False)
        monkeypatch.setattr(get_account_registry(), "peek", lambda _uid: None, raising=False)
        monkeypatch.setattr(
            billing,
            "_get_subscription_manager",
            lambda: SimpleNamespace(get_user_subscription=lambda _uid: None),
        )

    return _set


def _get_balance(sub: str = "user-ledger-1") -> dict:
    from api.auth import TokenPayload
    from api.billing import get_balance

    return asyncio.run(get_balance(user=TokenPayload(sub=sub)))


@pytest.fixture
def ledger_off(monkeypatch):
    monkeypatch.delenv("WITHDRAWAL_DEBITS_LEDGER", raising=False)


@pytest.fixture
def ledger_on(monkeypatch):
    monkeypatch.setenv("WITHDRAWAL_DEBITS_LEDGER", "true")


# ── flag parsing: one definition ─────────────────────────────────────────────


@pytest.mark.parametrize("value", ["true", "TRUE", " yes ", "1"])
def test_truthy_values_turn_the_ledger_on(monkeypatch, value):
    monkeypatch.setenv("WITHDRAWAL_DEBITS_LEDGER", value)
    assert withdrawals_debit_ledger() is True


@pytest.mark.parametrize("value", ["false", "0", "", "no", "on-ish"])
def test_other_values_leave_it_off(monkeypatch, value):
    monkeypatch.setenv("WITHDRAWAL_DEBITS_LEDGER", value)
    assert withdrawals_debit_ledger() is False


def test_the_flag_defaults_to_off(ledger_off):
    assert withdrawals_debit_ledger() is False


# ── a mature ledger is the display, whatever the flag says ───────────────────


@pytest.mark.parametrize("env", ["off", "on"])
def test_a_mature_ledger_is_shown_and_the_broker_is_not_consulted(env, wired, monkeypatch):
    """The flag governs withdrawals, not the number shown. Both settings agree."""
    monkeypatch.setenv("WITHDRAWAL_DEBITS_LEDGER", "true" if env == "on" else "false")
    wired(broker_balance=500.0, wallet=_Wallet("120.00"))
    body = _get_balance()
    assert body["source"] == "wallet_ledger"
    assert body["balance"] == 120.0
    assert body["ledger_balance"] == 120.0
    assert body["ledger_authoritative"] is True
    assert body["needs_reconciliation"] is False


def test_the_ledger_field_is_the_subscription_wallet_not_the_total(ledger_off, wired):
    """`ledger_balance` must be the figure a withdrawal checks, not the total with commission."""
    wired(broker_balance=500.0, wallet=_Wallet("120.00", commission="30.00"))
    body = _get_balance()
    assert body["ledger_balance"] == 120.0
    assert body["balance"] == 120.0


# ── an immature ledger is labelled, not trusted ──────────────────────────────


def test_an_unseeded_ledger_falls_back_to_the_broker_and_asks_for_reconciliation(ledger_off, wired):
    """A wallet with no rows cannot speak for the account; 0.00 would misinform."""
    wired(
        broker_balance=500.0,
        wallet=_Wallet("120.00", mature=False),
    )
    body = _get_balance()
    assert body["source"] == "broker"
    assert body["balance"] == 500.0
    assert body["ledger_authoritative"] is False
    assert body["needs_reconciliation"] is True
    assert body["ledger_balance"] == 120.0, "the ledger figure must still be visible to reconcile against"


def test_no_wallet_at_all_is_not_reported_as_a_zero_balance(ledger_off, wired):
    wired(broker_balance=500.0, wallet=_Wallet(None))
    body = _get_balance()
    assert body["balance"] == 500.0
    assert body["wallet_exists"] is False
    assert body["needs_reconciliation"] is True
    assert body["ledger_balance"] is None, "no wallet is not a wallet holding nothing"


def test_without_a_ledger_wired_the_balance_is_still_known_and_still_needs_reconciling(ledger_off, wired):
    wired(broker_balance=500.0, wallet=None)
    body = _get_balance()
    assert body["balance"] == 500.0
    assert body["balance_known"] is True
    assert body["needs_reconciliation"] is True


def test_on_with_a_ledger_read_failure_never_shows_a_ledger_figure(ledger_on, wired):
    """A ledger that raises has said nothing about the account.

    Main's tree carried this scenario against the dict-shaped reader: a read
    failure must not read as an empty account. Under the mature-ledger gate the
    same invariant holds from the other side — the broken ledger is not
    authoritative, its figure is not shown, and the account is flagged for
    reconciliation while the legacy source answers.
    """
    from payments.wallet import WalletManager

    def broken_session_factory():
        raise ConnectionError("database unavailable")

    wired(broker_balance=500.0, wallet=WalletManager(session_factory=broken_session_factory))
    body = _get_balance()

    assert body["ledger_authoritative"] is False
    assert body["needs_reconciliation"] is True
    assert body["ledger_balance"] is None


def test_the_shown_figure_is_the_one_a_withdrawal_is_refused_against(ledger_on, wired, monkeypatch):
    """Display and check agree: a withdrawal above the shown balance is refused, one at it passes."""
    from fastapi import HTTPException

    from api.payments import _debit_wallet_for_withdrawal

    ledger = _Wallet("120.00", commission="30.00")
    wired(broker_balance=500.0, wallet=ledger)
    shown = _get_balance()["balance"]
    user = SimpleNamespace(sub="user-ledger-1")

    with pytest.raises(HTTPException) as refused:
        _debit_wallet_for_withdrawal(user, shown + 0.01, "ref-over")
    assert refused.value.status_code >= 400
    assert ledger.debits == []

    _debit_wallet_for_withdrawal(user, shown, "ref-exact")
    assert ledger.debits == [("user-ledger-1", Decimal(str(shown)))]
