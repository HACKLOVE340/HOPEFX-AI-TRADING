# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""A refreshed superadmin token must not lose the second factor it was issued with.

F-86, reproduced against the running platform before this file existed:

    POST /api/v1/auth/login   {password, totp_code}   → 200, claim two_factor_verified = true
    POST /api/v1/auth/refresh {refresh_token}         → 200, claim two_factor_verified = false
    GET  /api/superadmin/step-up/status  (that token) → 403
         "Superadmin nuclear operations require 2FA verification.
          Log in again with a valid TOTP code."

The SPA refreshes its access token on a timer, so a superadmin is locked out of
every nuclear surface within minutes of a *successful* two-factor login — and the
message tells them to do the one thing they just did. The browser check
(`audit-2026-10/browser/step-up-page-render.mjs`) hit exactly this: the step-up
page rendered an outage because its policy read answered 403, not because
anything was down.

The cause: `AuthService.refresh` called `_create_access_token(user)` with no
`two_factor_verified`, so the rotation dropped the claim while the *session* it
rotated from was still the one that had proved the factor. The claim was stored
only in the token, and a token is replaced on every rotation.

These tests pin the four directions that matter, because three of them are ways
a fix can be wrong:

* **Carried.** A rotation inside a session that proved the factor keeps the
  claim — repeatedly, not just on the first rotation.
* **Not invented.** A session that never proved it does not gain it by
  refreshing, and neither does a login that had no second factor to prove.
* **Not inherited blind.** A session row that predates the fix (or was created
  before the account had any second factor) reads as *not verified*; the column
  is what says so, not the account's current settings.
* **Demoted.** If the account turns the second factor off, the next rotation
  stops claiming it.

The failing direction is the reproduction: `test_rotating_the_token_keeps_the_claim`.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit

PASSWORD = "correct-horse-battery-staple"  # pragma: allowlist secret — test fixture
EMAIL = "second-factor@example.test"
TRADER_EMAIL = "no-second-factor@example.test"


@pytest.fixture(autouse=True)
def _revocation_store():
    """An in-process token-revocation store, for the lifetime of this file.

    `auth.service` fails closed when it cannot ask whether a token was revoked, which is
    right in production and made this file depend on the rest of the suite: alone it raised
    `TokenRevocationUnavailable` in seven tests, and in company it inherited some other
    test's store and reported five failures — neither number said anything about the code
    under test. `tests/support/revocation_store.py` exists for exactly this, and restores
    the blacklist afterwards so
    `tests/unit/test_token_revocation_survives_redis.py` still sees the outage path.
    """
    import auth.service as _svc
    from tests.support.revocation_store import revocation_store_installed

    with revocation_store_installed(_svc._blacklist):
        yield


@pytest.fixture
def session_factory():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from database.user_models import Base

    # One shared connection: `auth/router.py` wraps the service in
    # `asyncio.to_thread`, so a per-thread `:memory:` engine would hand the
    # worker its own empty schema.
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)

    class _Ctx:
        def __init__(self):
            self.s = Session()

        def __enter__(self):
            return self.s

        def __exit__(self, *_args):
            self.s.close()
            return False

    return _Ctx


@pytest.fixture
def auth_module(monkeypatch):
    monkeypatch.setenv("HOPEFX_JWT_SECRET", "unit-test-secret-not-a-production-key")
    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "a" * 40)
    from auth import service as module

    module._rotation_grace.clear()
    try:
        yield module
    finally:
        module._rotation_grace.clear()


@pytest.fixture
def svc(auth_module, session_factory):
    return auth_module.AuthService(session_factory)


def _add_user(session_factory, user_id: str, email: str, role: str):
    from auth.jwt import hash_password
    from database.user_models import User, UserStatus

    with session_factory() as s:
        s.add(
            User(
                id=user_id,
                email=email,
                username=user_id,
                hashed_password=hash_password(PASSWORD),
                role=role,
                status=UserStatus.ACTIVE if hasattr(UserStatus, "ACTIVE") else "active",
                is_email_verified=True,
            )
        )
        s.commit()


