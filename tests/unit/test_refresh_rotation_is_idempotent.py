"""
A rotated refresh token is refused once — and that must not log the user out.

Finding F-46, reproduced with curl against the dev stack: two legitimate
callers on one page each hold the same refresh token, one rotates it, and the
other's rotation is answered `401`. The client treats a 401 from
`/api/auth/refresh` as a definite rejection (`useApi.ts::_isDefiniteAuthRejection`)
and ends the session — so a race between the app's own two refresh paths logs a
valid user out mid-page. The reproduction: 14×200 then 1×401 in the backend log,
with a rotating token.

Three properties are asserted here:

* **Rotation is idempotent inside a short grace window.** A replay of the token
  that was *just* rotated returns the same pair, so two racing callers converge
  instead of one of them being refused.
* **Outside the window nothing changed.** The same replay is refused, exactly as
  before.
* **Revocation is not weakened.** A token that was revoked without being rotated
  (logout, logout-all) is refused immediately, with no grace entry to help it.
  This is the control's own injection point: with the `is_revoked` filter
  removed from `AuthService.refresh`, `test_logout_then_replay_is_refused`
  fails — run and recorded in the WP-05 evidence row.

The cookie-healing retry lives in the route, so it is exercised over HTTP: a
request whose *body* token is stale but whose refresh cookie is valid succeeds.
Only that direction exists — a rejected cookie never makes a body token
acceptable.
"""

from __future__ import annotations

import time

import pytest

pytestmark = pytest.mark.unit

PASSWORD = "correct-horse-battery-staple"  # pragma: allowlist secret — test fixture
EMAIL = "replay@example.test"


@pytest.fixture
def session_factory():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from database.user_models import Base

    # One shared connection, not a per-thread `:memory:` database: the route
    # wraps the service in `asyncio.to_thread`, so a plain in-memory engine
    # would hand the worker thread its own empty schema ("no such table:
    # user_sessions") and the test would measure the fixture, not the code.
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

        def __exit__(self, *_a):
            self.s.close()
            return False

    return _Ctx


@pytest.fixture(autouse=True)
def _revocation_store():
    """The refresh route checks the presented access token's revocation status.

    With no reachable store that check fails closed (503, by design), which would
    measure the outage path, not the stale-body-token healing this file tests.
    The in-process store is removed again afterwards so it cannot leak into tests
    that expect the real, fail-closed one.
    """
    from auth.service import _blacklist
    from tests.support.revocation_store import revocation_store_installed

    with revocation_store_installed(_blacklist):
        yield


@pytest.fixture
def auth_service(session_factory, monkeypatch):
    monkeypatch.setenv("HOPEFX_JWT_SECRET", "unit-test-secret-not-a-production-key")
    from auth import service as module

    module._rotation_grace.clear()
    try:
        yield module
    finally:
        module._rotation_grace.clear()


@pytest.fixture
def svc(auth_service, session_factory):
    return auth_service.AuthService(session_factory)


@pytest.fixture
def user_id(session_factory):
    from auth.jwt import hash_password
    from database.user_models import User, UserStatus

    with session_factory() as s:
        s.add(
            User(
                id="u-replay",
                email=EMAIL,
                username="replay",
                hashed_password=hash_password(PASSWORD),
                role="trader",
                status=UserStatus.ACTIVE if hasattr(UserStatus, "ACTIVE") else "active",
                is_email_verified=True,
            )
        )
        s.commit()
    return "u-replay"


def _login(svc) -> str:
    ok, msg, tokens = svc.login(EMAIL, PASSWORD, ip_address="127.0.0.1")
    assert ok, f"login fixture failed: {msg}"
    return tokens["refresh_token"]


