"""A live order needs a PROVED second factor, not merely the absence of one.

Greptile P2 on PR 420 (owner decision 2026-12-06): ``_check_authority_ladder`` fed the gate
``factor_policy_satisfied(user)``, which is True for an account that never enrolled TOTP, so
a stolen password for an un-enrolled account satisfied the ladder's 2FA requirement. On the
live path the gate now reads the proved-factor claim. Paper orders are untouched.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from api import trading

ORDER = SimpleNamespace(symbol="XAUUSD", approval_token="tok")  # pragma: allowlist secret


def _user(*, verified: bool, required: bool):
    return SimpleNamespace(sub="u1", role="trader", two_factor_verified=verified, second_factor_required=required)


@pytest.fixture(autouse=True)
def _live_and_approval_ok(monkeypatch):
    """Isolate the factor rule: the approval-token part of the gate is satisfied."""
    monkeypatch.setenv("BROKER_TYPE", "live")
    with patch("ai.authority.ladder.AuthorityGate.check", return_value=None) as check:
        yield check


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
    trading._check_authority_ladder(_user(verified=True, required=True), ORDER)
    assert _live_and_approval_ok.call_args.kwargs["_2fa_verified"] is True


def test_the_refusal_names_the_way_forward():
    with pytest.raises(HTTPException) as refusal:
        trading._check_authority_ladder(_user(verified=False, required=False), ORDER)
    assert "enrol" in str(refusal.value.detail).lower()


def test_paper_orders_are_still_exempt(monkeypatch, _live_and_approval_ok):
    unproved = _user(verified=False, required=False)
    monkeypatch.setenv("BROKER_TYPE", "paper")
    assert trading._check_authority_ladder(unproved, ORDER) is None  # no refusal
    assert _live_and_approval_ok.call_count == 0  # returned before the gate was built
    # the exemption is what let it through: the same unproved user is refused once the broker is live
    with pytest.raises(HTTPException) as refusal:
        trading._check_authority_ladder(unproved, ORDER, force_live=True)
    assert refusal.value.status_code == 403
