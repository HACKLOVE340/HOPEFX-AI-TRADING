# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""auth.router account endpoints: 2FA lifecycle, /me, and session listing/revocation.

The auth service and the database session are replaced; the caller identity is
supplied through FastAPI's dependency override, so token handling is not under test here.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import auth.router as router_mod

USER = "user-42"


@pytest.fixture
def svc(monkeypatch):
    mock = MagicMock()
    monkeypatch.setattr(router_mod, "_svc", lambda: mock)
    return mock


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router_mod.router)
    app.dependency_overrides[router_mod._get_current_user_id] = lambda: USER
    return TestClient(app, raise_server_exceptions=False)


# ── 2FA lifecycle ───────────────────────────────────────────────────────────


def test_2fa_setup_returns_the_provisioning_uri_and_secret(client, svc):
    svc.setup_2fa.return_value = (True, "otpauth://totp/x?secret=ABC", "ABC")
    r = client.post("/api/auth/2fa/setup")
    assert r.status_code == 200
    body = r.json()
    assert body["provisioning_uri"].startswith("otpauth://")
    assert body["secret"] == "ABC"
    svc.setup_2fa.assert_called_once_with(USER)


def test_2fa_setup_refusal_is_a_400_with_the_reason(client, svc):
    svc.setup_2fa.return_value = (False, "2FA is already enabled", None)
    r = client.post("/api/auth/2fa/setup")
    assert r.status_code == 400
    assert r.json()["detail"] == "2FA is already enabled"


def test_2fa_confirm_with_a_valid_code_activates_it(client, svc):
    svc.confirm_2fa.return_value = (True, "2FA enabled")
    r = client.post("/api/auth/2fa/confirm", json={"code": "123456"})
    assert r.status_code == 200
    svc.confirm_2fa.assert_called_once_with(USER, "123456")


def test_2fa_confirm_with_a_bad_code_is_refused(client, svc):
    svc.confirm_2fa.return_value = (False, "Invalid code")
    r = client.post("/api/auth/2fa/confirm", json={"code": "000000"})
    assert r.status_code == 400


def test_2fa_disable_requires_a_valid_code(client, svc):
    svc.disable_2fa.return_value = (False, "Invalid code")
    assert client.post("/api/auth/2fa/disable", json={"code": "000000"}).status_code == 400

    svc.disable_2fa.return_value = (True, "2FA disabled")
    r = client.post("/api/auth/2fa/disable", json={"code": "654321"})
    assert r.status_code == 200
    svc.disable_2fa.assert_called_with(USER, "654321")


# ── /me ─────────────────────────────────────────────────────────────────────


def test_me_returns_the_profile_of_the_caller(client, svc):
    svc.get_user_by_id.return_value = SimpleNamespace(
        id=USER,
        email="a@example.com",
        username="alice",
        role="user",
        status="active",
        is_email_verified=True,
        kyc_status="none",
        totp_enabled=False,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        last_login_at=None,
    )
    r = client.get("/api/auth/me")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == USER
    assert body["totp_enabled"] is False
    assert body["last_login_at"] is None
    svc.get_user_by_id.assert_called_once_with(USER)


def test_me_for_a_deleted_user_is_a_404(client, svc):
    svc.get_user_by_id.return_value = None
    r = client.get("/api/auth/me")
    assert r.status_code == 404


# ── sessions ────────────────────────────────────────────────────────────────


def _fake_session_factory(monkeypatch, rows=None, one=None):
    """Replace database.connection.SessionLocal with a session double."""
    import database.connection as conn

    session = MagicMock()
    chain = session.query.return_value
    chain.filter.return_value.order_by.return_value.all.return_value = rows or []
    chain.filter_by.return_value.first.return_value = one
    monkeypatch.setattr(conn, "SessionLocal", lambda: session)
    return session


def test_list_sessions_returns_only_the_active_ones_as_dicts(client, monkeypatch):
    now = datetime.now(UTC)
    rows = [
        SimpleNamespace(
            id="s-1",
            ip_address="10.0.0.5",
            device_info="Chrome",
            created_at=now,
            expires_at=now + timedelta(days=1),
            revoked_at=None,
            is_revoked=False,
        )
    ]
    _fake_session_factory(monkeypatch, rows=rows)
    r = client.get("/api/auth/sessions")
    assert r.status_code == 200
    sessions = r.json()["sessions"]
    assert len(sessions) == 1
    assert sessions[0]["session_id"] == "s-1"
    assert sessions[0]["is_revoked"] is False
    assert sessions[0]["created_at"] == now.isoformat()


def test_list_sessions_with_no_rows_is_an_empty_list(client, monkeypatch):
    _fake_session_factory(monkeypatch, rows=[])
    assert client.get("/api/auth/sessions").json() == {"sessions": []}


def test_revoke_one_session_marks_it_revoked_and_commits(client, monkeypatch):
    target = SimpleNamespace(id="s-9", is_revoked=False, revoked_at=None)
    session = _fake_session_factory(monkeypatch, one=target)
    r = client.delete("/api/auth/sessions/s-9")
    assert r.status_code == 200
    assert target.is_revoked is True
    assert target.revoked_at is not None
    session.commit.assert_called_once()


def test_revoking_an_unknown_or_foreign_session_changes_nothing(client, monkeypatch):
    session = _fake_session_factory(monkeypatch, one=None)
    r = client.delete("/api/auth/sessions/not-mine")
    assert r.status_code == 200
    session.commit.assert_not_called()


def test_revoke_all_delegates_to_the_service_logout_all(client, svc):
    r = client.delete("/api/auth/sessions")
    assert r.status_code == 200
    svc.logout_all.assert_called_once_with(USER)
