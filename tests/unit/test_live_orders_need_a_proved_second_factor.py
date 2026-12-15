"""A live order needs a PROVED second factor, not merely the absence of one.

Greptile P2 on PR 420 (owner decision 2026-12-06): ``_check_authority_ladder`` fed the gate
``factor_policy_satisfied(user)``, which is True for an account that never enrolled TOTP, so
a stolen password for an un-enrolled account satisfied the ladder's 2FA requirement. On the
live path the gate now reads the proved-factor claim. Paper orders are untouched.
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from api import trading

ORDER = SimpleNamespace(symbol="XAUUSD", side="buy", quantity=0.5, approval_token="tok")  # pragma: allowlist secret


def _user(*, verified: bool, required: bool):
    return SimpleNamespace(sub="u1", role="trader", two_factor_verified=verified, second_factor_required=required)


@pytest.fixture(autouse=True)
def _live_and_approval_ok(monkeypatch):
    """Isolate the factor rule: the store holds a valid approval for ORDER (2026-12-13 wiring)."""
    monkeypatch.setenv("BROKER_TYPE", "live")
    record = {
        "action": "place_order:XAUUSD:buy:0.5",
        "granted_level": "restricted",
        "operator_id": "u1",
        "approver_id": "approver-2",
        "created_at": time.time(),
        "expires_at": time.time() + 300,
    }
    with patch.object(trading, "_consume_order_approval", return_value=record) as consume:
        yield consume


def test_an_account_that_never_enrolled_a_factor_is_refused_on_a_live_order():
    with pytest.raises(HTTPException) as refusal:
        trading._check_authority_ladder(_user(verified=False, required=False), ORDER)
    assert refusal.value.status_code == 403
    assert "two-factor" in str(refusal.value.detail).lower()


def test_an_enrolled_account_that_did_not_prove_its_factor_is_refused():
    with pytest.raises(HTTPException) as refusal:
        trading._check_authority_ladder(_user(verified=False, required=True), ORDER)
    assert refusal.value.status_code == 403


def test_a_session_that_proved_its_factor_passes_this_check(_live_and_approval_ok):
    assert trading._check_authority_ladder(_user(verified=True, required=True), ORDER) is None  # no refusal
    assert _live_and_approval_ok.call_count == 1  # the approval was taken from the store


def test_an_unproved_session_does_not_spend_the_approval(_live_and_approval_ok):
    with pytest.raises(HTTPException) as refusal:
        trading._check_authority_ladder(_user(verified=False, required=True), ORDER)
    assert refusal.value.status_code == 403
    assert _live_and_approval_ok.call_count == 0


def test_the_refusal_names_the_way_forward():
    with pytest.raises(HTTPException) as refusal:
        trading._check_authority_ladder(_user(verified=False, required=False), ORDER)
    assert "enrol" in str(refusal.value.detail).lower()


def test_paper_orders_are_still_exempt(monkeypatch, _live_and_approval_ok):
    unproved = _user(verified=False, required=False)
    monkeypatch.setenv("BROKER_TYPE", "paper")
    assert trading._check_authority_ladder(unproved, ORDER) is None  # no refusal
    assert _live_and_approval_ok.call_count == 0  # returned before the store was read
    # the exemption is what let it through: the same unproved user is refused once the broker is live
    with pytest.raises(HTTPException) as refusal:
        trading._check_authority_ladder(unproved, ORDER, force_live=True)
    assert refusal.value.status_code == 403
