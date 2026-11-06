# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""With WITHDRAWAL_DEBITS_LEDGER on, the balance shown is the balance a withdrawal is checked against.

BALANCE-SOURCE-SPLIT. ADR 0021 makes the fiat wallet ledger the record a withdrawal
debits. `debit_wallet` checks against the subscription wallet by default. So the
displayed balance must be that same figure, or the UI and the refusal disagree.

These tests pin:
  * flag OFF (the default): the broker-first display is unchanged, and
    `ledger_balance` reports the subscription wallet, not the total;
  * flag ON: the display comes from the ledger even when the broker says otherwise,
    and the figure shown is the one a withdrawal is refused against;
  * the flag is parsed in one place, so the two paths cannot read it differently.

They do not seed the ledger or flip the flag in any environment. That is a money
migration and stays approval-gated.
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

    def __init__(self, subscription: str | None, commission: str = "0.00"):
        self._sub = None if subscription is None else Decimal(subscription)
        self._com = Decimal(commission)
        self.debits: list[tuple[str, Decimal]] = []

    def get_wallet(self, user_id):
        return None if self._sub is None else object()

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


# ── flag OFF: unchanged display, honest ledger field ─────────────────────────


def test_off_keeps_the_broker_first_display(ledger_off, wired):
    wired(broker_balance=500.0, wallet=_Wallet("120.00"))
    body = _get_balance()
    assert body["source"] == "broker"
    assert body["balance"] == 500.0


def test_off_reports_the_subscription_wallet_not_the_total(ledger_off, wired):
    """`ledger_balance` must be the figure a withdrawal checks, not the total with commission."""
    wired(broker_balance=500.0, wallet=_Wallet("120.00", commission="30.00"))
    body = _get_balance()
    assert body["ledger_balance"] == 120.0
    assert body["sources_agree"] is False


# ── flag ON: display is the ledger figure ────────────────────────────────────


def test_on_shows_the_ledger_even_when_the_broker_disagrees(ledger_on, wired):
    wired(broker_balance=500.0, wallet=_Wallet("120.00"))
    body = _get_balance()
    assert body["source"] == "wallet_ledger"
    assert body["balance"] == 120.0
    assert body["ledger_balance"] == 120.0
    assert body["sources_agree"] is True


def test_on_with_no_wallet_shows_zero_and_says_there_is_no_wallet(ledger_on, wired):
    wired(broker_balance=500.0, wallet=_Wallet(None))
    body = _get_balance()
    assert body["balance"] == 0.0
    assert body["wallet_exists"] is False
    assert body["balance_known"] is True


def test_on_without_a_ledger_admits_it_does_not_know(ledger_on, wired):
    wired(broker_balance=500.0, wallet=None)
    body = _get_balance()
    assert body["balance"] is None
    assert body["balance_known"] is False
    assert body["wallet_exists"] is None


def test_on_with_a_ledger_read_failure_reports_an_unavailable_balance(ledger_on, wired):
    from payments.wallet import WalletManager

    def broken_session_factory():
        raise ConnectionError("database unavailable")

    wired(broker_balance=500.0, wallet=WalletManager(session_factory=broken_session_factory))
    body = _get_balance()

    assert body["balance"] is None
    assert body["ledger_balance"] is None
    assert body["balance_known"] is False
    assert body["sources_agree"] is None
    assert body["wallet_exists"] is None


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
