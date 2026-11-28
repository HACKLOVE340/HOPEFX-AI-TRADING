# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A fiat withdrawal is initiated by an admin or superadmin, never by an ordinary user.

Owner rule (D-04/D-06, Lane 2 brief 2026-11-23): withdrawals are admin/superadmin
initiated only. `POST /api/payments/withdraw` depended on `require_kyc`, which
admits every KYC-verified user, so the rule was not what the code did (C-27).

The role check runs FIRST — before AML screening, the ledger balance check and
the debit — and it is in the handler body as well as the route, so a caller that
reaches the function directly cannot skip it.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


def _call(role, monkeypatch):
    from api import payments

    touched = []
    monkeypatch.setattr(payments, "_screen_withdrawal_for_aml", lambda *a: touched.append("aml"))
    monkeypatch.setattr(payments, "_refuse_withdrawal_above_ledger_balance", lambda *a: touched.append("ledger"))
    monkeypatch.setattr(payments, "_debit_wallet_for_withdrawal", lambda *a: touched.append("debit"))
    req = payments.FiatWithdrawRequest(amount=50.0, destination="bank", bank_reference="")
    user = SimpleNamespace(sub="u-1", email="u@example.test", role=role)
    try:
        return asyncio.run(payments.fiat_withdraw(req, user=user, _rl=None)), touched
    except Exception as exc:
        return exc, touched


@pytest.mark.parametrize("role", ["starter", "user", "trader", "professional", None, "ADMIN "])
def test_a_non_operator_is_refused_before_anything_runs(role, monkeypatch):
    from fastapi import HTTPException

    out, touched = _call(role, monkeypatch)
    assert isinstance(out, HTTPException) and out.status_code == 403
    assert touched == [], "no screening, balance read or debit for a refused caller"


@pytest.mark.parametrize("role", ["admin", "superadmin"])
def test_an_operator_reaches_the_existing_checks(role, monkeypatch):
    out, touched = _call(role, monkeypatch)
    assert touched == ["aml", "ledger", "debit"]


def test_the_route_declares_the_operator_dependency():
    from api import payments

    route = next(r for r in payments.router.routes if r.path.endswith("/withdraw"))
    deps = {d.call for d in route.dependant.dependencies}
    assert payments._require_withdrawal_operator in deps
