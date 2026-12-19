# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""RISK-AUD-04 / OMS-AUD-06: a risk-approval token approves one order, briefly.

``enforce_order_authorization`` accepted any non-empty ``risk_approval_token``.
Owner decision (2026-11-24): sizing registers what it approved; every check
verifies symbol, side, quantity and age without using the token up; the broker
send uses it up; an unknown token is refused in enforce mode; TTL 120 s.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean_registry(monkeypatch):
    from risk import approval_tokens

    approval_tokens.reset_for_testing()
    monkeypatch.delenv("RISK_APPROVAL_TTL_S", raising=False)
    yield
    approval_tokens.reset_for_testing()


@pytest.fixture
def enforce(monkeypatch):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", "enforce")


def _order(token="rat-1", symbol="XAU_USD", side="BUY", quantity=1.0, decision_id="dec-1"):
    return {
        "risk_approval_token": token,
        "decision_id": decision_id,
        "symbol": symbol,
        "side": side,
        "quantity": quantity,
    }


def _issue(token="rat-1", symbol="XAU_USD", side="long", quantity=1.0, now=None):
    from risk import approval_tokens

    assert approval_tokens.issue(token, symbol, side, quantity, now=now)


# ── the registry ────────────────────────────────────────────────────────────


def test_the_default_validity_limit_is_120_seconds():
    from risk import approval_tokens

    assert approval_tokens.DEFAULT_TTL_S == 120.0
    assert approval_tokens.ttl_seconds() == 120.0


@pytest.mark.parametrize(
    ("symbol", "side", "quantity"),
    [("XAU_USD", "BUY", 1.0), ("XAU_USD", "long", 0.5), ("XAU_USD", "buy", 1.0)],
)
def test_a_matching_order_is_approved(symbol, side, quantity):
    from risk import approval_tokens

    _issue()
    assert approval_tokens.check("rat-1", symbol, side, quantity) is None


@pytest.mark.parametrize(
    ("token", "symbol", "side", "quantity", "why"),
    [
        ("rat-unknown", "XAU_USD", "BUY", 1.0, "unknown"),
        ("rat-1", "EUR_USD", "BUY", 1.0, "issued for"),
        ("rat-1", "XAU_USD", "SELL", 1.0, "issued for a BUY"),
        ("rat-1", "XAU_USD", "BUY", 1.5, "exceeds"),
        ("rat-1", "XAU_USD", "BUY", float("nan"), "cannot be checked"),
        ("rat-1", "XAU_USD", "hold", 1.0, "issued for a BUY"),
    ],
)
def test_a_token_does_not_approve_a_different_order(token, symbol, side, quantity, why):
    from risk import approval_tokens

    _issue()
    reason = approval_tokens.check(token, symbol, side, quantity)
    assert reason is not None and why in reason


def test_a_token_expires():
    from risk import approval_tokens

    _issue(now=1000.0)
    assert approval_tokens.check("rat-1", "XAU_USD", "BUY", 1.0, now=1119.0) is None
    reason = approval_tokens.check("rat-1", "XAU_USD", "BUY", 1.0, now=1121.0)
    assert reason is not None and "expired" in reason


@pytest.mark.parametrize("bad", ["abc", "0", "-5", "nan", "inf"])
def test_an_unusable_ttl_refuses(monkeypatch, bad):
    from risk import approval_tokens

    _issue()
    monkeypatch.setenv("RISK_APPROVAL_TTL_S", bad)
    assert approval_tokens.check("rat-1", "XAU_USD", "BUY", 1.0) is not None


def test_checks_do_not_use_the_token_up_but_a_send_does():
    from risk import approval_tokens

    _issue()
    for _ in range(3):
        assert approval_tokens.check("rat-1", "XAU_USD", "BUY", 1.0) is None
    assert approval_tokens.consume("rat-1", "XAU_USD", "BUY", 1.0) is None
    reason = approval_tokens.consume("rat-1", "XAU_USD", "BUY", 1.0)
    assert reason is not None and "already used" in reason
    assert approval_tokens.check("rat-1", "XAU_USD", "BUY", 1.0) is not None


# ── sizing registers what it approved ───────────────────────────────────────


def test_size_order_registers_its_token():
    from risk import approval_tokens
    from risk.manager import RiskManager

    rm = RiskManager()
    rm.update_equity(100_000.0)
    sized = rm.calculate_position_size(symbol="XAU_USD", entry_price=3300.0, account_equity=100_000.0, data_quality=1.0)
    assert sized.quantity > 0
    assert approval_tokens.check(sized.risk_approval_token, "XAU_USD", "BUY", sized.quantity) is None
    assert approval_tokens.check(sized.risk_approval_token, "XAU_USD", "SELL", sized.quantity) is not None
    assert approval_tokens.check(sized.risk_approval_token, "XAU_USD", "BUY", sized.quantity * 2) is not None


# ── enforcement ─────────────────────────────────────────────────────────────


def test_enforce_mode_refuses_a_token_sizing_never_issued(enforce):
    from invariants.enforcement import enforce_order_authorization

    assert enforce_order_authorization(_order(token="rat-forged")).allowed is False


def test_enforce_mode_refuses_an_order_larger_than_approved(enforce):
    from invariants.enforcement import enforce_order_authorization

    _issue(quantity=1.0)
    assert enforce_order_authorization(_order(quantity=5.0)).allowed is False


def test_enforce_mode_allows_the_approved_order_at_every_check(enforce):
    from invariants.enforcement import enforce_order_authorization

    _issue()
    for _ in range(3):
        assert enforce_order_authorization(_order()).allowed is True


