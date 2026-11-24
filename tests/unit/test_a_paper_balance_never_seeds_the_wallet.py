# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A paper or simulated broker balance never becomes a real wallet balance.

Measured on a dev stack by the page-audit crawler (2026-11-24): a GET of the
billing balance wrote `wallet_transactions` rows of type `opening_balance`,
100,000 USD, status completed — seeded from the PAPER broker's balance.

`GET /api/billing/balance` seeds the wallet ledger from whichever broker answers
(owner decision 2026-11-04, `payments/wallet_reconciliation.auto_reconcile`). A
paper broker's balance is simulated money: once seeded it is the wallet's real
balance, the number a withdrawal is checked against, and with
`WITHDRAWAL_DEBITS_LEDGER` on it would be withdrawable.

The refusal is in the reconciler (any caller) AND in the read path (it does not
ask), so neither alone is load-bearing.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from types import SimpleNamespace

import pytest

from payments import wallet_reconciliation as wr

pytestmark = pytest.mark.unit


class FakeWalletManager:
    def __init__(self):
        self.writes: list[dict] = []

    def has_ledger_history(self, user_id):
        return bool(self.writes)

    def credit_wallet(self, user_id, amount, transaction_type="", method="", reference=""):
        self.writes.append({"user_id": user_id, "amount": amount, "type": transaction_type, "reference": reference})
        return True, "credited", object()


class OANDABroker:
    pass


class PaperTradingBroker:
    pass


def test_the_reconciler_refuses_a_simulated_balance():
    manager = FakeWalletManager()
    result = wr.auto_reconcile(
        manager,
        [wr.LegacyBalance("u1", Decimal("100000"), "broker", simulated=True, attribution="OANDABroker")],
        apply_writes=True,
    )
    assert result["written"] == 0 and manager.writes == []
    assert any("simulated" in s["reason"] for s in result["skipped"])


def test_the_reconciler_refuses_a_paper_broker_by_its_attribution_even_unflagged():
    manager = FakeWalletManager()
    result = wr.auto_reconcile(
        manager,
        [wr.LegacyBalance("u1", Decimal("100000"), "broker", attribution="PaperTradingBroker")],
        apply_writes=True,
    )
    assert result["written"] == 0 and manager.writes == []


def test_a_real_broker_still_seeds():
    manager = FakeWalletManager()
    result = wr.auto_reconcile(
        manager, [wr.LegacyBalance("u1", Decimal("40"), "broker", attribution="OANDABroker")], apply_writes=True
    )
    assert result["written"] == 1


@pytest.mark.parametrize(
    "broker, simulated",
    [
        (OANDABroker(), False),
        (PaperTradingBroker(), True),
        (SimpleNamespace(is_paper=True), True),
        (SimpleNamespace(simulated=True), True),
        (SimpleNamespace(is_paper=False), False),
        (None, False),
    ],
)
def test_simulated_brokers_are_recognised(broker, simulated):
    assert wr.is_simulated_broker(broker) is simulated


def test_the_real_paper_broker_is_recognised():
    from brokers.paper_trading import PaperTradingBroker as RealPaper

    assert wr.is_simulated_broker(RealPaper(initial_balance=100_000.0)) is True


def test_a_balance_read_from_a_paper_broker_writes_no_wallet_rows(monkeypatch):
    """The crawler's finding, end to end through the route."""
    from api import billing
    from brokers.paper_trading import PaperTradingBroker as RealPaper
    from core import account_registry
    from core.app_state import app_state

    paper = RealPaper(initial_balance=100_000.0)
    paper.connected = True
    manager = FakeWalletManager()
    monkeypatch.setattr(billing, "_ledger_view", lambda uid: (None, False, False))
    monkeypatch.setattr(
        account_registry, "get_account_registry", lambda: SimpleNamespace(peek=lambda uid: paper), raising=True
    )
    monkeypatch.setattr(
        billing, "_get_subscription_manager", lambda: SimpleNamespace(get_user_subscription=lambda u: None)
    )
    monkeypatch.setattr(app_state, "wallet_manager", manager, raising=False)
    monkeypatch.setenv("WALLET_AUTO_RECONCILE", "true")
    monkeypatch.setenv("WALLET_AUTO_RECONCILE_DRY_RUN", "false")

    out = asyncio.run(billing.get_balance(user=SimpleNamespace(sub="u1", role="user")))

    assert manager.writes == [], "a paper broker's balance was written into the real wallet ledger"
    assert out["balance"] == pytest.approx(100_000.0), "the paper balance is still SHOWN, labelled by its source"
