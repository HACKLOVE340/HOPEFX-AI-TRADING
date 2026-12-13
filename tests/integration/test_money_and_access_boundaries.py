"""Money- and access-boundary routes that move something a user owns.

Three P0 write paths where the only prior coverage was a unit test calling the
handler directly (or a different handler that never answers).  What matters on
each is the same single property: **a caller may only act on their own** — an
account they own, a session they issued, commission that accrued under their
affiliate id.  These mistakes are silent because the happy path is easy to
reach: a test with one user and one token cannot see a missing ownership check.

    DELETE /api/auth/account                   -> the caller's row is really gone,
                                                  and no other row is
    DELETE /api/auth/sessions/{session_id}     -> yours flips in the database;
                                                  someone else's is refused without
                                                  saying it exists
    POST   /monetization/affiliate/{id}/withdraw -> a foreign affiliate id is 404
                                                  before any payment call is made

Deliberately real: SQLite through the app's own DB manager and a real
``TestClient``, no mocked session, because the assertion is about what the
database ends up holding.  A mocked session would decide that for us.

One thing this file had to discover first is *which* handler answers.  A
``DELETE /api/auth/sessions/{session_id}`` is also declared in
``api/platform.py`` with a different body (``{"revoked": true, ...}`` and a 404
for a foreign id); the ``auth/router.py`` one wins, and the two are not
equivalent.  Pinning the answering handler's contract is the only way this file
tests the API instead of a file that happens to contain a similar function.
"""

from __future__ import annotations

import contextlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import app


def _headers(sub: str, role: str = "user") -> dict:
    """Bearer headers for ``sub``, minted the way production issues an access token.

    This used to sign with a secret read once, at import, from ``SECURITY_JWT_SECRET``. The
    route verifies with whatever that variable holds at request time, and other test modules
    set it at import (``test_api_db_flow.py`` force-sets its own value), so in a shard that
    collected one of them after this file every token here failed signature verification and
    each route answered 401 before its handler ran (hosted CI, 2026-12-13: "Signature
    verification failed"). ``auth.jwt.create_access_token`` reads the secret when it signs and
    carries every claim the stricter decoders require (``jti``, ``iss``, ``aud``), so the token
    is valid for exactly the reason a real one is.
    """
    from auth.jwt import create_access_token

    tok = create_access_token({"sub": sub, "role": role}, expires_delta=timedelta(hours=1))
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture(scope="module")
def client():
    # The access-token blacklist lives in Redis, and auth refuses (503) when it cannot be asked:
    # correct in production, and nothing these tests examine. The correction register runs this
    # file with REDIS_URL pointed at an unreachable port, so every authenticated request here was
    # a 503 and TEST-FIXTURE-REPOINTS-THE-DB-SINGLETON-AND-NEVER-RESTORES-IT read OPEN (8 failures)
    # whenever no Redis happened to be up. An in-memory empty blacklist stands in for the store;
    # the fail-closed path itself is held by test_revocation_check_unavailable_refuses_the_token.py.
    mp = pytest.MonkeyPatch()
    mp.setattr("auth.service.is_access_token_revoked", lambda jti: False)
    try:
        with TestClient(app, raise_server_exceptions=False) as c:
            _ensure_user_schema()
            yield c
    finally:
        mp.undo()


def _ensure_user_schema() -> None:
    """Create the tables this file inserts into, on the manager the routes read.

    The rows go in through `get_db_manager()`, whose default database is the work tree's
    `hopefx.db`, and nothing on that path guaranteed a `users` table there: app startup's
    migrations do not build it. So the file passed only on a tree where an earlier run had left a
    populated `hopefx.db`. On a clean checkout, and after `tests/unit/test_superadmin.py`, it failed
    with 8 `no such table: users` setup errors. Measured 2026-11-29. That made
    TEST-FIXTURE-REPOINTS-THE-DB-SINGLETON-AND-NEVER-RESTORES-IT read FIXED or OPEN depending on
    which run went last. `checkfirst` leaves an existing schema alone.
    """
    from database.connection import get_db_manager
    from database.models import Base

    import database.user_models  # noqa: F401  (registers User/Session on Base)

    mgr = get_db_manager()
    engine = getattr(mgr, "_engine", None)
    if engine is not None:
        Base.metadata.create_all(engine, checkfirst=True)


