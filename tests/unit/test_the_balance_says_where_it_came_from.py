# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`/billing/balance` must say which number it is showing, and admit when it does not know.

BALANCE-SOURCE-SPLIT. `get_balance` promises "the authenticated user's wallet
balance" and reads the BROKER account, then overwrites it with the subscription
manager — never `wallet_transactions`, the ledger a withdrawal is refused
against since ADR 0021. Two numbers, from two sources, and nothing saying so.

Three separate defects sit in that one function, and each has its own test here:

* **A failed lookup reads as a real zero.** Both sources are wrapped in
  `except Exception: logger.debug(...)`, and DEBUG is off in production. A user
  whose broker call times out is shown `0.00` in a response byte-identical to a
  genuinely empty account. This is the shape `hopefx-dead-controls` calls "the
  evidence swallowed by except", on a money display.
* **The docstring's priority is backwards.** It says the subscription manager is
  read "when available" and the broker is the fallback. The code reads the broker
  first and lets the subscription manager overwrite it.
* **`round(x, 2)` on a float is banker's rounding.** 2.675 becomes 2.67, not
  2.68. `hopefx-money-precision` names this one by name.

What these tests deliberately do NOT do is decide which source is authoritative.
That is reconciliation, and it is the owner's call. They make the disagreement
VISIBLE, which is what the register says deleting the docstring's promise would
fail to do: "that would leave two numbers and no statement that they disagree".
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import sessionmaker


def _user(sub: str = "user-bal-1"):
    return SimpleNamespace(sub=sub)


def _balance(**_kw):
    from api.billing import get_balance

    return asyncio.run(get_balance(user=_user()))


@pytest.fixture
def no_sources(monkeypatch):
    """Neither the broker nor the subscription manager can answer."""
    from core.app_state import app_state

    from api import billing

    monkeypatch.setattr(app_state, "broker", None, raising=False)
    monkeypatch.setattr(app_state, "wallet_manager", None, raising=False)

    def _boom():
        raise RuntimeError("subscription manager unavailable")

    monkeypatch.setattr(billing, "_get_subscription_manager", _boom, raising=False)
    return billing


@pytest.fixture
def broker_only(monkeypatch):
    """A broker that answers, and a subscription manager that cannot."""
    from core.app_state import app_state

    from api import billing

    class _Broker:
        @staticmethod
        async def get_account():
            return SimpleNamespace(balance=1234.56, margin_used=100.0)

    monkeypatch.setattr(app_state, "broker", _Broker(), raising=False)
    monkeypatch.setattr(app_state, "wallet_manager", None, raising=False)

    def _boom():
        raise RuntimeError("subscription manager unavailable")

    monkeypatch.setattr(billing, "_get_subscription_manager", _boom, raising=False)
    return billing


# ── a failed lookup is not a zero balance ────────────────────────────────────


def test_a_failed_lookup_is_not_reported_as_a_zero_balance(no_sources):
    """Showing 0.00 for "we could not find out" is a money bug with a friendly face."""
    result = _balance()

    assert result.get("balance_known") is False, (
        "no source answered and the response still presents a number as if it were known"
    )


def test_a_real_zero_is_distinguishable_from_a_failed_lookup(monkeypatch):
    """The control. If both read the same, the first test proves nothing."""
    from core.app_state import app_state

    from api import billing

    class _Broker:
        @staticmethod
        async def get_account():
            return SimpleNamespace(balance=0.0, margin_used=0.0)

    monkeypatch.setattr(app_state, "broker", _Broker(), raising=False)
    monkeypatch.setattr(app_state, "wallet_manager", None, raising=False)
    monkeypatch.setattr(
        billing, "_get_subscription_manager", lambda: (_ for _ in ()).throw(RuntimeError("x")), raising=False
    )

    result = _balance()

    assert result["balance"] == 0.0
    assert result.get("balance_known") is True, "a genuine zero was reported as unknown"


# ── the response says where the number came from ─────────────────────────────


def test_the_response_names_the_source_it_used(broker_only):
    """Two sources, one number. Which one is not a detail."""
    result = _balance()

    assert result.get("source") == "broker", f"expected the broker to be named, got {result.get('source')!r}"
    assert result["balance"] == 1234.56


def test_a_source_that_failed_is_reported_not_swallowed(no_sources, caplog):
    """DEBUG is off in production, so a DEBUG line is the same as no line."""
    import logging

    with caplog.at_level(logging.WARNING, logger="api.billing"):
        _balance()

    assert caplog.records, (
        "every balance source failed and nothing was logged above DEBUG — in production this is a silent zero"
    )


# ── the ledger is reported alongside, so the split is visible ────────────────


