# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Independent review of PR #438 at 743d1adef: authority that was borrowed.

* Rule 2 hole. A room-scoped sanction took its authority from room ownership,
  and the staff-target check only asked for the superadmin ROLE, so a
  superadmin with no moderator grant could ban an admin in a room it owned.
  A staff target now needs the superadmin role AND the moderator grant,
  whatever the scope.
* A platform moderator could invite anyone into anyone's private room and
  appoint its moderators. The invitee joined and read the whole history, and
  only the moderator's own read was logged. Inviting and appointing now need a
  real owner or moderator membership of the room, and every invite is audited.
* A room moderator could ban or mute the room's owner in that room.
* A globally muted user could create rooms, without limit; anyone could.
* The report queue showed a private room's reported messages to a platform
  moderator without the access row a direct read writes.
* delete, react and report did not re-check room access in their own write,
  and react ignored mutes.

Every test failed on 743d1adef (run on a ``git archive`` copy), except the
positive controls, which say so.
"""

from __future__ import annotations

import pytest

from tests.unit import _community as K
from tests.unit._community import ADMIN, ALICE, BOB, CAROL, MOD, SUPER, SUPER2, grant, h

pytestmark = pytest.mark.unit


@pytest.fixture
def env(monkeypatch):
    store, _directory, _sent = K.install(monkeypatch)
    return {"store": store, "client": K.client()}


def _caller(sub, role="trader"):
    from api.community_store import Caller

    return Caller(sub, role, sub)


def _actions(store, action=None):
    from database.community_models import CommunityModerationAction

    with store._session_factory() as s:
        rows = s.query(CommunityModerationAction).all()
        return [(r.actor_sub, r.action, r.target_sub, r.room_id, r.reason) for r in rows if action in (None, r.action)]


def _room(c, owner, kind="private", name="desk"):
    return c.post("/api/chat/rooms", json={"name": name, "type": kind}, headers=h(owner)).json()["id"]


def _sanction(c, by, target, kind="ban", room_id=None):
    body = {"kind": kind, "target_user_id": target, "reason": "review test"}
    if room_id:
        body["room_id"] = room_id
    return c.post("/api/chat/moderation/sanctions", json=body, headers=h(by))


# ── rule 2: a staff target needs the role AND the grant, in every scope ─────


class TestStaffTargetsNeedTheGrantInEveryScope:
    def test_a_superadmin_room_owner_without_the_grant_cannot_ban_an_admin(self, env):
        c = env["client"]
        rid = _room(c, SUPER, kind="public", name="s-room")
        r = _sanction(c, SUPER, ADMIN, room_id=rid)
        assert r.status_code == 403
        assert _actions(env["store"], "ban") == []

    def test_nor_mute_one(self, env):
        c = env["client"]
        rid = _room(c, SUPER, kind="public", name="s-room")
        assert _sanction(c, SUPER, ADMIN, kind="mute", room_id=rid).status_code == 403

    def test_with_the_grant_it_can(self, env):
        """Positive control (passed before too)."""
        c = env["client"]
        rid = _room(c, SUPER, kind="public", name="s-room")
        grant(c, SUPER, by=SUPER2)
        assert _sanction(c, SUPER, ADMIN, room_id=rid).status_code == 200


# ── a platform moderator grant does not let anyone into a private room ──────


class TestInvitingNeedsRealMembership:
    def test_a_platform_moderator_cannot_invite_into_someone_elses_room(self, env):
        c = env["client"]
        grant(c, MOD)
        rid = _room(c, ALICE)
        c.post(f"/api/chat/rooms/{rid}/messages", json={"content": "secret plan"}, headers=h(ALICE))
        assert c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": CAROL}, headers=h(MOD)).status_code == 403
        assert c.post(f"/api/chat/rooms/{rid}/join", headers=h(CAROL)).status_code == 404
        assert c.get(f"/api/chat/rooms/{rid}/messages", headers=h(CAROL)).status_code == 404

    def test_a_platform_moderator_cannot_appoint_room_moderators(self, env):
        c = env["client"]
        grant(c, MOD)
        rid = _room(c, ALICE)
        c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": BOB}, headers=h(ALICE))
        c.post(f"/api/chat/rooms/{rid}/join", headers=h(BOB))
        r = c.post(f"/api/chat/rooms/{rid}/moderators/{BOB}", json={"reason": "take over"}, headers=h(MOD))
        assert r.status_code == 403

    def test_every_invite_is_audited(self, env):
        c = env["client"]
        rid = _room(c, ALICE)
        assert c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": BOB}, headers=h(ALICE)).status_code == 200
        assert [(a, t, room) for a, _act, t, room, _r in _actions(env["store"], "invite")] == [(ALICE, BOB, rid)]

    def test_a_room_moderator_member_still_invites(self, env):
        """Positive control (passed before too): real membership is enough."""
        c = env["client"]
        rid = _room(c, ALICE)
        c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": BOB}, headers=h(ALICE))
        c.post(f"/api/chat/rooms/{rid}/join", headers=h(BOB))
        c.post(f"/api/chat/rooms/{rid}/moderators/{BOB}", json={"reason": "helping"}, headers=h(ALICE))
        assert c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": CAROL}, headers=h(BOB)).status_code == 200


# ── the owner of a room cannot be sanctioned in it ──────────────────────────


class TestTheOwnerIsGuarded:
    @pytest.mark.parametrize("kind", ["ban", "mute"])
    def test_a_room_moderator_cannot_sanction_the_owner_in_the_room(self, env, kind):
        c = env["client"]
        rid = _room(c, ALICE)
        c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": BOB}, headers=h(ALICE))
        c.post(f"/api/chat/rooms/{rid}/join", headers=h(BOB))
        c.post(f"/api/chat/rooms/{rid}/moderators/{BOB}", json={"reason": "help me"}, headers=h(ALICE))
        assert _sanction(c, BOB, ALICE, kind=kind, room_id=rid).status_code == 409
        assert c.get(f"/api/chat/rooms/{rid}/messages", headers=h(ALICE)).status_code == 200


# ── creating rooms: not while muted, and not without limit ──────────────────


class TestCreatingRooms:
    def test_a_globally_muted_user_cannot_create_a_room(self, env):
        c = env["client"]
        grant(c, MOD)
        assert _sanction(c, MOD, BOB, kind="mute").status_code == 200
        r = c.post("/api/chat/rooms", json={"name": "BUY NOW", "type": "public"}, headers=h(BOB))
        assert r.status_code == 403
        assert all(x["name"] != "BUY NOW" for x in c.get("/api/chat/rooms", headers=h(CAROL)).json()["rooms"])

    def test_room_creation_is_limited_per_user(self, env, monkeypatch):
        monkeypatch.setenv("COMMUNITY_ROOMS_PER_DAY", "2")
        c = env["client"]
        assert _room(c, BOB, name="one")
        assert _room(c, BOB, name="two")
        r = c.post("/api/chat/rooms", json={"name": "three", "type": "public"}, headers=h(BOB))
        assert r.status_code == 429
        assert c.post("/api/chat/rooms", json={"name": "carols", "type": "public"}, headers=h(CAROL)).status_code == 200


# ── the report queue is a read, and a private room's read is logged ─────────


class TestReportQueueReadsAreLogged:
    def test_a_platform_moderator_reading_a_private_rooms_report_is_logged(self, env):
        c, store = env["client"], env["store"]
        rid = _room(c, ALICE)
        c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": BOB}, headers=h(ALICE))
        c.post(f"/api/chat/rooms/{rid}/join", headers=h(BOB))
        mid = c.post(f"/api/chat/rooms/{rid}/messages", json={"content": "private words"}, headers=h(ALICE)).json()[
            "id"
        ]
        assert (
            c.post(f"/api/chat/rooms/{rid}/messages/{mid}/report", json={"reason": "spam"}, headers=h(BOB)).status_code
            == 200
        )
        grant(c, MOD)
        queue = c.get("/api/chat/moderation/reports", headers=h(MOD)).json()
        assert "private words" in str(queue)
        logged = [(a, room) for a, act, _t, room, _r in _actions(store, "private_room_access")]
        assert (MOD, rid) in logged

    def test_the_rooms_own_owner_reading_it_is_not_logged(self, env):
        """Positive control (passed before too): a member reading their own room is not moderator access."""
        c, store = env["client"], env["store"]
        rid = _room(c, ALICE)
        c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": BOB}, headers=h(ALICE))
        c.post(f"/api/chat/rooms/{rid}/join", headers=h(BOB))
        mid = c.post(f"/api/chat/rooms/{rid}/messages", json={"content": "private words"}, headers=h(ALICE)).json()[
            "id"
        ]
        c.post(f"/api/chat/rooms/{rid}/messages/{mid}/report", json={"reason": "spam"}, headers=h(BOB))
        assert c.get("/api/chat/moderation/reports", headers=h(ALICE)).status_code == 200
        assert _actions(store, "private_room_access") == []


# ── delete, react and report re-check access in their own write ─────────────


class TestOtherWritesRecheckAccess:
    def _removed_bob(self, c):
        rid = _room(c, ALICE)
        c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": BOB}, headers=h(ALICE))
        c.post(f"/api/chat/rooms/{rid}/join", headers=h(BOB))
        own = c.post(f"/api/chat/rooms/{rid}/messages", json={"content": "mine"}, headers=h(BOB)).json()["id"]
        theirs = c.post(f"/api/chat/rooms/{rid}/messages", json={"content": "alice"}, headers=h(ALICE)).json()["id"]
        r = c.post(f"/api/chat/rooms/{rid}/members/{BOB}/remove", json={"reason": "off topic"}, headers=h(ALICE))
        assert r.status_code == 200
        return rid, own, theirs

    def test_react_after_removal_is_refused(self, env):
        from api.community_store import Refused

        rid, _own, theirs = self._removed_bob(env["client"])
        with pytest.raises(Refused) as exc:
            env["store"].react(_caller(BOB), rid, theirs, "👍", True)
        assert exc.value.status == 404

    def test_report_after_removal_is_refused(self, env):
        from api.community_store import Refused

        rid, _own, theirs = self._removed_bob(env["client"])
        with pytest.raises(Refused) as exc:
            env["store"].report(_caller(BOB), rid, theirs, "spam", None)
        assert exc.value.status == 404

    def test_delete_after_removal_is_refused(self, env):
        from api.community_store import Refused

        rid, own, _theirs = self._removed_bob(env["client"])
        with pytest.raises(Refused) as exc:
            env["store"].delete(_caller(BOB), rid, own, None)
        assert exc.value.status == 404

    def test_a_muted_user_cannot_react(self, env):
        from api.community_store import Refused

        c = env["client"]
        mid = c.post("/api/chat/rooms/general/messages", json={"content": "hi"}, headers=h(ALICE)).json()["id"]
        grant(c, MOD)
        assert _sanction(c, MOD, BOB, kind="mute", room_id="general").status_code == 200
        with pytest.raises(Refused) as exc:
            env["store"].react(_caller(BOB), "general", mid, "👍", True)
        assert exc.value.status == 403

    def test_a_member_still_reacts_reports_and_deletes(self, env):
        """Positive control (passed before too)."""
        c, store = env["client"], env["store"]
        rid = _room(c, ALICE)
        c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": BOB}, headers=h(ALICE))
        c.post(f"/api/chat/rooms/{rid}/join", headers=h(BOB))
        own = c.post(f"/api/chat/rooms/{rid}/messages", json={"content": "mine"}, headers=h(BOB)).json()["id"]
        theirs = c.post(f"/api/chat/rooms/{rid}/messages", json={"content": "alice"}, headers=h(ALICE)).json()["id"]
        assert store.react(_caller(BOB), rid, theirs, "👍", True)["count"] == 1
        assert store.report(_caller(BOB), rid, theirs, "spam", None)["state"] == "open"
        assert store.delete(_caller(BOB), rid, own, None)["deleted"] is True