def _insert_user(mgr, sub: str) -> None:
    from database.models import User

    ses = mgr.session().__enter__()
    try:
        ses.add(
            User(
                id=sub,
                email=f"{sub}@example.test",
                username=sub,
                hashed_password="x" * 60,
                role="user",
                status="active",
            )
        )
        ses.commit()
    finally:
        ses.close()


def _delete_user(mgr, sub: str) -> None:
    from database.models import User

    ses = mgr.session().__enter__()
    try:
        row = ses.query(User).filter_by(id=sub).first()
        if row is not None:
            ses.delete(row)
            ses.commit()
    finally:
        ses.close()


@contextlib.contextmanager
def _disposable_users(n: int):
    """``n`` freshly generated ``users`` rows, removed afterwards whatever happened.

    Destructive requests in this file must target an account the test created: the
    database is the work tree's, and a fixed id could name a real account in it.
    """
    from database.connection import get_db_manager

    mgr = get_db_manager()
    if mgr is None:
        pytest.skip("DatabaseManager not initialised")
    subs = tuple(f"disposable-{uuid.uuid4().hex[:12]}" for _ in range(n))
    for sub in subs:
        assert not _user_exists(sub), f"generated id {sub} already exists"
    try:
        for sub in subs:
            _insert_user(mgr, sub)
        yield subs
    finally:
        for sub in subs:
            _delete_user(mgr, sub)


def _user_exists(sub: str) -> bool:
    from database.connection import get_db_manager
    from database.models import User

    ses = get_db_manager().session().__enter__()
    try:
        return ses.query(User).filter_by(id=sub).first() is not None
    finally:
        ses.close()


@pytest.fixture
def user_row():
    """A real ``users`` row and bearer headers for it; the row is removed after.

    Inserted directly rather than through ``POST /register``: these tests are
    about the delete/revoke/withdraw side, and going through registration would
    couple them to password policy and e-mail verification for no gain.
    """
    from database.connection import get_db_manager

    mgr = get_db_manager()
    if mgr is None:
        pytest.skip("DatabaseManager not initialised")
    sub = f"bound-{uuid.uuid4().hex[:10]}"
    _insert_user(mgr, sub)
    try:
        yield sub, _headers(sub)
    finally:
        _delete_user(mgr, sub)


class _InMemoryRevocationStore:
    """The three calls ``auth.service._TokenBlacklist`` makes on its shared store, in memory."""

    def __init__(self) -> None:
        self.keys: dict[str, str] = {}
        self.lookups = 0

    def ping(self) -> bool:
        return True

    def exists(self, key: str) -> int:
        self.lookups += 1
        return int(key in self.keys)

    def setex(self, key: str, ttl_seconds: int, value: str) -> None:
        self.keys[key] = value


@pytest.fixture(autouse=True)
def revocation_store_answers(monkeypatch):
    """Give every test a revocation store that can answer, whatever the machine provides.

    The tokens here come from ``auth.jwt.create_access_token``, so each carries a ``jti`` and the
    route checks it against the shared revocation store. When that store cannot answer, the token
    is refused (fail closed, pinned in ``tests/integration/test_api_routing.py``). Hosted CI's
    shards run a real Redis, so the store answered there; the correction register runs this file
    with Redis deliberately unreachable (``redis://127.0.0.1:1/0``), so every authorised request
    was refused and the register's witness for this file read OPEN (2026-12-13).

    These tests are about the routes' authorisation and the rows they change, not the revocation
    store, so each gets a fresh ``_TokenBlacklist`` backed by an in-memory store. The check still
    runs on every request, and nothing is revoked unless a route revokes it.
    """
    import auth.service as auth_service

    backing = _InMemoryRevocationStore()
    store = auth_service._TokenBlacklist()
    store._redis = backing
    monkeypatch.setattr(auth_service, "_blacklist", store)
    yield backing


@pytest.fixture
def no_csrf(monkeypatch):
    """Let an anonymous write reach the route's own auth dependency.

    With ``CSRF_PROTECTION`` on, the double-submit check answers an anonymous write 403 before
    any route runs, and whether it is on in a shared pytest process depends on which module set
    the variable first. The claim in the tests that use this is about the route's dependency,
    so the check is switched off (``core/middleware.py`` reads the variable per request) and the
    answer is exactly that dependency's 401 — a CSRF 403 can no longer stand in for it.
    """
    monkeypatch.setenv("CSRF_PROTECTION", "false")