def test_enforce_mode_allows_one_send_only(enforce):
    from invariants.enforcement import enforce_order_authorization

    _issue()
    assert enforce_order_authorization(_order(), consume=True).allowed is True
    assert enforce_order_authorization(_order(), consume=True).allowed is False


def test_an_order_object_with_direction_is_read(enforce):
    from invariants.enforcement import enforce_order_authorization

    _issue(side="short")
    order = SimpleNamespace(
        risk_approval_token="rat-1", decision_id="d", symbol="XAU_USD", direction="short", quantity=1.0, metadata={}
    )
    assert enforce_order_authorization(order).allowed is True


def test_monitor_mode_still_only_logs():
    from invariants.enforcement import enforce_order_authorization

    result = enforce_order_authorization(_order(token="rat-forged"))
    assert result.allowed is True
    assert result.violations, "the unbound token must still be reported in monitor mode"


# ── the broker send uses the token up ───────────────────────────────────────


def test_the_smart_router_send_uses_the_token_up(enforce):
    from execution.smart_router import SmartRouter

    class _Broker:
        calls = 0

        async def place_order(self, request):
            type(self).calls += 1
            return {"status": "filled", "success": True, "order_id": "o", "fill_price": 3300.0, "quantity": 1.0}

    router = SmartRouter()
    router.add_broker("primary", _Broker())
    _issue()
    request = dict(_order(), direction="long", order_id="c-1")

    async def route():
        decision = SimpleNamespace()
        first = await router._execute_with_fallback(dict(request), [("primary", 1.0)], decision)
        second = await router._execute_with_fallback(dict(request), [("primary", 1.0)], decision)
        return first, second

    first, second = asyncio.run(route())
    assert first.get("status") != "rejected" or "unauthorized" not in str(first.get("reason"))
    assert second["status"] == "rejected" and "unauthorized" in second["reason"]
    assert _Broker.calls == 1, "a used-up token sent a second order"


def test_reissuing_a_consumed_token_does_not_reactivate_it():
    from risk import approval_tokens

    assert approval_tokens.issue("rat-once", "XAUUSD", "BUY", 1.0, now=1000.0)
    assert approval_tokens.consume("rat-once", "XAUUSD", "BUY", 1.0, now=1001.0) is None
    assert approval_tokens.issue("rat-once", "XAUUSD", "BUY", 1.0, now=1002.0) is False
    assert approval_tokens.consume("rat-once", "XAUUSD", "BUY", 1.0, now=1003.0) is not None


def test_reissuing_an_unspent_token_cannot_change_its_binding():
    from risk import approval_tokens

    assert approval_tokens.issue("rat-once", "XAUUSD", "BUY", 1.0, now=1000.0)
    assert approval_tokens.issue("rat-once", "EURUSD", "SELL", 5.0, now=1001.0) is False
    assert approval_tokens.check("rat-once", "XAUUSD", "BUY", 1.0, now=1002.0) is None
    assert approval_tokens.check("rat-once", "EURUSD", "SELL", 5.0, now=1002.0) is not None


def test_registry_capacity_refuses_without_evicting_unexpired_tokens(monkeypatch):
    from risk import approval_tokens

    monkeypatch.setattr(approval_tokens, "_MAX_ENTRIES", 2)
    assert approval_tokens.issue("rat-1", "XAUUSD", "BUY", 1.0, now=1000.0)
    assert approval_tokens.issue("rat-2", "XAUUSD", "BUY", 1.0, now=1000.0)
    assert approval_tokens.consume("rat-1", "XAUUSD", "BUY", 1.0, now=1001.0) is None
    assert approval_tokens.issue("rat-3", "XAUUSD", "BUY", 1.0, now=1002.0) is False
    assert approval_tokens.consume("rat-1", "XAUUSD", "BUY", 1.0, now=1003.0) is not None
    assert approval_tokens.check("rat-2", "XAUUSD", "BUY", 1.0, now=1003.0) is None
    assert approval_tokens.issue("rat-3", "XAUUSD", "BUY", 1.0, now=1121.0) is True


def test_sizing_refuses_if_token_cannot_be_registered(monkeypatch):
    from risk import approval_tokens
    from risk.manager import RiskManager

    monkeypatch.setattr(approval_tokens, "issue", lambda *_args, **_kwargs: False)
    rm = RiskManager()
    rm.update_equity(100_000.0)
    sized = rm.calculate_position_size(symbol="XAU_USD", entry_price=3300.0, account_equity=100_000.0, data_quality=1.0)
    assert sized.quantity == 0
    assert not sized.risk_approval_token


@pytest.mark.parametrize("outcome", [None, "yes", RuntimeError("registry unavailable")])
def test_sizing_refuses_ambiguous_or_failed_token_registration(monkeypatch, outcome):
    from risk import approval_tokens
    from risk.manager import RiskManager

    def issue(*_args, **_kwargs):
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(approval_tokens, "issue", issue)
    rm = RiskManager()
    rm.update_equity(100_000.0)
    sized = rm.calculate_position_size(symbol="XAU_USD", entry_price=3300.0, account_equity=100_000.0, data_quality=1.0)
    assert sized.quantity == 0
    assert not sized.risk_approval_token


def test_concurrent_duplicate_issuance_has_only_one_winner():
    from concurrent.futures import ThreadPoolExecutor

    from risk import approval_tokens

    def issue(_):
        return approval_tokens.issue("rat-shared", "XAUUSD", "BUY", 1.0)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(issue, range(32)))
    assert results.count(True) == 1
    assert results.count(False) == 31
    assert approval_tokens.consume("rat-shared", "XAUUSD", "BUY", 1.0) is None
    assert approval_tokens.consume("rat-shared", "XAUUSD", "BUY", 1.0) is not None