def test_a_mature_ledger_is_the_balance_and_the_only_source_consulted(sync_db_engine, db_tables, monkeypatch):
    """The owner's answer to BALANCE-SOURCE-SPLIT, 2026-11-04.

    This test used to assert the opposite: that the broker's 1234.56 was shown
    while the ledger said 40.00, with `sources_agree: false`. That was the correct
    reading while the question was open. It is no longer the contract — the wallet
    ledger is authoritative, so a user whose ledger holds history is shown the
    ledger's figure, and the broker is not consulted at all, which is what makes
    the two numbers unable to disagree.
    """
    from core.app_state import app_state
    from database.models import WalletTransaction
    from payments.wallet import WalletManager

    from api import billing

    factory = sessionmaker(bind=sync_db_engine)
    with factory() as s:
        s.query(WalletTransaction).delete()
        s.commit()

    wm = WalletManager(session_factory=factory)
    ok, msg, _ = wm.credit_wallet("user-bal-1", Decimal("40.00"), reference="seed:bal")
    assert ok, msg

    class _Broker:
        @staticmethod
        async def get_account():
            return SimpleNamespace(balance=1234.56, margin_used=0.0)

    monkeypatch.setattr(app_state, "broker", _Broker(), raising=False)
    monkeypatch.setattr(app_state, "wallet_manager", wm, raising=False)
    monkeypatch.setattr(
        billing, "_get_subscription_manager", lambda: (_ for _ in ()).throw(RuntimeError("x")), raising=False
    )

    result = _balance()

    assert result.get("ledger_balance") == 40.0, (
        f"the wallet ledger — the number a withdrawal is actually refused against — is not in the response: {result!r}"
    )
    assert result["balance"] == 40.0, "a mature ledger is not the balance being shown"
    assert result["source"] == "wallet_ledger"
    assert result.get("ledger_authoritative") is True
    assert result.get("needs_reconciliation") is False


def test_an_immature_ledger_shows_the_broker_figure_and_writes_nothing(monkeypatch):
    """A ledger with no rows cannot speak for an account, and 0.00 would misinform.

    Owner decision 2026-11-04 had the read seed the ledger from the broker. Owner
    decision 2026-11-24 REPLACES it: a GET only reads (the page-audit crawler saw
    this read write opening_balance rows). The broker figure is shown, labelled
    `needs_reconciliation` / `wallet_status`, and seeding is the explicit, audited
    admin action `POST /api/billing/wallet/seed`
    (test_a_balance_read_never_writes_the_ledger.py).
    """
    from core.app_state import app_state
    from payments.wallet import WalletManager

    from api import billing

    class _Broker:
        @staticmethod
        async def get_account():
            return SimpleNamespace(balance=500.0, margin_used=0.0)

    monkeypatch.setattr(app_state, "broker", _Broker(), raising=False)
    monkeypatch.setattr(app_state, "wallet_manager", WalletManager(), raising=False)
    monkeypatch.setattr(
        billing, "_get_subscription_manager", lambda: (_ for _ in ()).throw(RuntimeError("x")), raising=False
    )

    manager = app_state.wallet_manager
    result = _balance()

    assert result["balance"] == 500.0, "an unseeded ledger overrode the only figure there is"
    assert result["source"] == "broker", "a read shows the broker figure; it does not seed the ledger"
    assert result["ledger_authoritative"] is False
    assert result["needs_reconciliation"] is True
    assert result["wallet_status"] == "not_created"
    assert result["reconciled_now"] is None
    assert not manager.has_ledger_history("user-123") and not manager.has_ledger_history(_user().sub)


def test_a_wallet_with_no_ledger_rows_is_not_seeded_and_is_not_the_balance(monkeypatch):
    """A wallet that exists but has no history cannot speak for the account.

    Its 0.00 would misinform the user, so the broker figure is shown, the response
    says `not_seeded`, and the read writes nothing. Removing the maturity check
    from `_ledger_view` makes the empty wallet "authoritative" and this fails.
    """
    from core.app_state import app_state
    from payments.wallet import WalletManager

    from api import billing

    class _Broker:
        @staticmethod
        async def get_account():
            return SimpleNamespace(balance=500.0, margin_used=0.0)

    manager = WalletManager()
    manager.create_wallet(_user().sub)
    assert not manager.has_ledger_history(_user().sub)
    monkeypatch.setattr(app_state, "broker", _Broker(), raising=False)
    monkeypatch.setattr(app_state, "wallet_manager", manager, raising=False)
    monkeypatch.setattr(
        billing, "_get_subscription_manager", lambda: (_ for _ in ()).throw(RuntimeError("x")), raising=False
    )

    result = _balance()

    assert result["balance"] == 500.0
    assert result["source"] == "broker"
    assert result["wallet_status"] == "not_seeded"
    assert result["ledger_authoritative"] is False
    assert result["needs_reconciliation"] is True
    assert not manager.has_ledger_history(_user().sub), "a balance read wrote to the ledger"