class TestAccountDeletion:
    """``DELETE /api/auth/account`` — a destructive route, so the control is the row."""

    def test_anonymous_is_refused(self, client, no_csrf):
        assert client.delete("/api/auth/account").status_code == 401

    def test_the_bare_prefix_is_the_api_and_not_the_spa_catchall(self, client, no_csrf):
        r = client.delete("/api/auth/account")
        assert r.status_code == 401, r.text[:200]
        assert "text/html" not in r.headers.get("content-type", ""), (
            "DELETE /api/auth/account is answered by the SPA fallback, so the route is not mounted"
        )

    def test_the_doubled_prefix_is_not_an_api_route(self, client, monkeypatch):
        """``/api/v1/api/auth/account`` names no API route, so the API answers it 404.

        This test used to assert 405 and explain it as the ``/api/v1`` alias answering the path
        but refusing DELETE. That is not what happens. The v1 alias of ``/api/auth/account`` is
        ``/api/v1/auth/account`` (one ``api``); nothing API-side is registered at the doubled path.
        The 405 came from the SPA catch-all, a GET-only ``/{full_path:path}`` that
        ``core/page_routes.py`` registers only when the gitignored ``static/index.html`` exists.
        With no shell the answer was 404. While another pytest session in the same tree removed
        the placeholder the root ``conftest.py`` writes, the answer was 500 from a ``static/``
        mount whose directory had just gone (measured 2026-12-07). The claim here is about the
        API, so the SPA-owned routes are set aside for the request, and the answer no longer
        depends on what the work tree happens to hold.
        """
        from core.page_routes import _serves_the_spa

        monkeypatch.setattr(
            client.app.router, "routes", [r for r in client.app.router.routes if not _serves_the_spa(r)]
        )
        r = client.delete("/api/v1/api/auth/account", headers=_headers("nobody"))
        assert r.status_code == 404, (r.status_code, r.text[:200])
        assert "deleted" not in r.text and "Account deletion" not in r.text, r.text[:200]

    def test_the_v1_alias_reaches_the_same_deletion_handler(self, client, no_csrf):
        """``/api/v1/auth/account`` is the deletion route under a second URL. Pinned as it is.

        ``core/router_registry.py`` re-registers every ``/api/*`` route under ``/api/v1``, and it
        re-registers it with the route's methods. DELETE is included. So the irreversible route
        has two URLs. Both refuse an anonymous caller, and an authenticated caller reaches the
        same handler at either one. Whether the v1 alias should carry DELETE is the owner's
        decision. This test pins the current behaviour so that any change to it is a visible one.
        """
        anon = client.delete("/api/v1/auth/account")
        assert anon.status_code == 401, anon.text[:200]
        assert "text/html" not in anon.headers.get("content-type", "")
        bare = client.delete("/api/auth/account", headers=_headers("nobody"))
        alias = client.delete("/api/v1/auth/account", headers=_headers("nobody"))
        assert (alias.status_code, alias.text) == (bare.status_code, bare.text)

    def test_deletes_the_callers_row_and_leaves_every_other_row(self, client, user_row):
        sub, headers = user_row
        other = f"other-{uuid.uuid4().hex[:10]}"
        from database.connection import get_db_manager

        mgr = get_db_manager()
        _insert_user(mgr, other)
        try:
            r = client.delete("/api/auth/account", headers=headers)
            assert r.status_code == 200, r.text[:200]
            assert r.json().get("status") == "deleted"

            ses = mgr.session().__enter__()
            try:
                from database.models import User

                assert ses.query(User).filter_by(id=sub).first() is None, "the caller's row survived the delete"
                # The half that makes the assertion above mean something: a
                # delete that removed *everything* would pass "mine is gone".
                assert ses.query(User).filter_by(id=other).first() is not None, (
                    "deleting one account deleted another — the handler is not scoped to the token subject"
                )
            finally:
                ses.close()
        finally:
            _delete_user(mgr, other)

    def test_deleting_twice_refuses_rather_than_acting_on_an_empty_subject(self, client, user_row):
        sub, headers = user_row
        assert client.delete("/api/auth/account", headers=headers).status_code == 200

        r = client.delete("/api/auth/account", headers=headers)
        assert r.status_code == 404, (
            f"a second deletion of a gone account returned {r.status_code}: {r.text[:200]}. "
            "An idempotent 200 would be acceptable only if it cannot be confused with 'I deleted the row "
            "that now occupies this id'; 404 says the subject no longer exists."
        )
        assert sub not in r.text, "the refusal echoed the user id back"


