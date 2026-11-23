# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""With `WITHDRAWAL_DEBITS_LEDGER` off, a withdrawal still cannot exceed the ledger.

Before this check, the default (flag off) handler accepted any amount above the
minimum and returned 202 "payout NOT QUEUED" regardless of the account's balance.
The guard reads the same ledger `debit_wallet` checks, so the refusal a user sees
is the same whether the flag is on or off. It must never write a debit row when
the flag is off: that stays the ADR 0021 decision.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy.orm import sessionmaker


def _request(amount: float):
    from api.payments import FiatWithdrawRequest

    return FiatWithdrawRequest(amount=amount, destination="bank", bank_reference="")


async def _withdraw(amount: float, sub: str = "user-flagoff-1"):
    from api.auth import TokenPayload
    from api.payments import fiat_withdraw

    # Withdrawals are admin/superadmin initiated only (owner rule D-04/D-06).
    return await fiat_withdraw(_request(amount), user=TokenPayload(sub=sub, role="admin"), _rl=None)


@pytest.fixture
def flag_off(sync_db_engine, db_tables, monkeypatch):
    """A real ledger and a real AML gate, with the flag explicitly OFF."""
    from compliance import aml
    from core.app_state import app_state
    from database.models import WalletTransaction
    from payments.wallet import WalletManager

    factory = sessionmaker(bind=sync_db_engine)
    with factory() as s:
        s.query(WalletTransaction).delete()
        s.commit()

    wm = WalletManager(session_factory=factory)
    monkeypatch.setattr(app_state, "wallet_manager", wm, raising=False)
    monkeypatch.setenv("WITHDRAWAL_DEBITS_LEDGER", "false")
    monkeypatch.setattr(aml, "_aml_gate", aml.AMLGate(session_factory=factory), raising=False)

    def fund(amount: str, user_id: str = "user-flagoff-1") -> None:
        ok, msg, _ = wm.credit_wallet(user_id, Decimal(amount), reference=f"seed:{user_id}:{amount}")
        assert ok, f"seeding the wallet failed: {msg}"

    def debit_rows(user_id: str = "user-flagoff-1") -> list:
        with factory() as s:
            return s.query(WalletTransaction).filter_by(user_id=user_id, transaction_type="withdrawal").all()

    return wm, fund, debit_rows


@pytest.mark.asyncio
async def test_flag_off_over_balance_is_refused_402(flag_off):
    from fastapi import HTTPException

    _wm, fund, debit_rows = flag_off
    fund("20.00")

    with pytest.raises(HTTPException) as exc:
        await _withdraw(50.0)

    assert exc.value.status_code == 402, f"expected 402, got {exc.value.status_code}"
    assert "Insufficient funds" in exc.value.detail
    assert debit_rows() == [], "a refused withdrawal wrote a debit row"


@pytest.mark.asyncio
async def test_flag_off_exact_balance_is_accepted_and_still_writes_nothing(flag_off):
    """The boundary: equal to the balance passes. The flag still decides whether a debit is written."""
    _wm, fund, debit_rows = flag_off
    fund("50.00")

    result = await _withdraw(50.0)

    assert result["status"] == "pending"
    assert debit_rows() == [], "the flag is off and a debit row was written anyway"


@pytest.mark.asyncio
async def test_flag_off_within_balance_is_accepted_and_balance_is_untouched(flag_off):
    wm, fund, debit_rows = flag_off
    fund("500.00")

    result = await _withdraw(50.0)

    assert result["status"] == "pending"
    assert debit_rows() == []
    assert wm.get_balance("user-flagoff-1")["subscription_balance"] == Decimal("500.00")


@pytest.mark.asyncio
async def test_flag_off_no_wallet_is_404(flag_off):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        await _withdraw(50.0, sub="user-with-no-wallet")

    assert exc.value.status_code == 404, f"expected 404, got {exc.value.status_code}"


@pytest.mark.asyncio
async def test_flag_off_unwired_ledger_fails_closed_503(flag_off, monkeypatch):
    from fastapi import HTTPException

    from core.app_state import app_state

    monkeypatch.setattr(app_state, "wallet_manager", None, raising=False)

    with pytest.raises(HTTPException) as exc:
        await _withdraw(50.0)

    assert exc.value.status_code == 503, "an unverifiable balance must not be accepted"


# ── what the caller is told ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_the_message_does_not_say_queued_when_the_ledger_is_off(flag_off):
    """Nothing is queued: no payout provider is configured. The message says what happened."""
    _wm, fund, _rows = flag_off
    fund("500.00")

    result = await _withdraw(50.0)

    assert "queued" not in result["message"].lower()
    assert result["reference"] in result["message"]
    assert "no funds have been deducted" in result["message"]
    assert result["balance_deducted"] is False
    assert "estimated_arrival" not in result, "no payout is sent, so no arrival time may be promised"


@pytest.mark.asyncio
async def test_the_message_says_deducted_when_the_ledger_is_on(flag_off, monkeypatch):
    _wm, fund, debit_rows = flag_off
    fund("500.00")
    monkeypatch.setenv("WITHDRAWAL_DEBITS_LEDGER", "true")

    result = await _withdraw(50.0)

    assert len(debit_rows()) == 1, "the ledger is on, so the debit must be recorded"
    assert "has been deducted from your wallet balance" in result["message"]
    assert result["balance_deducted"] is True
    assert "estimated_arrival" not in result
    assert "queued" not in result["message"].lower()