@pytest.fixture
def client(svc, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import auth.router as router_module

    monkeypatch.setattr(router_module, "_auth_service", svc)
    monkeypatch.setattr(router_module, "_check_ip_rate_limit", lambda *a, **k: None)
    app = FastAPI()
    app.include_router(router_module.router)
    with TestClient(app) as c:
        yield c


class TestRotationIsIdempotentInsideTheWindow:
    def test_two_refreshes_with_one_token_return_the_same_pair(self, svc, user_id):
        token = _login(svc)

        ok1, msg1, pair1 = svc.refresh(token)
        ok2, msg2, pair2 = svc.refresh(token)

        assert ok1 is True, msg1
        assert ok2 is True, (
            "The second caller was refused a token the first caller had just "
            f"rotated — that 401 is the logout in F-46 ({msg2})."
        )
        assert pair1["access_token"] == pair2["access_token"]
        assert pair1["refresh_token"] == pair2["refresh_token"]

    def test_the_session_that_was_rotated_into_is_the_one_that_works(self, svc, user_id):
        token = _login(svc)
        _ok, _msg, pair = svc.refresh(token)

        ok, msg, pair2 = svc.refresh(pair["refresh_token"])
        assert ok is True, msg
        assert pair2["access_token"]

    def test_outside_the_window_the_replay_is_refused(self, svc, user_id, auth_service_grace_zero):
        token = _login(svc)
        ok1, msg1, _pair = svc.refresh(token)
        assert ok1 is True, msg1

        ok2, msg2, pair2 = svc.refresh(token)
        assert ok2 is False, "a replay outside the grace window must not mint tokens"
        assert pair2 is None
        assert "Invalid or expired" in msg2


@pytest.fixture
def auth_service_grace_zero(auth_service, monkeypatch):
    """
    Strict single-use rotation: the window is switched off entirely.

    The window is read per call (``_rotation_grace_seconds()``), so this needs
    no module reload — the same switch an operator has.
    """
    monkeypatch.setenv("REFRESH_ROTATION_GRACE_SECONDS", "0")


class TestTheWindowIsBounded:
    def test_a_replay_after_the_window_is_refused(self, svc, user_id, monkeypatch):
        """The window is time-boxed, not a permanent second life for the token."""
        monkeypatch.setenv("REFRESH_ROTATION_GRACE_SECONDS", "0.05")
        token = _login(svc)
        ok1, msg1, pair1 = svc.refresh(token)
        assert ok1 is True, msg1
        assert pair1 is not None

        time.sleep(0.06)  # the window is 50 ms
        ok2, msg2, pair2 = svc.refresh(token)
        assert ok2 is False, "the rotated token was still replayable after its window closed"
        assert pair2 is None
        assert "Invalid or expired" in msg2


class TestRevocationIsNotWeakened:
    def test_logout_then_replay_is_refused(self, svc, user_id):
        token = _login(svc)
        svc.logout(token)

        ok, msg, pair = svc.refresh(token)
        assert ok is False, (
            "A logged-out token was accepted — the grace window must be purged on "
            "logout, and revocation must never be resurrected."
        )
        assert pair is None

    def test_logout_all_then_replay_is_refused(self, svc, user_id):
        token = _login(svc)
        svc.logout_all(user_id)

        ok, _msg, pair = svc.refresh(token)
        assert ok is False
        assert pair is None

    def test_logout_all_after_a_rotation_kills_the_window(self, svc, user_id):
        """Revocation is window-scoped: logging out everywhere kills the pair.

        Without it, a token that was revoked *and* had already rotated has a
        cached pair waiting for the next presentation — the window would mint
        credentials for a user who just logged out. That is Defect 3 in the
        control run: make `_rotation_grace_purge` a no-op and this test fails
        while the other ten pass, which is why it exists.
        """
        token = _login(svc)
        ok, msg, _pair = svc.refresh(token)
        assert ok is True, msg

        svc.logout_all(user_id)

        ok2, _msg2, pair2 = svc.refresh(token)
        assert ok2 is False, (
            "a rotated token was replayable after logout_all — the purge did not run, "
            "so the window outlived the revocation that closed it"
        )
        assert pair2 is None

    def test_logout_after_a_rotation_kills_the_window(self, svc, user_id):
        """Same for a single logout, whose presented token is the *new* one."""
        token = _login(svc)
        ok, msg, pair = svc.refresh(token)
        assert ok is True, msg

        svc.logout(pair["refresh_token"])

        ok2, _msg2, pair2 = svc.refresh(token)  # the consumed token, not the rotated one
        assert ok2 is False, "logging out left the rotated pair replayable"
        assert pair2 is None

    def test_a_rotated_token_is_dead_once_its_window_closes(self, svc, user_id, auth_service_grace_zero):
        token = _login(svc)
        svc.refresh(token)

        ok, _msg, pair = svc.refresh(token)
        assert ok is False
        assert pair is None


class TestTheRouteHealsAStaleBodyToken:
    def test_body_token_in_its_window_is_answered_with_the_same_pair(self, client, svc, user_id):
        token = _login(svc)
        first = client.post("/api/auth/refresh", json={"refresh_token": token})
        assert first.status_code == 200

        second = client.post("/api/auth/refresh", json={"refresh_token": token})
        assert second.status_code == 200
        assert second.json()["access_token"] == first.json()["access_token"]

    def test_a_stale_body_token_with_a_valid_cookie_succeeds(self, client, svc, user_id, auth_service_grace_zero):
        # Tab A rotated; tab B still holds the old token in memory but the
        # browser carries the newly rotated cookie. Before the fix this was a
        # 401, i.e. a forced logout for a session that was perfectly valid.
        stale = _login(svc)
        rotated = client.post("/api/auth/refresh", json={"refresh_token": stale})
        assert rotated.status_code == 200
        fresh_cookie = rotated.json()["refresh_token"]

        healed = client.post(
            "/api/auth/refresh",
            json={"refresh_token": stale},
            cookies={"hopefx_refresh_token": fresh_cookie},
        )
        assert healed.status_code == 200, (
            "A valid refresh cookie was ignored because the body held a stale "
            f"token — the session was ended instead of healed ({healed.text})."
        )

    def test_a_revoked_cookie_does_not_make_the_body_token_valid(self, client, svc, user_id):
        # The healing retry is one-directional: refusal must still be refusal.
        revoked = _login(svc)
        client.post("/api/auth/logout", json={"refresh_token": revoked})
        other = _login(svc)
        svc.logout(other)

        resp = client.post(
            "/api/auth/refresh",
            json={"refresh_token": other},
            cookies={"hopefx_refresh_token": revoked},
        )
        assert resp.status_code == 401

    def test_no_token_at_all_is_still_401(self, client):
        assert client.post("/api/auth/refresh", json={}).status_code == 401