class TestSessionRevocation:
    """``DELETE /api/auth/sessions/{session_id}`` — revocation is the control you
    reach for when you think a device is compromised, so it must be scoped to the
    owner and must be true when it says it happened."""

    @staticmethod
    def _insert_session(sub: str, sid: str):
        from database.connection import SessionLocal
        from database.user_models import UserSession

        db = SessionLocal()
        try:
            now = datetime.now(UTC)
            row = UserSession(
                id=sid,
                user_id=sub,
                refresh_token_hash=uuid.uuid4().hex,
                device_info="pytest",
                ip_address="127.0.0.1",
                created_at=now,
                expires_at=now + timedelta(days=1),
                is_revoked=False,
            )
            db.add(row)
            db.commit()
        finally:
            db.close()
        return sid

    @staticmethod
    def _session_row(sid: str):
        from database.connection import SessionLocal
        from database.user_models import UserSession

        db = SessionLocal()
        try:
            row = db.query(UserSession).filter_by(id=sid).first()
            if row is None:
                return None
            return {"user_id": row.user_id, "is_revoked": bool(row.is_revoked), "revoked_at": row.revoked_at}
        finally:
            db.close()

    @staticmethod
    def _purge(sid: str) -> None:
        from database.connection import SessionLocal
        from database.user_models import UserSession

        db = SessionLocal()
        try:
            row = db.query(UserSession).filter_by(id=sid).first()
            if row is not None:
                db.delete(row)
                db.commit()
        finally:
            db.close()

    def test_anonymous_is_refused(self, client, no_csrf):
        assert client.delete("/api/auth/sessions/anything").status_code == 401

    def test_the_owner_revocation_flips_the_database_row(self, client, user_row):
        sub, headers = user_row
        sid = self._insert_session(sub, f"own-{uuid.uuid4().hex[:12]}")
        try:
            r = client.delete(f"/api/auth/sessions/{sid}", headers=headers)
            assert r.status_code == 200, r.text[:200]
            assert r.json() == {"message": "Session revoked"}, r.text[:200]
            rec = self._session_row(sid)
            assert rec is not None and rec["is_revoked"] is True, (
                "the route said 'Session revoked' without revoking it — the failure mode this endpoint "
                "was hardened against once already"
            )
            assert rec["revoked_at"] is not None, "revoked with no timestamp: the audit trail cannot place it"
        finally:
            self._purge(sid)

    def test_a_foreign_session_id_is_not_revoked(self, client, user_row):
        """The cross-tenant half, same store, same code path.

        The handler scopes its lookup to ``user_id`` taken from the token, so a
        borrowed id resolves to nothing.  It then answers the same 200 it would
        give for an id that never existed — deliberate, so the call stays
        idempotent and does not turn into an enumeration oracle.  What is *not*
        negotiable is the database: another user's row must still be live.
        """
        _sub, headers = user_row
        # The victim needs a real `users` row: user_sessions.user_id is a foreign
        # key, and inserting a session for a nonexistent user fails in the fixture
        # instead of testing the route.
        from database.connection import get_db_manager

        mgr = get_db_manager()
        victim = f"victim-{uuid.uuid4().hex[:10]}"
        _insert_user(mgr, victim)
        sid = self._insert_session(victim, f"forg-{uuid.uuid4().hex[:12]}")
        try:
            r = client.delete(f"/api/auth/sessions/{sid}", headers=headers)
            assert r.status_code == 200, (r.status_code, r.text[:200])
            rec = self._session_row(sid)
            assert rec is not None, "a foreign session row was deleted rather than refused"
            assert rec["is_revoked"] is False, "another user's session was revoked by a caller who does not own it"
            assert victim not in r.text and sid not in r.text, "the response echoed the other user's identifiers"
        finally:
            self._purge(sid)
            _delete_user(mgr, victim)

    def test_the_answering_handler_is_the_auth_router_not_the_platform_duplicate(self, client, user_row):
        """A shadowed duplicate, asserted so the shadowing stays visible.

        ``api/platform.py`` also declares ``DELETE /api/auth/sessions/{session_id}``
        with a different contract (``{"revoked": true, "session_id": ...}``, and a
        404 for a foreign id).  It is not the handler that answers.  A reviewer
        who audits that file believes sessions are revoked with a 404 for foreign
        ids; the live behaviour is the idempotent 200 above.  This assertion is
        the tie between the two files and the route the app really serves.
        """
        sub, headers = user_row
        sid = self._insert_session(sub, f"which-{uuid.uuid4().hex[:12]}")
        try:
            r = client.delete(f"/api/auth/sessions/{sid}", headers=headers)
            assert r.json().get("message") == "Session revoked", (
                f"the answering handler changed shape ({r.text[:160]}); if the duplicate in "
                "api/platform.py is now live, its body and status codes differ and every test here needs "
                "re-reading against it"
            )
            assert "revoked" not in r.json(), "the platform duplicate is now answering — its body is different"
        finally:
            self._purge(sid)