# ── money rounding ───────────────────────────────────────────────────────────


def test_rounding_is_half_up_not_bankers(monkeypatch):
    """`round(2.675, 2)` is 2.67. A cent, every time, in the same direction."""
    from core.app_state import app_state

    from api import billing

    class _Broker:
        @staticmethod
        async def get_account():
            return SimpleNamespace(balance=2.675, margin_used=0.0)

    monkeypatch.setattr(app_state, "broker", _Broker(), raising=False)
    monkeypatch.setattr(app_state, "wallet_manager", None, raising=False)
    monkeypatch.setattr(
        billing, "_get_subscription_manager", lambda: (_ for _ in ()).throw(RuntimeError("x")), raising=False
    )

    result = _balance()

    assert result["balance"] == 2.68, (
        f"expected ROUND_HALF_UP to give 2.68, got {result['balance']} — that is banker's rounding"
    )


# ── a zero balance must not crash the lookup ─────────────────────────────────


@pytest.mark.parametrize(
    "account,label",
    [
        (SimpleNamespace(balance=0.0, margin_used=0.0), "object-style"),
        ({"balance": 0.0, "margin_used": 0.0}, "mapping-style"),
    ],
)
def test_a_zero_balance_does_not_crash_the_broker_read(account, label, monkeypatch):
    """`getattr(a, "balance", 0) or a.get("balance", 0)` conflated MISSING with ZERO.

    A broker reporting a genuine zero fell through to the mapping branch because
    0.0 is falsy; an object-style account has no `.get`, so it raised
    AttributeError into an `except` that logged at DEBUG. The user saw a number
    that came from somewhere else entirely, and nothing said so.

    Both shapes are tested because the fix has two branches and a fix that only
    works for the shape the test uses is not a fix.
    """
    from core.app_state import app_state

    from api import billing

    class _Broker:
        @staticmethod
        async def get_account():
            return account

    monkeypatch.setattr(app_state, "broker", _Broker(), raising=False)
    monkeypatch.setattr(app_state, "wallet_manager", None, raising=False)
    monkeypatch.setattr(
        billing, "_get_subscription_manager", lambda: (_ for _ in ()).throw(RuntimeError("x")), raising=False
    )

    result = _balance()

    assert result["balance"] == 0.0
    assert result["balance_known"] is True, f"a real zero from a {label} account read as unknown"
    assert result["source"] == "broker"


def test_a_nonzero_mapping_account_still_reads(monkeypatch):
    """The control for the above: the mapping branch must still return the value."""
    from core.app_state import app_state

    from api import billing

    class _Broker:
        @staticmethod
        async def get_account():
            return {"balance": 77.5, "margin_used": 2.25}

    monkeypatch.setattr(app_state, "broker", _Broker(), raising=False)
    monkeypatch.setattr(app_state, "wallet_manager", None, raising=False)
    monkeypatch.setattr(
        billing, "_get_subscription_manager", lambda: (_ for _ in ()).throw(RuntimeError("x")), raising=False
    )

    result = _balance()

    assert result["balance"] == 77.5
    assert result["frozen"] == 2.25


def test_a_raising_ledger_is_unknown_not_empty_and_does_not_fail_the_request(monkeypatch):
    """A ledger that raises has told us nothing, which is not "empty".

    `_ledger_view` used to have no guard after the rewrite: a wallet manager that
    raised would have taken the whole balance page down, or — worse, if the guard
    were placed differently — been read as a zero. It reports unknown and the
    legacy sources answer.
    """
    from core.app_state import app_state

    from api import billing

    class _RaisingLedger:
        def get_wallet(self, user_id):
            raise RuntimeError("ledger connection refused")

    class _Broker:
        @staticmethod
        async def get_account():
            return SimpleNamespace(balance=250.0, margin_used=0.0)

    monkeypatch.setattr(app_state, "wallet_manager", _RaisingLedger(), raising=False)
    monkeypatch.setattr(app_state, "broker", _Broker(), raising=False)
    monkeypatch.setattr(
        billing, "_get_subscription_manager", lambda: (_ for _ in ()).throw(RuntimeError("x")), raising=False
    )

    result = _balance()

    assert result["balance"] == 250.0
    assert result["ledger_balance"] is None
    assert result["needs_reconciliation"] is True
