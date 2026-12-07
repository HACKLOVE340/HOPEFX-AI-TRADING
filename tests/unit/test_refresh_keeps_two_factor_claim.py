# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The TOTP claim survives refresh, and a refresh can never add it.

Why this exists: ``require_superadmin_2fa`` (D5, docs/ai/AI_HUB_DECISIONS.md)
reads ``two_factor_verified`` from the access token. Access tokens are minted
again on every refresh. Before migration ``e2f3a4b5c6d7`` the refresh path had
no record of the login's TOTP result, so the claim was dropped on the first
refresh and the owner would be refused on every Super Admin route.

Asserted against a real in-memory SQLite database and the real ORM:

* A session that logged in with TOTP keeps the claim across repeated refreshes.
* A session that logged in without TOTP never gains the claim.
* A session row that predates the column defaults to unverified (fail closed).
"""

from __future__ import annotations

import pytest

pytestmark = [pytest.mark.unit]

EMAIL = "owner@example.test"
PASSWORD = "correct-horse-battery"  # pragma: allowlist secret — test fixture


@pytest.fixture(autouse=True)
def _encryption_key(monkeypatch):
    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "r" * 40)


@pytest.fixture(autouse=True)
def _revocation_store():
    """Refresh checks revocation. Without a store it fails closed (decision 3),
    which would test the outage path rather than the claim."""
    from auth.service import _blacklist
    from tests.support.revocation_store import revocation_store_installed

    with revocation_store_installed(_blacklist):
        yield


@pytest.fixture
def session_factory():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from database.user_models import Base

    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, future=True)


@pytest.fixture
def svc(session_factory):
    from auth.service import AuthService

    return AuthService(session_factory)


def _make_user(session_factory, uid: str) -> None:
    from auth.jwt import hash_password
    from database.user_models import User

    with session_factory() as s:
        s.add(
            User(
                id=uid,
                email=f"{uid}@example.test",
                username=uid,
                hashed_password=hash_password(PASSWORD),
                status="active",
                is_email_verified=True,
            )
        )
        s.commit()


def _enrol_totp(svc, uid: str) -> str:
    import pyotp

    _ok, _uri, secret = svc.setup_2fa(uid)
    ok, msg = svc.confirm_2fa(uid, pyotp.TOTP(secret).now())
    assert ok is True, msg
    return secret


def _login(svc, uid: str, totp_code: str | None = None) -> dict:
    ok, msg, tokens = svc.login(f"{uid}@example.test", PASSWORD, totp_code=totp_code)
    assert ok is True, msg
    return tokens


def _claim(token: str) -> bool:
    from auth.jwt import decode_access_token

    return bool(decode_access_token(token).get("two_factor_verified", False))


class TestClaimSurvivesRefresh:
    def test_totp_login_keeps_the_claim_across_repeated_refreshes(self, svc, session_factory):
        import pyotp

        _make_user(session_factory, "owner")
        secret = _enrol_totp(svc, "owner")
        tokens = _login(
            svc, "owner", totp_code=pyotp.TOTP(secret).at(__import__("time").time() + 30)
        )  # enrolment used this step; steps are single-use (TRB-10)
        assert _claim(tokens["access_token"]) is True

        current = tokens
        for step in range(3):
            ok, msg, rotated = svc.refresh(current["refresh_token"])
            assert ok is True, msg
            assert _claim(rotated["access_token"]) is True, f"claim dropped on refresh {step + 1}"
            current = rotated

    def test_login_without_totp_never_gains_the_claim_on_refresh(self, svc, session_factory):
        _make_user(session_factory, "plain")
        tokens = _login(svc, "plain")
        assert _claim(tokens["access_token"]) is False

        ok, msg, rotated = svc.refresh(tokens["refresh_token"])
        assert ok is True, msg
        assert _claim(rotated["access_token"]) is False


class TestLegacySessions:
    def test_a_session_row_without_the_flag_refreshes_unverified(self, svc, session_factory):
        """Rows created before the migration get the column default (false)."""
        from database.user_models import UserSession

        _make_user(session_factory, "legacy")
        tokens = _login(svc, "legacy")
        with session_factory() as s:
            row = s.query(UserSession).filter_by(user_id="legacy", is_revoked=False).one()
            assert row.two_factor_verified is False

        ok, msg, rotated = svc.refresh(tokens["refresh_token"])
        assert ok is True, msg
        assert _claim(rotated["access_token"]) is False