class TestAffiliateWithdrawal:
    """``POST /api/v1/monetization/affiliate/{affiliate_id}/withdraw``.

    The ownership helper lets operators through by design, so every negative
    control here uses an ordinary ``user`` token; asserting that an ``admin`` is
    refused would be asserting a bug against a documented carve-out.
    """

    def test_anonymous_is_refused(self, client, no_csrf):
        r = client.post("/api/v1/monetization/affiliate/aff_x/withdraw", json={"amount": 10})
        assert r.status_code == 401, r.text[:160]

    def test_a_foreign_affiliate_id_is_refused_before_any_payment_call(self, client, user_row, monkeypatch):
        """404 from the ownership check — and the payment manager is never touched.

        The counter is the assertion that pins it.  A bad amount and a
        not-found both look like a refused request, but only the counter proves
        the ownership check ran *before* the money call; if a future edit moves
        the check after, ``request_withdrawal`` records the call and this fails.
        """
        import api.monetization as mon

        _sub, headers = user_row
        calls = []

        class _Manager:
            def get_affiliate(self, affiliate_id):
                class _Aff:
                    user_id = "somebody-else"

                return _Aff()

            def request_withdrawal(self, affiliate_id, amount):
                calls.append((affiliate_id, amount))
                raise AssertionError("payment attempted for an affiliate the caller does not own")

        monkeypatch.setattr(mon, "affiliate_manager", _Manager())
        r = client.post(
            "/api/v1/monetization/affiliate/aff-of-another-user/withdraw", json={"amount": 25.0}, headers=headers
        )
        assert r.status_code == 404, (r.status_code, r.text[:200])
        assert "not found" in r.text.lower(), r.text[:200]
        assert calls == [], f"payment reached for a foreign affiliate id: {calls}"

    def test_a_missing_affiliate_is_refused_the_same_way(self, client, user_row, monkeypatch):
        """No enumeration oracle: unknown id and foreign id are the same answer."""
        import api.monetization as mon

        _sub, headers = user_row

        class _Manager:
            def get_affiliate(self, affiliate_id):
                return None

        monkeypatch.setattr(mon, "affiliate_manager", _Manager())
        r_missing = client.post(
            "/api/v1/monetization/affiliate/no-such-aff/withdraw", json={"amount": 5.0}, headers=headers
        )
        assert r_missing.status_code == 404, (r_missing.status_code, r_missing.text[:200])
        assert r_missing.json()["detail"] == "Affiliate account not found", r_missing.text[:200]

    def test_an_owned_affiliate_gets_past_the_ownership_check(self, client, user_row, monkeypatch):
        """Positive control: the route is reachable and the check is permissive.

        Without this, the 404 in the two tests above would only prove the route
        does not work.  Here the same request against an affiliate the caller
        *does* own reaches validation — and a zero amount is refused before the
        manager is called, so money cannot move on a malformed body either.
        """
        import api.monetization as mon

        sub, headers = user_row
        seen = []

        class _Manager:
            def get_affiliate(self, affiliate_id):
                class _Aff:
                    user_id = sub

                return _Aff()

            def request_withdrawal(self, affiliate_id, amount):
                seen.append((affiliate_id, amount))
                raise ValueError("manager refused")

        monkeypatch.setattr(mon, "affiliate_manager", _Manager())
        r = client.post(f"/api/v1/monetization/affiliate/{sub}/withdraw", json={"amount": 0}, headers=headers)
        assert r.status_code == 400, (r.status_code, r.text[:200])
        assert "amount" in r.text.lower(), r.text[:200]
        assert seen == [], "a zero amount still reached the payment manager"

        r2 = client.post(f"/api/v1/monetization/affiliate/{sub}/withdraw", json={"amount": 10.0}, headers=headers)
        assert r2.status_code == 400, (r2.status_code, r2.text[:200])
        assert seen and seen[0][1] == 10.0, "a valid amount for your own affiliate never reached the manager"
        assert "payment" in r2.text.lower(), (
            "the manager's refusal must surface as the payment error, not as a stack-trace 500"
        )
