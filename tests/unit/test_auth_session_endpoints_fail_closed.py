# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Session listing and revocation must fail closed, not report success.

Both endpoints wrapped their whole body in `except Exception` and returned
a value that means "all clear":

* `revoke_session` returned `{"message": "Session revoked"}` even when the
  database write raised. The caller is told a session is dead when the
  revocation never reached the database — and revocation is the control you
  reach for *because* you think a session is compromised. A confirmation
  that is not true is worse than an error, because it stops the person
  from trying anything else.
* `list_sessions` returned `{"sessions": []}` on error. An empty list is
  the answer for "you have no sessions", not the answer for "I could not
  look". Someone auditing their account after a breach is told nobody else
  is logged in.

Both are the same mistake: a failed lookup or a failed write answered with
the value that means "nothing to worry about". The failure was invisible
in the response — the only trace was a `logger.debug` in one case and a
`logger.warning` in the other.

The repair is 503 for both. It is not a permission question, it is an
availability one, and 503 says retrying is reasonable.

What is deliberately *unchanged*: revoking an unknown or foreign session
still returns 200. That is idempotence plus non-enumeration — the caller
must not learn whether the id exists — and it is a different thing from a
write that failed.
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
def client():
    app = FastAPI()
    app.include_router(router_mod.router)
    app.dependency_overrides[router_mod._get_current_user_id] = lambda: USER
    return TestClient(app, raise_server_exceptions=False)


def _session_double(monkeypatch, *, rows=None, one=None, error=None, commit_error=None):
    """Replace database.connection.SessionLocal with a controllable double.

    `error` makes the query itself raise; `commit_error` makes the write
    raise. Both are the "database is unavailable" case in different places.
    """
    import database.connection as conn

    session = MagicMock()
    chain = session.query.return_value
    chain.filter.return_value.order_by.return_value.all.return_value = rows or []
    if error is not None:
        chain.filter.return_value.order_by.return_value.all.side_effect = error
        chain.filter_by.return_value.first.side_effect = error
        session.query.side_effect = error
    else:
        chain.filter_by.return_value.first.return_value = one
    if commit_error is not None:
        session.commit.side_effect = commit_error

    monkeypatch.setattr(conn, "SessionLocal", lambda: session)
    return session


def _row(id="s-1"):
    now = datetime.now(UTC)
    return SimpleNamespace(
        id=id,
        ip_address="10.0.0.5",
        device_info="Chrome",
        created_at=now,
        expires_at=now + timedelta(days=1),
        revoked_at=None,
        is_revoked=False,
    )


# ── listing ─────────────────────────────────────────────────────────────────


def test_a_failed_lookup_is_not_reported_as_no_sessions(client, monkeypatch):
    _session_double(monkeypatch, error=RuntimeError("connection pool exhausted"))

    r = client.get("/api/auth/sessions")

    assert r.status_code == 503, "a failed lookup must not look like an empty account"
    assert r.json() != {"sessions": []}


def test_the_503_says_the_sessions_could_not_be_listed(client, monkeypatch):
    _session_double(monkeypatch, error=RuntimeError("connection pool exhausted"))

    body = client.get("/api/auth/sessions").json()

    assert "sessions" not in body, "no empty list to be mistaken for the truth"
    assert "detail" in body


def test_an_account_with_no_sessions_is_still_an_empty_list(client, monkeypatch):
    """Control: the repair must not break the honest empty answer."""
    _session_double(monkeypatch, rows=[])

    r = client.get("/api/auth/sessions")

    assert r.status_code == 200
    assert r.json() == {"sessions": []}


def test_a_successful_lookup_lists_the_sessions(client, monkeypatch):
    """Control: the happy path is untouched."""
    _session_double(monkeypatch, rows=[_row("s-7")])

    r = client.get("/api/auth/sessions")

    assert r.status_code == 200
    assert r.json()["sessions"][0]["session_id"] == "s-7"


# ── revocation ──────────────────────────────────────────────────────────────


def test_a_failed_write_is_not_reported_as_revoked(client, monkeypatch):
    target = _row("s-9")
    _session_double(monkeypatch, one=target, commit_error=RuntimeError("disk full"))

    r = client.delete("/api/auth/sessions/s-9")

    assert r.status_code == 503, "the session is still live; saying otherwise is a lie"
    assert r.json().get("message") != "Session revoked"


def test_a_failed_lookup_during_revocation_is_not_reported_as_revoked(client, monkeypatch):
    _session_double(monkeypatch, error=RuntimeError("connection pool exhausted"))

    r = client.delete("/api/auth/sessions/s-9")

    assert r.status_code == 503


def test_the_503_says_the_session_may_still_be_active(client, monkeypatch):
    """The caller has to be told the revocation did not take."""
    _session_double(monkeypatch, one=_row("s-9"), commit_error=RuntimeError("disk full"))

    detail = client.delete("/api/auth/sessions/s-9").json()["detail"]

    assert "still be active" in detail.lower()


def test_a_successful_revocation_still_confirms(client, monkeypatch):
    """Control: the happy path is untouched."""
    target = _row("s-9")
    session = _session_double(monkeypatch, one=target)

    r = client.delete("/api/auth/sessions/s-9")

    assert r.status_code == 200
    assert r.json() == {"message": "Session revoked"}
    assert target.is_revoked is True
    session.commit.assert_called_once()


def test_revoking_an_unknown_or_foreign_session_still_succeeds(client, monkeypatch):
    """Control: idempotent and non-enumerating, which is not the same as failing."""
    _session_double(monkeypatch, one=None)

    r = client.delete("/api/auth/sessions/not-mine")

    assert r.status_code == 200
    assert r.json() == {"message": "Session revoked"}


# ── Rule 1 ──────────────────────────────────────────────────────────────────


def test_the_refusal_comes_from_the_repair(client, monkeypatch):
    """Restore the swallow and both endpoints report success over a failure.

    This is the defect, restated as a test: four calls, four confident
    answers, and not one of them is true.
    """
    import database.connection as conn

    def _endpoint_bodies_with_the_defect():
        """The pre-repair shape, lifted from the two handlers."""
        # list_sessions
        sessions: list = []
        try:
            db = conn.SessionLocal()
            try:
                sessions = db.query(object).filter().order_by().all()
            finally:
                db.close()
        except Exception:
            sessions = []  # swallowed
        listed = {"sessions": sessions}

        # revoke_session
        try:
            db = conn.SessionLocal()
            try:
                s = db.query(object).filter_by().first()
                if s:
                    s.is_revoked = True
                    db.commit()
            finally:
                db.close()
        except Exception:
            pass  # swallowed
        revoked = {"message": "Session revoked"}

        return listed, revoked

    _session_double(monkeypatch, rows=[_row("s-1")], one=_row("s-9"), error=RuntimeError("db down"))

    listed, revoked = _endpoint_bodies_with_the_defect()

    assert listed == {"sessions": []}, "a failed lookup reads as 'no sessions'"
    assert revoked == {"message": "Session revoked"}, "a failed revocation reads as 'revoked'"

    # And the repaired endpoints, given the same broken database:
    assert client.get("/api/auth/sessions").status_code == 503
    assert client.delete("/api/auth/sessions/s-9").status_code == 503
