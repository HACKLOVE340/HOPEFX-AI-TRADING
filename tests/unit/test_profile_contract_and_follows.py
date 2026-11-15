# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_profile_contract_and_follows.py
===============================================
Acceptance tests for WP-03: the trader profile contract, and a follow that is a
record rather than a counter.

What is being proven, and against what:

* **The contract.** `GET /api/profiles/{trader_id}` sends the names the profile
  page reads (`trader_id`, `username`, `display_name`, `joined_at`,
  `total_followers`, `total_following`, `is_following`) and does not send the
  names it used to invent for the page to render `undefined` from
  (`user_id`, `followers_count`, `following_count`). Before this change the API
  sent `trader_id`/`username`/`created_at`/`total_followers`/`total_following`
  only, and "Joined Invalid Date" plus a link to `/profile/undefined` were the
  visible result (audit F-42).
* **The relation.** `follows` is a table; every number is a count of its rows;
  a repeated follow is idempotent; a follow of a trader who does not exist is a
  404 that changes nothing; unfollowing twice does not go negative; the follower
  list resolves to rows with usernames.
* **Fail-closed writes.** With the relation store unavailable, a follow answers
  503 and the response does not contain `followed: true`.

A **negative control** is not needed inside the file: every assertion here fails
against the previous implementation, which is checked by reverting
`api/profiles.py` and re-running (see the WP-03 evidence row in
`audit-2026-10/IMPLEMENTATION-BACKLOG.md`).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from api import profiles
from api.auth import TokenPayload, get_current_user
from database.user_models import User
from social.profiles import FollowStore, FollowStorageUnavailable, ProfileStore

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]

ALICE = "11111111-1111-1111-1111-111111111111"
BOB = "22222222-2222-2222-2222-222222222222"


def _alembic_config(url: str) -> Config:
    config = Config(str(REPO / "alembic.ini"))
    config.set_main_option("script_location", str(REPO / "alembic"))
    config.set_main_option("sqlalchemy.url", url)
    return config


class _BrokenFactory:
    """A session factory for a database that cannot be reached."""

    def __call__(self):  # pragma: no cover - the call itself must raise
        raise FollowStorageUnavailable("relation store unavailable (injected)")


@pytest.fixture()
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """An empty database built by the migrations, with two accounts in it."""
    monkeypatch.setenv("APP_ENV", "test")
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'profiles.db'}")
    monkeypatch.setenv("DATABASE_URL", str(engine.url))
    # The migrations are the schema source: `follows` must exist because the
    # migration creates it, not because a model happened to be imported.
    command.upgrade(_alembic_config(str(engine.url)), "head")
    factory = sessionmaker(bind=engine)
    session = factory()
    try:
        for user_id, name in ((ALICE, "alice"), (BOB, "bob")):
            session.add(
                User(
                    id=user_id,
                    email=f"{name}@example.com",
                    username=name,
                    hashed_password="x",
                    role="trader",
                    status="active",
                )
            )
        session.commit()
    finally:
        session.close()
    yield engine, factory
    engine.dispose()


@pytest.fixture()
def client(db, monkeypatch: pytest.MonkeyPatch):
    """TestClient for the profiles router, with stores pointed at the test database."""
    _engine, factory = db
    monkeypatch.setattr(profiles, "_identity_store", ProfileStore(session_factory=factory))
    monkeypatch.setattr(profiles, "_follows", FollowStore(session_factory=factory))
    monkeypatch.setattr(profiles, "_manager", profiles.TraderProfileManager())

    app = FastAPI()
    app.include_router(profiles.router)
    app.dependency_overrides[get_current_user] = _alice
    app.dependency_overrides[profiles.optional_viewer] = _alice
    return TestClient(app, raise_server_exceptions=False)


def _alice() -> TokenPayload:
    return TokenPayload(sub=ALICE, role="trader", username="alice", email="alice@example.com")


def _bob() -> TokenPayload:
    return TokenPayload(sub=BOB, role="trader", username="bob", email="bob@example.com")


# ── The contract ──────────────────────────────────────────────────────────────


def test_public_profile_sends_the_names_the_page_reads(client):
    r = client.get(f"/api/profiles/{BOB}")
    assert r.status_code == 200, r.text
    body = r.json()

    assert body["trader_id"] == BOB
    assert body["username"] == "bob"
    # Derived, not invented: no separate name is stored, so the handle is the
    # display name. The page renders `display_name || username`, and it used to
    # receive neither.
    assert body["display_name"] == "bob"
    assert body["joined_at"] and datetime.fromisoformat(body["joined_at"])
    assert body["created_at"] == body["joined_at"]
    # Measured: the relation table was read and is empty.
    assert body["total_followers"] == 0
    assert body["total_following"] == 0
    # The viewer is alice and she does not follow bob.
    assert body["is_following"] is False
    # Names this API never sends must not be advertised as present.
    assert "user_id" not in body
    assert "followers_count" not in body
    assert "following_count" not in body


