# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""An admin-initiated withdrawal names the user it is for (owner decision 2026-11-24).

Withdrawals are admin/superadmin initiated only (ad20b8a58), but the route could
only debit the CALLER's own wallet, so an admin could not withdraw for the user
whose money it is. The owner approved: the request carries `for_user_id` (admin
only, because only admins reach the route at all), AML screening and the balance
check run against THAT user, THAT user's wallet is debited, and an audit record
names who initiated it — written before the debit, and the withdrawal is refused
if the audit record cannot be persisted.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def calls(monkeypatch):
    from api import payments

    seen: list[tuple[str, str]] = []
    monkeypatch.setattr(payments, "_screen_withdrawal_for_aml", lambda u, a: seen.append(("aml", u.sub)))
    monkeypatch.setattr(
        payments, "_refuse_withdrawal_above_ledger_balance", lambda u, a: seen.append(("balance", u.sub))
    )
    monkeypatch.setattr(payments, "_debit_wallet_for_withdrawal", lambda u, a, r: seen.append(("debit", u.sub)))
    monkeypatch.setattr(payments, "resolve_withdrawal_mode", lambda wm, sub: (False, "flag off"))
    monkeypatch.setattr(payments, "_withdrawal_received_message", lambda a, r, u=None: "received")
    audits: list[dict] = []

    def audit(operator, action, detail=""):
        audits.append({"operator": operator.sub, "action": action, "detail": detail})
        seen.append(("audit", operator.sub))

    monkeypatch.setattr(payments, "_audit_withdrawal_on_behalf", audit)
    return seen, audits


def _withdraw(for_user_id=None, role="admin"):
    from api import payments

    req = payments.FiatWithdrawRequest(amount=50.0, destination="bank_account", for_user_id=for_user_id)
    admin = SimpleNamespace(sub="admin-1", email="a@example.test", role=role)
    return asyncio.run(payments.fiat_withdraw(req, user=admin, _rl=None))


def test_an_on_behalf_withdrawal_screens_checks_and_debits_the_named_user(calls):
    seen, audits = calls
    out = _withdraw(for_user_id="user-42")
    assert [c for c in seen if c[0] != "audit"] == [("aml", "user-42"), ("balance", "user-42"), ("debit", "user-42")]
    assert out["for_user_id"] == "user-42" and out["initiated_by"] == "admin-1"


def test_the_audit_record_names_the_admin_and_is_written_before_the_debit(calls):
    seen, audits = calls
    _withdraw(for_user_id="user-42")
    (record,) = audits
    assert record["operator"] == "admin-1"
    assert record["detail"]["for_user_id"] == "user-42" and record["detail"]["amount_usd"] == 50.0
    assert record["detail"]["reference"]
    assert seen.index(("audit", "admin-1")) < seen.index(("debit", "user-42"))


def test_no_audit_record_means_no_withdrawal(calls, monkeypatch):
    from fastapi import HTTPException

    from api import payments

    seen, _ = calls

    def broken(*_a, **_k):
        raise RuntimeError("audit chain unavailable")

    monkeypatch.setattr(payments, "_audit_withdrawal_on_behalf", broken)
    with pytest.raises(HTTPException) as info:
        _withdraw(for_user_id="user-42")
    assert info.value.status_code == 503
    assert ("debit", "user-42") not in seen


def test_without_for_user_id_the_admin_withdraws_from_their_own_wallet_unaudited_as_before(calls):
    seen, audits = calls
    out = _withdraw()
    assert [c[1] for c in seen] == ["admin-1", "admin-1", "admin-1"]
    assert audits == [] and out.get("for_user_id") is None


@pytest.mark.parametrize("bad", ["", "   ", "x" * 101])
def test_a_malformed_for_user_id_is_refused(bad):
    from pydantic import ValidationError

    from api import payments

    with pytest.raises(ValidationError):
        payments.FiatWithdrawRequest(amount=50.0, for_user_id=bad)


def test_a_non_operator_still_cannot_withdraw_for_anyone(calls):
    from fastapi import HTTPException

    seen, audits = calls
    with pytest.raises(HTTPException) as info:
        _withdraw(for_user_id="user-42", role="trader")
    assert info.value.status_code == 403
    assert seen == [] and audits == []
