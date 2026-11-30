# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""A superadmin with no TOTP enrolled is refused the nuclear routes, and is not locked out.

Owner decision 2026-11-23: *"No TOTP, no claim."* Commit e9b91d058 had login set
``two_factor_verified=True`` for any account with no TOTP configured, so a
password alone passed ``require_superadmin_2fa`` (owner decision D5). Commit
4d4a8c651 made the claim strict at login; this file proves the whole path over
HTTP, through the real routes, with the same token a browser would send:

1. Password-only login succeeds (the account is not locked out) and its token
   carries no claim.
2. That token is refused 403 on a real ``require_superadmin_2fa`` route, and the
   refusal tells the operator to enrol and where.
3. The same token can reach the enrolment routes (``/api/auth/2fa/setup`` and
   ``/api/auth/2fa/confirm``) and enrol.
4. Enrolling does not promote the session that never proved a factor: the old
   token is still refused, and so is a token refreshed from that session.
5. A fresh login that proves the code is accepted, and keeps the claim on refresh.

The development-only hatch 4d4a8c651 added (``APP_ENV=development`` plus
``AUTH_ALLOW_SUPERADMIN_WITHOUT_2FA=true``) was removed by owner decision on
2026-11-23. ``test_the_removed_development_hatch_no_longer_opens_the_gate``
sets both and expects the same refusal.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit

PASSWORD = "correct-horse-battery-staple"  # pragma: allowlist secret — test fixture
EMAIL = "owner-no-totp@example.test"
UID = "u-owner-no-totp"
NUCLEAR_ROUTE = "/api/superadmin/step-up/status"
PROBE_ROUTE = "/probe/nuclear"


@pytest.fixture(autouse=True)
def _environment(monkeypatch):
    monkeypatch.setenv("HOPEFX_JWT_SECRET", "unit-test-secret-not-a-production-key")
    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "a" * 40)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.delenv("AUTH_ALLOW_SUPERADMIN_WITHOUT_2FA", raising=False)


@pytest.fixture(autouse=True)
def _revocation_store():
    import auth.service as _svc
    from tests.support.revocation_store import revocation_store_installed

    _svc._rotation_grace.clear()
    with revocation_store_installed(_svc._blacklist):
        yield
    _svc._rotation_grace.clear()


@pytest.fixture
def session_factory():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from database.user_models import Base

    # One shared connection: the auth router runs the service in a worker
    # thread, and a per-thread `:memory:` database would be empty there.
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, future=True)


@pytest.fixture
def svc(session_factory):
    from auth.jwt import hash_password
    from auth.service import AuthService
    from database.user_models import User

    with session_factory() as s:
        s.add(
            User(
                id=UID,
                email=EMAIL,
                username=UID,
                hashed_password=hash_password(PASSWORD),
                role="superadmin",
                status="active",
                is_email_verified=True,
            )
        )
        s.commit()
    return AuthService(session_factory)


