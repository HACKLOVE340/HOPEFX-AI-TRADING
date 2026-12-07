# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Codex review of PR #438: the store's write paths re-check what the route checked.

* 4826819730 — flood control counted, then inserted. Concurrent sends from one
  user each saw a count under the limit and all inserted. Every send (room
  messages and DMs) now takes a per-sender lock inside its transaction before
  counting: ``pg_advisory_xact_lock`` on PostgreSQL, a per-sender process lock
  elsewhere. **PostgreSQL itself was not run here**; the PostgreSQL branch is
  pinned by the SQL it issues, and the race is reproduced on SQLite.
* 4826819749 / 4826819800 — a globally banned user could still create rooms.
* 4826819784 / 4826819841 — two workers seeding the default rooms at once: the
  loser's insert raised IntegrityError, outside the route's error mapping (500).
* 4826819870 — removing a room moderator and inviting them back restored the
  moderator role with the membership.
* 4826819901 — ``post()`` checked the room and the mute but not membership,
  bans or support-room ownership, so a send already past the route's check
  still wrote after access was revoked.

Every class failed on 84f20b565 (run on a ``git archive`` copy of that commit),
except the positive controls named in each class.
"""

from __future__ import annotations

import threading

import pytest

from tests.unit import _community as K
from tests.unit._community import ALICE, BOB, CAROL, MOD, grant, h

pytestmark = pytest.mark.unit


@pytest.fixture
def env(monkeypatch):
    store, directory, sent = K.install(monkeypatch)
    return {"store": store, "client": K.client()}


def _caller(sub):
    from api.community_store import Caller

    return Caller(sub, "trader", sub)


def _private(c, owner=ALICE, members=()):
    rid = c.post("/api/chat/rooms", json={"name": "desk", "type": "private"}, headers=h(owner)).json()["id"]
    for m in members:
        assert c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": m}, headers=h(owner)).status_code == 200
        assert c.post(f"/api/chat/rooms/{rid}/join", headers=h(m)).status_code == 200
    return rid


def _ban(c, target, room_id=None):
    grant(c, MOD)
    body = {"kind": "ban", "target_user_id": target, "reason": "abuse"}
    if room_id:
        body["room_id"] = room_id
    assert c.post("/api/chat/moderation/sanctions", json=body, headers=h(MOD)).status_code == 200


# ── 4826819901: post() re-checks access in its own transaction ──────────────


class TestPostRechecksAccess:
    def test_a_removed_member_cannot_post_with_a_send_already_in_flight(self, env):
        from api.community_store import Refused

        c, store = env["client"], env["store"]
        rid = _private(c, members=[BOB])
        # The route's check passed; the removal lands before the write.
        assert (
            c.post(
                f"/api/chat/rooms/{rid}/members/{BOB}/remove", json={"reason": "off topic"}, headers=h(ALICE)
            ).status_code
            == 200
        )
        with pytest.raises(Refused) as exc:
            store.post(_caller(BOB), rid, "still here?")
        assert exc.value.status == 404

    def test_a_room_ban_landing_mid_send_refuses_the_write(self, env):
        from api.community_store import Refused

        c, store = env["client"], env["store"]
        _ban(c, BOB, room_id="general")
        with pytest.raises(Refused) as exc:
            store.post(_caller(BOB), "general", "hello")
        assert exc.value.status == 404

    def test_a_global_ban_refuses_public_writes(self, env):
        from api.community_store import Refused

        c, store = env["client"], env["store"]
        _ban(c, BOB)
        with pytest.raises(Refused):
            store.post(_caller(BOB), "general", "hello")

    def test_another_users_support_room_is_refused_without_the_grant(self, env):
        from api.community_store import Refused

        c, store = env["client"], env["store"]
        support = c.get("/api/chat/rooms/support", headers=h(ALICE)).json()["id"]
        with pytest.raises(Refused) as exc:
            store.post(_caller(BOB), support, "let me in")
        assert exc.value.status == 404

    def test_positive_controls(self, env):
        """Passed before the fix too: these are the writes the re-check must keep."""
        c, store = env["client"], env["store"]
        rid = _private(c, members=[BOB])
        assert store.post(_caller(BOB), rid, "member")["content"] == "member"
        support = c.get("/api/chat/rooms/support", headers=h(ALICE)).json()["id"]
        _ban(c, ALICE)
        assert store.post(_caller(ALICE), support, "why")["content"] == "why"


# ── 4826819749 / 4826819800: a globally banned user cannot create rooms ──────


class TestBannedUsersCannotCreateRooms:
    @pytest.mark.parametrize("kind", ["public", "private"])
    def test_a_globally_banned_user_cannot_create_a_room(self, env, kind):
        c = env["client"]
        _ban(c, BOB)
        r = c.post("/api/chat/rooms", json={"name": "spam", "type": kind}, headers=h(BOB))
        assert r.status_code == 403
        names = [x["name"] for x in c.get("/api/chat/rooms", headers=h(CAROL)).json()["rooms"]]
        assert "spam" not in names

    def test_a_room_ban_does_not_stop_creating_rooms(self, env):
        """Positive control (passed before): a ban in one room is not a ban everywhere."""
        c = env["client"]
        _ban(c, BOB, room_id="general")
        assert c.post("/api/chat/rooms", json={"name": "mine", "type": "public"}, headers=h(BOB)).status_code == 200


# ── 4826819870: removal clears a room moderator's role ───────────────────────


class TestRemovalClearsTheModeratorRole:
    def _promote(self, c, rid, who):
        r = c.post(f"/api/chat/rooms/{rid}/moderators/{who}", json={"reason": "helping"}, headers=h(ALICE))
        assert r.status_code == 200, r.text

    def _is_moderator(self, store, rid, who):
        from database.community_models import CommunityRoomMember

        with store._session_factory() as s:
            row = s.query(CommunityRoomMember).filter_by(room_id=rid, user_sub=who).one()
            return row.role

    def test_remove_then_reinvite_comes_back_as_a_member(self, env):
        c = env["client"]
        rid = _private(c, members=[BOB, CAROL])
        self._promote(c, rid, BOB)
        assert (
            c.post(
                f"/api/chat/rooms/{rid}/members/{BOB}/remove", json={"reason": "stepping down"}, headers=h(ALICE)
            ).status_code
            == 200
        )
        assert c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": BOB}, headers=h(ALICE)).status_code == 200
        assert c.post(f"/api/chat/rooms/{rid}/join", headers=h(BOB)).json()["role"] == "member"
        r = c.post(f"/api/chat/rooms/{rid}/members/{CAROL}/remove", json={"reason": "test"}, headers=h(BOB))
        assert r.status_code == 403

    def test_removal_from_a_public_room_then_rejoin_is_a_member(self, env):
        c = env["client"]
        rid = c.post("/api/chat/rooms", json={"name": "town", "type": "public"}, headers=h(ALICE)).json()["id"]
        assert c.post(f"/api/chat/rooms/{rid}/join", headers=h(BOB)).status_code == 200
        self._promote(c, rid, BOB)
        assert (
            c.post(
                f"/api/chat/rooms/{rid}/members/{BOB}/remove", json={"reason": "stepping down"}, headers=h(ALICE)
            ).status_code
            == 200
        )
        assert c.post(f"/api/chat/rooms/{rid}/join", headers=h(BOB)).json()["role"] == "member"

    def test_leaving_then_rejoining_is_a_member(self, env):
        c, store = env["client"], env["store"]
        rid = c.post("/api/chat/rooms", json={"name": "town", "type": "public"}, headers=h(ALICE)).json()["id"]
        assert c.post(f"/api/chat/rooms/{rid}/join", headers=h(BOB)).status_code == 200
        self._promote(c, rid, BOB)
        assert c.post(f"/api/chat/rooms/{rid}/leave", headers=h(BOB)).status_code == 200
        assert c.post(f"/api/chat/rooms/{rid}/join", headers=h(BOB)).json()["role"] == "member"
        assert self._is_moderator(store, rid, BOB) == "member"


# ── 4826819784 / 4826819841: seeding the default rooms is race-safe ──────────


class TestSeedingIsRaceSafe:
    def test_a_competing_seed_between_read_and_commit_does_not_raise(self, tmp_path):
        from sqlalchemy import create_engine, event
        from sqlalchemy.orm import Session, sessionmaker

        import database.community_models as cm
        from api.community_store import _DEFAULT_ROOMS, CommunityStore

        engine = create_engine(f"sqlite:///{tmp_path / 'seed.db'}")
        cm.CommunityRoom.metadata.create_all(engine, tables=[cm.CommunityRoom.__table__])
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        ours, theirs = CommunityStore(factory, tenant="t"), CommunityStore(factory, tenant="t")
        fired = []

        @event.listens_for(Session, "before_commit")
        def _other_worker_seeds_first(session):
            if not fired and session.bind is engine:
                fired.append(True)
                theirs.seed_defaults()

        try:
            ours.seed_defaults()
        finally:
            event.remove(Session, "before_commit", _other_worker_seeds_first)
        assert fired
        with factory() as s:
            ids = sorted(r.id for r in s.query(cm.CommunityRoom).all())
        assert ids == sorted(rid for rid, *_ in _DEFAULT_ROOMS)


# ── 4826819730: flood control is serialised per sender ───────────────────────


class TestFloodIsSerialisedPerSender:
    def test_concurrent_sends_cannot_exceed_the_burst_limit(self, tmp_path, monkeypatch):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        import database.community_models as cm
        from api import community_store as cs
        from database.community_models import CommunityDirectMessage, CommunityMessage

        monkeypatch.setenv("COMMUNITY_BURST_MESSAGES", "3")
        # A long window: a slow machine must not let the first sends age out of it.
        monkeypatch.setenv("COMMUNITY_BURST_WINDOW_S", "3600")
        engine = create_engine(f"sqlite:///{tmp_path / 'flood.db'}", connect_args={"timeout": 30})
        cm.CommunityRoom.metadata.create_all(engine)
        store = cs.CommunityStore(sessionmaker(bind=engine, expire_on_commit=False), tenant="t")
        store.seed_defaults()

        senders = 8
        # Hold every sender between its count and its insert until all have
        # counted: the interleaving that let all of them through. With the
        # lock, only one can be inside at a time, so the barrier times out
        # once and the rest go through one by one.
        barrier = threading.Barrier(senders, timeout=1.0)
        original = cs.CommunityStore._flood

        def flood_then_wait(self, session, sub):
            original(self, session, sub)
            try:
                barrier.wait()
            except threading.BrokenBarrierError:
                pass

        monkeypatch.setattr(cs.CommunityStore, "_flood", flood_then_wait)
        refused: list[int] = []

        def send(i):
            try:
                if i % 2:
                    store.send_dm(_caller(BOB), CAROL, f"dm {i}")
                else:
                    store.post(_caller(BOB), "general", f"msg {i}")
            except cs.Refused as exc:
                refused.append(exc.status)

        threads = [threading.Thread(target=send, args=(i,)) for i in range(senders)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        with engine.connect() as conn:
            from sqlalchemy import func, select

            written = (
                conn.execute(select(func.count()).select_from(CommunityMessage)).scalar()
                + conn.execute(select(func.count()).select_from(CommunityDirectMessage)).scalar()
            )
        assert written == 3
        assert refused == [429] * (senders - 3)

    def test_postgresql_takes_a_per_sender_transaction_lock(self):
        """PostgreSQL was not run: this pins the statement the lock issues there."""
        from api.community_store import CommunityStore

        executed: list[tuple[str, dict]] = []

        class _Dialect:
            name = "postgresql"

        class _Bind:
            dialect = _Dialect()

        class _Session:
            def get_bind(self):
                return _Bind()

            def execute(self, statement, params=None):
                executed.append((str(statement), dict(params or {})))

        store = CommunityStore(lambda: None, tenant="t")
        with store._sender_lock(_Session(), BOB):
            pass
        with store._sender_lock(_Session(), CAROL):
            pass
        assert [sql for sql, _ in executed] == ["SELECT pg_advisory_xact_lock(:key)"] * 2
        keys = [p["key"] for _, p in executed]
        assert keys[0] != keys[1] and all(-(2**63) <= k < 2**63 for k in keys)
        assert store._sender_key(BOB) == keys[0] == CommunityStore(lambda: None, tenant="t")._sender_key(BOB)
        assert CommunityStore(lambda: None, tenant="other")._sender_key(BOB) != keys[0]
