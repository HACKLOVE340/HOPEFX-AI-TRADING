"""Affiliate payout routes must not report more than they know.

Two defects in `api/monetization.py`, found while working
`CONFIG-STORE-WRITE-RESULT-DISCARDED` and both of them money-out:

* `POST /affiliate/{affiliate_id}/withdraw` filled a missing reference with
  `f"wd_{affiliate_id[:8]}"`, so a payout object without a `withdrawal_id` produced a
  fabricated receipt — the number a user quotes to support, present in no ledger.
* `PATCH /affiliate/{affiliate_id}/payment-method` caught every exception, logged at DEBUG,
  and returned `{"ok": true}` for the one write that decides where every future commission
  is sent.

The withdrawal route is graded WEAK in `artifacts/requirements_traceability.json` rather
than absent: `tests/integration/test_money_and_access_boundaries.py` covers its ownership
404s and its amount validation well, and neither is repeated here. What was missing, and
what these tests add, is what the route says about the thing it is paid to produce.
"""

from __future__ import annotations

import os

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("STARTUP_GATE", "false")
os.environ.setdefault("SECURITY_JWT_SECRET", "affiliate-payout-secret-32-chars!!")

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user

pytestmark = pytest.mark.integration

#: Declared decorator paths, used to build every URL below.
WITHDRAW = "/affiliate/{affiliate_id}/withdraw"
PAYMENT_METHOD = "/affiliate/{affiliate_id}/payment-method"
PREFIX = "/api/monetization"

AFF = "aff-owner"
USER = "affiliate-owner-user"


class _Affiliate:
    """Owned by the caller, so `_assert_affiliate_owner` lets the request through."""

    user_id = USER


class Manager:
    """The two manager methods this pair of routes depends on, with a recorded call log.

    `update_result` exists because the real `update_payment_method` only ever returns `True`
    (it raises `ValueError` for a missing affiliate, and `_assert_affiliate_owner` has already
    404'd by then). The `False` branch is therefore a guard for the contract the bool
    announces, not a live path — tested so that a future `_persist` that returns quietly on
    failure cannot re-invent the bug this commit fixed.
    """

    def __init__(self, *, payout=None, update_result: bool = True, raises: Exception | None = None) -> None:
        self.calls: list[tuple] = []
        self._payout = payout
        self._update_result = update_result
        self._raises = raises

    def get_affiliate(self, affiliate_id):
        return _Affiliate() if affiliate_id == AFF else None

    def request_withdrawal(self, affiliate_id, amount):
        self.calls.append(("withdraw", affiliate_id, amount))
        if self._raises:
            raise self._raises
        return self._payout

    def update_payment_method(self, affiliate_id, details):
        self.calls.append(("method", affiliate_id, dict(details)))
        if self._raises:
            raise self._raises
        return self._update_result


def _client(monkeypatch, manager: Manager) -> TestClient:
    import api.monetization as mon

    monkeypatch.setattr(mon, "affiliate_manager", manager)
    app = FastAPI()
    app.include_router(mon.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=USER, role="trader")
    return TestClient(app, raise_server_exceptions=False)


# ── the withdrawal reference ──────────────────────────────────────────────────
def test_a_payout_reference_is_the_managers_own(monkeypatch):
    class _Payout:
        withdrawal_id = "wd_real_0001"

    c = _client(monkeypatch, Manager(payout=_Payout()))
    res = c.post(PREFIX + WITHDRAW.format(affiliate_id=AFF), json={"amount": 50.0})

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["withdrawal_id"] == "wd_real_0001"
    assert body["reference_recorded"] is True
    assert body["ok"] is True


def test_a_missing_reference_is_reported_as_missing_not_invented(monkeypatch):
    """The exact line this commit removed: `getattr(result, "withdrawal_id", f"wd_{id[:8]}")`.

    A payout the manager accepted *has* happened, so refusing here would be its own lie; the
    fix is to report the reference as absent and say so in the body, loudly enough that no
    reader mistakes a null for a successful receipt.
    """

    class _Bare:  # no withdrawal_id at all
        pass

    c = _client(monkeypatch, Manager(payout=_Bare()))
    res = c.post(PREFIX + WITHDRAW.format(affiliate_id=AFF), json={"amount": 50.0})

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["withdrawal_id"] is None, body
    assert body["reference_recorded"] is False
    assert "wd_aff-own" not in res.text, "a reference fabricated from the affiliate id came back"


def test_an_overspend_refusal_keeps_the_managers_reason(monkeypatch):
    """`ValueError` is the manager saying "your request is refused", and it used to arrive as
    `Payment processing error.`, which reads as if the platform broke. The amounts in the
    message are what the affiliate acts on."""
    c = _client(monkeypatch, Manager(raises=ValueError("Requested withdrawal $500 exceeds pending commissions $120")))

    res = c.post(PREFIX + WITHDRAW.format(affiliate_id=AFF), json={"amount": 500.0})

    assert res.status_code == 400, res.text
    assert "exceeds pending commissions $120" in res.json()["detail"]
    assert "payment" in res.json()["detail"].lower(), "the client must see what was refused about"


def test_an_infrastructure_failure_is_not_reported_as_a_bad_request(monkeypatch):
    """Everything that is not a domain refusal is the platform's fault, and the caller needs
    to know a retry might double-pay rather than that their amount was wrong."""
    c = _client(monkeypatch, Manager(raises=RuntimeError("connection pool exhausted")))

    res = c.post(PREFIX + WITHDRAW.format(affiliate_id=AFF), json={"amount": 50.0})

    assert res.status_code == 503, res.text
    assert "No payout reference was issued" in res.json()["detail"]
    assert "ok" not in res.json(), res.json()


# ── the payment method ────────────────────────────────────────────────────────
def test_a_recorded_payment_method_change_reports_success(monkeypatch):
    m = Manager(update_result=True)
    c = _client(monkeypatch, m)

    res = c.patch(
        PREFIX + PAYMENT_METHOD.format(affiliate_id=AFF),
        json={"method": "usdc", "wallet": "0xabc"},
    )

    assert res.status_code == 200, res.text
    assert res.json() == {"ok": True, "affiliate_id": AFF}
    assert m.calls == [("method", AFF, {"method": "usdc", "wallet": "0xabc"})]


def test_an_unrecorded_payment_method_change_refuses(monkeypatch):
    """The bug in its plainest form: `{"ok": true}` came from inside the exception handler.

    Money going to the wrong address is not a stale number nobody acts on, which is the
    distinction this repository draws between a best-effort snapshot and a write that
    decides where value lands.
    """
    m = Manager(update_result=False)
    c = _client(monkeypatch, m)

    res = c.patch(PREFIX + PAYMENT_METHOD.format(affiliate_id=AFF), json={"wallet": "0xnew"})

    assert res.status_code == 503, res.text
    assert "payouts still go where they did before" in res.json()["detail"]
    assert m.calls == [("method", AFF, {"wallet": "0xnew"})], "the refusal must follow the attempt"


def test_a_payment_method_failure_is_not_silently_ok(monkeypatch):
    m = Manager(raises=RuntimeError("persist failed"))
    c = _client(monkeypatch, m)

    res = c.patch(PREFIX + PAYMENT_METHOD.format(affiliate_id=AFF), json={"wallet": "0xnew"})

    assert res.status_code == 503, res.text
    assert res.json().get("ok") is not True