def test_country_is_null_or_a_code_never_an_empty_string(client):
    body = client.get(f"/api/profiles/{BOB}").json()
    assert body["country"] is None  # nothing recorded — not ""

    saved = client.put("/api/profiles/me", json={"country": "ng"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["country"] == "NG"  # normalised to ISO 3166-1 alpha-2
    assert client.get("/api/profiles/me").json()["country"] == "NG"

    for bad in ("", "Nigeria", "N", "12"):
        assert client.put("/api/profiles/me", json={"country": bad}).status_code == 422, bad


def test_unknown_trader_is_404_but_an_unreadable_store_is_not(client, monkeypatch):
    assert client.get("/api/profiles/does-not-exist").status_code == 404
    # With the identity store unreachable and no in-process record, "does not
    # exist" cannot be distinguished from "cannot be read" — so it says 503
    # rather than answering 404 possibly falsely.
    monkeypatch.setattr(profiles, "_identity_store", ProfileStore(session_factory=_BrokenFactory()))
    assert client.get("/api/profiles/does-not-exist").status_code == 503


def test_display_name_and_country_survive_a_restart(client, db):
    """The edit form's own fields are stored where a new process can find them."""
    _engine, factory = db
    saved = client.put("/api/profiles/me", json={"display_name": "Ada L.", "country": "NG", "bio": "systematic"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["display_name"] == "Ada L."

    # A second app, built from new store instances over the same database — the
    # profile API's whole history was process memory, so this is the assertion
    # that separates "stored" from "remembered very briefly".
    fresh = FastAPI()
    fresh.include_router(profiles.router)
    fresh.dependency_overrides[get_current_user] = _alice
    fresh.dependency_overrides[profiles.optional_viewer] = _alice
    from unittest import mock

    with (
        mock.patch.object(profiles, "_manager", profiles.TraderProfileManager()),
        mock.patch.object(profiles, "_identity_store", ProfileStore(session_factory=factory)),
        mock.patch.object(profiles, "_follows", FollowStore(session_factory=factory)),
    ):
        restarted = TestClient(fresh, raise_server_exceptions=False)
        me = restarted.get("/api/profiles/me")
        assert me.status_code == 200, me.text
        assert me.json()["display_name"] == "Ada L."
        assert me.json()["country"] == "NG"
        assert me.json()["bio"] == "systematic"


def test_directory_is_the_account_table_not_an_empty_process_dict(client):
    r = client.get("/api/profiles")
    assert r.status_code == 200, r.text
    body = r.json()
    names = {p["username"] for p in body["profiles"]}
    assert names == {"alice", "bob"}
    assert body["total"] == 2
    # The table has no performance columns; the caller is told which ordering ran
    # instead of being handed one that silently means nothing.
    assert body["sort_by_applied"] == "username"


def test_signals_and_strategies_are_404_for_an_unknown_trader_and_empty_for_a_known_one(client):
    assert client.get("/api/profiles/ghost/signals").status_code == 404
    assert client.get("/api/profiles/ghost/strategies").status_code == 404
    signals = client.get(f"/api/profiles/{BOB}/signals")
    assert signals.status_code == 200
    assert signals.json() == {"signals": [], "total": 0}


# ── The relation ──────────────────────────────────────────────────────────────


def _row_count(engine, follower: str, followee: str) -> int:
    with engine.connect() as connection:
        return connection.execute(
            sa.text("SELECT COUNT(*) FROM follows WHERE follower_id = :f AND followee_id = :t"),
            {"f": follower, "t": followee},
        ).scalar_one()


def test_following_a_missing_trader_is_404_and_changes_no_counter(client):
    before = client.get("/api/profiles/me").json()
    r = client.post("/api/profiles/ghost/follow")
    assert r.status_code == 404, r.text
    assert "followed" not in r.json()
    after = client.get("/api/profiles/me").json()
    assert after["total_following"] == before["total_following"] == 0


def test_follow_is_idempotent_and_counts_once(client, db):
    engine, _factory = db
    first = client.post(f"/api/profiles/{BOB}/follow")
    assert first.status_code == 200, first.text
    assert first.json()["created"] is True
    assert first.json()["total_followers"] == 1

    second = client.post(f"/api/profiles/{BOB}/follow")
    assert second.status_code == 200, second.text
    assert second.json()["created"] is False
    assert second.json()["total_followers"] == 1
    assert _row_count(engine, ALICE, BOB) == 1

    assert client.get("/api/profiles/me").json()["total_following"] == 1


def test_unfollow_is_a_no_op_the_second_time_and_never_goes_negative(client, db):
    engine, _factory = db
    client.post(f"/api/profiles/{BOB}/follow")
    first = client.delete(f"/api/profiles/{BOB}/follow")
    assert first.json()["removed"] is True
    assert first.json()["total_followers"] == 0
    second = client.delete(f"/api/profiles/{BOB}/follow")
    assert second.json()["removed"] is False
    assert second.json()["total_followers"] == 0
    assert client.get("/api/profiles/me").json()["total_following"] == 0
    assert _row_count(engine, ALICE, BOB) == 0


def test_counters_equal_the_relation_rows_in_both_directions(client, db):
    engine, _factory = db
    client.post(f"/api/profiles/{BOB}/follow")
    bob = client.get(f"/api/profiles/{BOB}").json()
    alice = client.get("/api/profiles/me").json()
    assert (bob["total_followers"], bob["total_following"]) == (1, 0)
    assert (alice["total_followers"], alice["total_following"]) == (0, 1)
    with engine.connect() as connection:
        assert connection.execute(sa.text("SELECT COUNT(*) FROM follows")).scalar_one() == 1


def test_follower_list_resolves_to_rows_with_usernames(client):
    client.post(f"/api/profiles/{BOB}/follow")
    body = client.get(f"/api/profiles/{BOB}/followers").json()
    assert body["count"] == 1 == len(body["followers"])
    entry = body["followers"][0]
    assert entry["trader_id"] == ALICE
    assert entry["username"] == "alice"
    assert entry["since"]

    empty = client.get(f"/api/profiles/{BOB}/following").json()
    assert empty["count"] == 0 == len(empty["following"])

    # ...and the same list is refused for a trader who does not exist.
    assert client.get("/api/profiles/ghost/followers").status_code == 404


def test_follow_state_is_reported_per_viewer(client):
    """`is_following` is about the caller; bob sees his own view of alice."""
    client.post(f"/api/profiles/{BOB}/follow")
    assert client.get(f"/api/profiles/{BOB}").json()["is_following"] is True

    app = FastAPI()
    app.include_router(profiles.router)
    app.dependency_overrides[get_current_user] = _bob
    app.dependency_overrides[profiles.optional_viewer] = _bob
    bob_client = TestClient(app, raise_server_exceptions=False)
    assert bob_client.get(f"/api/profiles/{BOB}").json()["is_following"] is None  # own profile, no relation asked
    assert bob_client.get(f"/api/profiles/{ALICE}").json()["is_following"] is False


def test_self_follow_is_refused(client):
    assert client.post(f"/api/profiles/{ALICE}/follow").status_code == 400
    assert client.delete(f"/api/profiles/{ALICE}/follow").status_code == 400


def test_a_follow_that_cannot_be_written_is_not_reported_as_a_follow(client, monkeypatch):
    """Rule 1: a control that cannot fail is not a control — so inject the failure."""
    monkeypatch.setattr(profiles, "_follows", FollowStore(session_factory=_BrokenFactory()))
    r = client.post(f"/api/profiles/{BOB}/follow")
    assert r.status_code == 503, r.text
    assert "followed" not in r.json()

    # Reads degrade to "absent" rather than to zero: the counts are null, and the
    # profile still loads.
    body = client.get(f"/api/profiles/{BOB}")
    assert body.status_code == 200, body.text
    assert body.json()["total_followers"] is None
    assert body.json()["total_following"] is None


def test_optional_viewer_is_none_for_an_anonymous_reader():
    """The public profile route is readable without a token — absence, not a 401."""
    import asyncio

    from starlette.requests import Request

    request = Request({"type": "http", "method": "GET", "path": f"/api/profiles/{BOB}", "headers": []})
    assert asyncio.run(profiles.optional_viewer(request, None)) is None


def test_optional_viewer_hands_the_bearer_credentials_to_the_gate(monkeypatch):
    """The header must reach the gate.

    This is the defect the live check caught: `optional_viewer` called
    `get_current_user(request, None)` and dropped an `Authorization` header on
    the floor, so a signed-in reader was told they follow nobody. The assertion
    is on the wiring — the credential object that arrives is the one passed on —
    because whether the token itself is valid is `api.auth`'s own test surface.
    """
    import asyncio

    from fastapi.security import HTTPAuthorizationCredentials
    from starlette.requests import Request

    seen = {}

    def fake_gate(request, credentials):
        seen["credentials"] = credentials
        return TokenPayload(sub=ALICE, role="trader")

    monkeypatch.setattr(profiles, "get_current_user", fake_gate)
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="test-token")
    request = Request({"type": "http", "method": "GET", "path": f"/api/profiles/{BOB}", "headers": []})
    payload = asyncio.run(profiles.optional_viewer(request, creds))
    assert payload is not None and payload.sub == ALICE
    assert seen["credentials"] is creds