@pytest.fixture
def superadmin(session_factory):
    """A superadmin whose second factor is enrolled *and* confirmed."""
    import pyotp

    _add_user(session_factory, "u-superadmin", EMAIL, "superadmin")
    from auth.service import AuthService

    service = AuthService(session_factory)
    ok, _uri, secret = service.setup_2fa("u-superadmin")
    assert ok, "the fixture could not enrol a second factor, so this file would prove nothing"
    # Enrol with the previous step, so a login in this step is not a replay (TRB-10).
    ok, message = service.confirm_2fa("u-superadmin", pyotp.TOTP(secret).at(__import__("time").time() - 30))
    assert ok, f"the fixture could not confirm the second factor: {message}"
    return {"id": "u-superadmin", "email": EMAIL, "secret": secret}


@pytest.fixture
def trader_without_a_second_factor(session_factory):
    _add_user(session_factory, "u-trader", TRADER_EMAIL, "trader")
    return {"id": "u-trader", "email": TRADER_EMAIL}


def _login(svc, email: str, totp_code: str | None = None):
    ok, message, tokens = svc.login(email, PASSWORD, ip_address="127.0.0.1", totp_code=totp_code)
    assert ok, f"login fixture failed: {message}"
    return tokens


def _claim(token: str) -> bool:
    """The claim the guard reads — decoded from the token the caller would send."""
    from auth.jwt import decode_access_token

    return bool(decode_access_token(token).get("two_factor_verified"))


def _guard_verdict(token: str) -> str:
    """Run the *real* superadmin guard against the token's own claims.

    `api/superadmin/_shared.require_superadmin_2fa` is the dependency that
    answered 403 in the live reproduction, so it is imported here rather than
    re-implemented: a test that re-implements the check proves the test.
    """
    from fastapi import HTTPException

    from api.auth import TokenPayload
    from api.superadmin._shared import require_superadmin_2fa
    from auth.jwt import decode_access_token

    payload = TokenPayload(**decode_access_token(token))
    try:
        require_superadmin_2fa(payload)
    except HTTPException as exc:
        return f"refused {exc.status_code}"
    return "accepted"


class TestTheClaimSurvivesARotation:
    def test_the_login_token_carries_the_claim(self, svc, superadmin):
        import pyotp

        tokens = _login(svc, EMAIL, pyotp.TOTP(superadmin["secret"]).now())

        assert _claim(tokens["access_token"]) is True, (
            "a login that presented a valid TOTP code issued a token without the claim — "
            "the guard would refuse the superadmin who just proved the factor"
        )
        assert _guard_verdict(tokens["access_token"]) == "accepted"

    def test_rotating_the_token_keeps_the_claim(self, svc, superadmin):
        """The reproduction: the SPA refreshes, and the claim must survive it."""
        import pyotp

        tokens = _login(svc, EMAIL, pyotp.TOTP(superadmin["secret"]).now())
        ok, message, rotated = svc.refresh(tokens["refresh_token"])
        assert ok, message

        assert _claim(rotated["access_token"]) is True, (
            "the refreshed token lost two_factor_verified, so every superadmin nuclear route "
            "now answers 403 'log in again with a valid TOTP code' to the operator who just did"
        )
        assert _guard_verdict(rotated["access_token"]) == "accepted", (
            "the rotated token is still refused by the superadmin guard"
        )

    def test_the_second_rotation_keeps_it_too(self, svc, superadmin):
        """Carrying it once is not carrying it: the new session row must record it."""
        import pyotp

        tokens = _login(svc, EMAIL, pyotp.TOTP(superadmin["secret"]).now())
        _ok, message, first = svc.refresh(tokens["refresh_token"])
        assert _ok, message
        ok, message, second = svc.refresh(first["refresh_token"])
        assert ok, message

        assert _claim(second["access_token"]) is True, (
            "the claim survived one rotation and vanished on the next — the session the rotation "
            "created did not record what the session it replaced had proved"
        )


