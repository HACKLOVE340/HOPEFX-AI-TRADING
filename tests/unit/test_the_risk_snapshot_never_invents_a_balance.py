# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_the_risk_snapshot_never_invents_a_balance.py
=============================================================
``GET /api/trading/risk`` is the risk snapshot the platform's own UI reads, and
since 2026-10-02 the AI assistant's ``risk_status`` tool reads it too — so what
it says is what a model repeats to a user as fact.

Two defects, both of the shape this repository keeps finding in money paths:

* ``float(getattr(account, "balance", 100_000.0) or 100_000.0)`` — a real
  balance of **zero** is falsy, so an emptied account was reported as holding
  **100,000**. The same conflation `BALANCE-ZERO-RAISES` fixed in billing.
* Any failure returned a body of zeros byte-identical to a flat, healthy
  account with no positions, logged at DEBUG (off in production).

The response keeps every field the UI reads and adds ``available``; a failed
read says ``available: false`` with a reason instead of passing for a quiet day.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

_SECRET = "test-only-jwt-secret-key-minimum-32-chars!!"  # pragma: allowlist secret


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SECURITY_JWT_SECRET", _SECRET)
    from api.trading import router

    app = FastAPI()
    app.include_router(router)
    now = int(time.time())
    token = jwt.encode({"sub": "u-risk", "role": "trader", "exp": now + 3600, "iat": now, "type": "access"}, _SECRET)
    c = TestClient(app, raise_server_exceptions=False)
    c.headers["Authorization"] = f"Bearer {token}"
    return c


def _broker(balance, equity=None, positions=()):
    account = SimpleNamespace(
        balance=balance, equity=balance if equity is None else equity, margin_used=0.0, daily_pnl=0.0
    )
    return SimpleNamespace(
        get_account_info=lambda: account,
        get_positions=lambda: list(positions),
        get_equity_history=lambda: [],
    )


def _use(monkeypatch, broker):
    """Route the account read through the registry resolver the route now uses.

    `get_account_risk_snapshot` resolves via `_resolve_account` (AccountRegistry)
    and no longer reads `app_state.broker` directly, so the fake broker is
    injected at that boundary. A None broker is an unavailable account.
    """
    monkeypatch.setattr("api.trading.app_state", SimpleNamespace(broker=broker))

    async def _resolve(user_id):
        reason = None if broker is not None else "no broker configured for this account"
        return SimpleNamespace(broker=broker, isolated=False, reason=reason)

    monkeypatch.setattr("api.trading._resolve_account", _resolve)


def test_a_zero_balance_is_reported_as_zero(client, monkeypatch):
    _use(monkeypatch, _broker(0.0))
    body = client.get("/api/trading/risk").json()
    assert body["balance"] == 0.0, "an empty account was reported as holding money"
    assert body["equity"] == 0.0
    assert body["available"] is True


def test_a_failed_read_says_so_instead_of_reading_as_a_flat_account(client, monkeypatch):
    def boom():
        raise RuntimeError("broker offline")

    _use(monkeypatch, SimpleNamespace(get_account_info=boom))
    body = client.get("/api/trading/risk").json()
    assert body["available"] is False
    assert "broker" in body["reason"].lower() or "unavailable" in body["reason"].lower()
    # The fields the UI reads are still present, so nothing that renders this breaks.
    for key in ("daily_pnl", "open_positions", "kill_switch", "balance", "equity"):
        assert key in body


def test_no_broker_is_not_a_measurement(client, monkeypatch):
    _use(monkeypatch, None)
    body = client.get("/api/trading/risk").json()
    assert body["available"] is False


def test_a_real_account_is_reported_as_it_is(client, monkeypatch):
    _use(monkeypatch, _broker(5000.0, 4900.0, positions=[object(), object()]))
    body = client.get("/api/trading/risk").json()
    assert body["available"] is True
    assert body["balance"] == 5000.0 and body["equity"] == 4900.0
    assert body["open_positions"] == 2
