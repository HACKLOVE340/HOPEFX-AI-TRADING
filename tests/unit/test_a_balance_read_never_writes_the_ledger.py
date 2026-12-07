# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A balance READ never writes the ledger; seeding is an explicit, audited admin action.

Owner decision 2026-11-24, replacing the read-path seeding of 2026-11-04: the
page-audit crawler watched `GET /api/billing/balance` write `opening_balance`
rows. A GET must only read. Seeding a wallet's opening balance is now
`POST /api/billing/wallet/seed`, admin/superadmin only, with an audit record
persisted BEFORE the write (no audit record, no write), never from a simulated
broker. A user whose wallet does not exist yet reads as `not_created`, honestly
labelled — not as a ledger that holds zero.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


class OANDABroker:
    """A real venue, by name."""

    def __init__(self, balance=4000.0):
        self._balance = balance

    async def get_account(self):
        return SimpleNamespace(balance=self._balance, margin_used=0.0)


class FakeWalletManager:
    def __init__(self):
        self.writes: list[dict] = []

    def has_ledger_history(self, user_id):
        return any(w["user_id"] == user_id for w in self.writes)

    def credit_wallet(self, user_id, amount, transaction_type="", method="", reference=""):
        self.writes.append({"user_id": user_id, "amount": Decimal(amount), "type": transaction_type, "ref": reference})
        return True, "credited", object()


@pytest.fixture()
def wired(monkeypatch):
    from api import billing
    from core import account_registry
    from core.app_state import app_state

    brokers = {"u1": OANDABroker()}
    manager = FakeWalletManager()
    monkeypatch.setattr(billing, "_ledger_view", lambda uid: (None, False, manager.has_ledger_history(uid)))
    monkeypatch.setattr(account_registry, "get_account_registry", lambda: SimpleNamespace(peek=brokers.get))
    monkeypatch.setattr(
        billing, "_get_subscription_manager", lambda: SimpleNamespace(get_user_subscription=lambda u: None)
    )
    monkeypatch.setattr(app_state, "wallet_manager", manager, raising=False)
    monkeypatch.setattr(app_state, "broker", None, raising=False)
    monkeypatch.setenv("WALLET_AUTO_RECONCILE", "true")
    monkeypatch.setenv("WALLET_AUTO_RECONCILE_DRY_RUN", "false")
    audits: list[dict] = []
    monkeypatch.setattr(
        billing,
        "_audit_wallet_seed",
        lambda op, action, detail: audits.append({"op": op.sub, "detail": detail}),
        raising=False,
    )
    return billing, brokers, manager, audits


def test_a_balance_read_writes_nothing_and_labels_an_unseeded_wallet(wired):
    billing, _, manager, _ = wired
    out = asyncio.run(billing.get_balance(user=SimpleNamespace(sub="u1", role="user")))
    assert manager.writes == [], "a GET wrote a ledger row"
    assert out["balance"] == pytest.approx(4000.0) and out["source"] == "broker"
    assert out["wallet_status"] == "not_created"
    assert out["needs_reconciliation"] is True and out["ledger_authoritative"] is False


def test_seeding_is_admin_only(wired):
    from fastapi import HTTPException

    billing, _, manager, audits = wired
    with pytest.raises(HTTPException) as info:
        asyncio.run(
            billing.seed_wallet(billing.WalletSeedRequest(user_id="u1"), user=SimpleNamespace(sub="t", role="trader"))
        )
    assert info.value.status_code == 403
    assert manager.writes == [] and audits == []


def test_an_admin_seeds_from_the_users_real_broker_audited_first(wired, monkeypatch):
    billing, _, manager, audits = wired
    order: list[str] = []
    real_credit = manager.credit_wallet
    monkeypatch.setattr(manager, "credit_wallet", lambda *a, **k: (order.append("write"), real_credit(*a, **k))[1])
    monkeypatch.setattr(
        billing, "_audit_wallet_seed", lambda op, action, detail: (order.append("audit"), audits.append(detail))
    )
    out = asyncio.run(
        billing.seed_wallet(billing.WalletSeedRequest(user_id="u1"), user=SimpleNamespace(sub="a1", role="admin"))
    )
    assert out["written"] == 1
    assert manager.writes[0]["user_id"] == "u1" and manager.writes[0]["amount"] == Decimal("4000.00")
    assert manager.writes[0]["ref"] == "reconciliation:broker:OANDABroker"
    assert audits[0]["user_id"] == "u1" and audits[0]["amount"] == "4000.00"
    assert order == ["audit", "write"]


def test_no_audit_record_means_no_seed(wired, monkeypatch):
    from fastapi import HTTPException

    billing, _, manager, _ = wired

    def broken(*_a, **_k):
        raise RuntimeError("audit chain down")

    monkeypatch.setattr(billing, "_audit_wallet_seed", broken)
    with pytest.raises(HTTPException) as info:
        asyncio.run(
            billing.seed_wallet(billing.WalletSeedRequest(user_id="u1"), user=SimpleNamespace(sub="a1", role="admin"))
        )
    assert info.value.status_code == 503 and manager.writes == []


def test_a_simulated_broker_is_never_seeded_even_by_an_admin(wired):
    from fastapi import HTTPException

    billing, brokers, manager, audits = wired

    class PaperTradingBroker(OANDABroker):
        pass

    brokers["u1"] = PaperTradingBroker(100_000.0)
    with pytest.raises(HTTPException) as info:
        asyncio.run(
            billing.seed_wallet(billing.WalletSeedRequest(user_id="u1"), user=SimpleNamespace(sub="a1", role="admin"))
        )
    assert info.value.status_code == 409
    assert manager.writes == [] and audits == []


def test_a_user_with_no_broker_answer_is_not_seeded(wired):
    from fastapi import HTTPException

    billing, brokers, manager, _ = wired
    brokers.clear()
    with pytest.raises(HTTPException) as info:
        asyncio.run(
            billing.seed_wallet(billing.WalletSeedRequest(user_id="u1"), user=SimpleNamespace(sub="a1", role="admin"))
        )
    assert info.value.status_code == 409 and manager.writes == []


def test_the_seed_route_is_a_post():
    from api import billing

    routes = [r for r in billing.router.routes if r.path.endswith("/wallet/seed")]
    assert routes and routes[0].methods == {"POST"}