class TestTheClaimIsNeverInvented:
    def test_a_login_without_a_second_factor_does_not_gain_the_claim_by_refreshing(
        self, svc, trader_without_a_second_factor
    ):
        """The other direction: a rotation must not mint evidence nobody produced."""
        tokens = _login(svc, TRADER_EMAIL)
        assert _claim(tokens["access_token"]) is False

        ok, message, rotated = svc.refresh(tokens["refresh_token"])
        assert ok, message

        assert _claim(rotated["access_token"]) is False, (
            "refreshing elevated an account that never presented a second factor"
        )

    def test_a_session_that_never_proved_the_factor_is_not_promoted(self, svc, session_factory, superadmin):
        """The account *has* a second factor; this session never proved it.

        The tempting cheap fix — `two_factor_verified=bool(user.totp_enabled)` —
        passes every other test in this file and fails this one, because it reads
        the account's setting where the evidence is the session's. A session that
        predates the account's enrolment (or a row written before this fix) is not
        a session that proved anything, and unmeasured must not read as verified.
        """
        from datetime import UTC, datetime, timedelta

        from auth.service import _hash_token
        from database.user_models import UserSession

        raw = "unproven-session-token"
        with session_factory() as s:
            s.add(
                UserSession(
                    id="sess-unproven",
                    user_id=superadmin["id"],
                    refresh_token_hash=_hash_token(raw),
                    device_info="pytest",
                    ip_address="127.0.0.1",
                    created_at=datetime.now(UTC),
                    expires_at=datetime.now(UTC) + timedelta(days=1),
                    last_active_at=datetime.now(UTC),
                    two_factor_verified=False,
                )
            )
            s.commit()

        ok, message, rotated = svc.refresh(raw)
        assert ok, message

        assert _claim(rotated["access_token"]) is False, (
            "a session that never proved the second factor was promoted to a verified token "
            "because the *account* has a factor configured"
        )

    def test_disabling_the_second_factor_demotes_the_next_rotation(self, svc, session_factory, superadmin):
        """Evidence for a factor that no longer exists must not be carried forward."""
        import pyotp

        tokens = _login(svc, EMAIL, pyotp.TOTP(superadmin["secret"]).now())
        ok, message, first = svc.refresh(tokens["refresh_token"])
        assert ok, message
        assert _claim(first["access_token"]) is True

        from auth.service import AuthService

        ok, message = AuthService(session_factory).disable_2fa(
            "u-superadmin", pyotp.TOTP(superadmin["secret"]).at(__import__("time").time() + 30)
        )  # the login above used this step; steps are single-use (TRB-10)
        assert ok, message

        ok, message, second = svc.refresh(first["refresh_token"])
        assert ok, message

        assert _claim(second["access_token"]) is False, (
            "the account turned its second factor off and the rotation kept claiming one"
        )


class TestTheSessionRecordsWhatWasProved:
    def test_a_two_factor_login_records_the_evidence_on_the_session(self, svc, session_factory, superadmin):
        import pyotp

        from database.user_models import UserSession

        _login(svc, EMAIL, pyotp.TOTP(superadmin["secret"]).now())

        with session_factory() as s:
            rows = s.query(UserSession).filter_by(user_id=superadmin["id"]).all()
        assert rows, "no session row was written at login"
        assert all(r.two_factor_verified is True for r in rows), (
            "the session does not record that the factor was proved, so the rotation has nothing to carry"
        )

    def test_a_login_without_a_second_factor_records_its_absence(
        self, svc, session_factory, trader_without_a_second_factor
    ):
        from database.user_models import UserSession

        _login(svc, TRADER_EMAIL)

        with session_factory() as s:
            rows = s.query(UserSession).filter_by(user_id="u-trader").all()
        assert rows
        assert all(r.two_factor_verified is False for r in rows), (
            "a session with no second factor recorded itself as verified"
        )