@pytest.fixture
def client(svc):
    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient

    import auth.router as auth_router
    from api.auth import TokenPayload
    from api.superadmin._shared import require_superadmin_2fa
    from api.superadmin.step_up import router as step_up_router

    app = FastAPI()
    app.include_router(auth_router.router)
    app.include_router(step_up_router, prefix="/api/superadmin")

    @app.get(PROBE_ROUTE)
    def _probe(user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
        return {"sub": user.sub}

    previous = auth_router.set_auth_service(svc)
    try:
        yield TestClient(app)
    finally:
        auth_router.set_auth_service(previous)


def _login(svc, totp_code: str | None = None) -> dict:
    ok, message, tokens = svc.login(EMAIL, PASSWORD, ip_address="127.0.0.1", totp_code=totp_code)
    assert ok, f"login failed: {message}"
    return tokens


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _claim(token: str) -> bool:
    from auth.jwt import decode_access_token

    return bool(decode_access_token(token).get("two_factor_verified"))


def _enrol(client, token: str) -> str:
    import pyotp

    setup = client.post("/api/auth/2fa/setup", headers=_bearer(token))
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    confirm = client.post(
        "/api/auth/2fa/confirm",
        headers=_bearer(token),
        json={"code": pyotp.TOTP(secret).now()},
    )
    assert confirm.status_code == 200, confirm.text
    return secret


def test_a_password_only_login_succeeds_and_carries_no_claim(svc):
    tokens = _login(svc)
    assert _claim(tokens["access_token"]) is False


@pytest.mark.parametrize("route", [NUCLEAR_ROUTE, PROBE_ROUTE])
def test_a_password_only_superadmin_is_refused_with_an_instruction_to_enrol(svc, client, route):
    tokens = _login(svc)

    response = client.get(route, headers=_bearer(tokens["access_token"]))

    assert response.status_code == 403, response.text
    detail = response.json()["detail"]
    assert "enrol" in detail.lower(), detail
    assert "/api/auth/2fa/setup" in detail, detail


def test_the_same_token_can_reach_enrolment(svc, client):
    tokens = _login(svc)
    _enrol(client, tokens["access_token"])


def test_enrolling_does_not_promote_the_password_only_session(svc, client):
    tokens = _login(svc)
    _enrol(client, tokens["access_token"])

    still = client.get(PROBE_ROUTE, headers=_bearer(tokens["access_token"]))
    assert still.status_code == 403, still.text

    ok, message, rotated = svc.refresh(tokens["refresh_token"])
    assert ok, message
    assert _claim(rotated["access_token"]) is False
    after_refresh = client.get(PROBE_ROUTE, headers=_bearer(rotated["access_token"]))
    assert after_refresh.status_code == 403, after_refresh.text


def test_a_fresh_login_with_the_code_is_accepted_and_survives_refresh(svc, client):
    import pyotp

    secret = _enrol(client, _login(svc)["access_token"])

    tokens = _login(
        svc, totp_code=pyotp.TOTP(secret).at(__import__("time").time() + 30)
    )  # enrolment used this step; steps are single-use (TRB-10)
    assert _claim(tokens["access_token"]) is True
    accepted = client.get(PROBE_ROUTE, headers=_bearer(tokens["access_token"]))
    assert accepted.status_code == 200, accepted.text

    ok, message, rotated = svc.refresh(tokens["refresh_token"])
    assert ok, message
    assert _claim(rotated["access_token"]) is True
    assert client.get(PROBE_ROUTE, headers=_bearer(rotated["access_token"])).status_code == 200


def test_an_enrolled_account_that_skipped_the_code_is_told_to_sign_in_again(svc, client):
    """Distinct from the no-factor case: the instruction is to sign in with a code, not to enrol.

    Login itself refuses an enrolled account without a code, so a token like this one
    only exists if something mints it outside login; the guard must still refuse it.
    """
    _enrol(client, _login(svc)["access_token"])

    ok, message, _tokens = svc.login(EMAIL, PASSWORD, ip_address="127.0.0.1")
    assert ok is False
    assert "2FA code required" in message

    user = svc.get_user_by_id(UID)
    assert user.totp_enabled is True
    token = svc._create_access_token(user, two_factor_verified=False)

    response = client.get(PROBE_ROUTE, headers=_bearer(token))
    assert response.status_code == 403, response.text
    detail = response.json()["detail"]
    assert "valid TOTP code" in detail, detail
    assert "/api/auth/2fa/setup" not in detail, detail


@pytest.mark.parametrize("route", [NUCLEAR_ROUTE, PROBE_ROUTE])
def test_the_removed_development_hatch_no_longer_opens_the_gate(svc, client, monkeypatch, route):
    """Owner decision 2026-11-23: no environment or flag substitutes for an enrolled factor.

    On the code 4d4a8c651 left, these two settings let a password-only superadmin with no
    factor enrolled through `require_superadmin_2fa` (with a WARNING). Same login, same
    routes, same refusal as without them.
    """
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("AUTH_ALLOW_SUPERADMIN_WITHOUT_2FA", "true")
    tokens = _login(svc)
    assert _claim(tokens["access_token"]) is False

    response = client.get(route, headers=_bearer(tokens["access_token"]))

    assert response.status_code == 403, response.text
    assert "/api/auth/2fa/setup" in response.json()["detail"]
