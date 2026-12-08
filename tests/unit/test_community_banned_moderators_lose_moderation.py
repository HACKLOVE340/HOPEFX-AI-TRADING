# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A banned moderator keeps no moderation power (second independent review of PR #438).

The moderation routes (report queue, resolving a report, lifting, listing
sanctions, the action log, sanctioning globally, inviting) never passed through
``_room_for`` / ``_access``, and the moderator checks under them ignored the
caller's own bans. A room ban also left the membership active with role
``moderator``. So a moderator banned from a private room still read messages
posted there AFTER the ban through the report queue (writing no access row,
being "an active member"), resolved reports, lifted sanctions and read the log;
and a globally banned platform moderator still banned others and read every
room's report queue, private rooms included.

Now ``_is_platform_moderator`` is false while the caller is globally banned,
``_is_member_moderator`` (and so ``_is_room_moderator``) is false while the
caller is banned in that room or globally, ``_moderated_room_ids`` drops rooms
the caller is banned from and is EMPTY, not "every room", for a globally banned
caller, and a room ban demotes a room moderator to member.

Also here: a globally banned user cannot be invited (no invite row, no
notification naming the room), and an anonymous socket to ``support`` creates
no support room.

Every test failed on 30e0989dc (run on a ``git archive`` copy), except the
positive controls, which say so.

Third independent review (5ef7cb812): a PLATFORM moderator who is only
ROOM-banned still moderated that room, because ``_is_room_moderator`` answered
yes from the platform grant before looking at the room ban, and
``_moderated_room_ids`` answered "every room" before subtracting banned rooms.
``TestARoomBanEndsPlatformModerationOfThatRoom`` and
``TestABannedOwnerCannotAppoint`` failed on 5ef7cb812, except their positive
controls.
"""

from __future__ import annotations

import pytest

from tests.unit import _community as K
from tests.unit._community import ALICE, BOB, CAROL, MOD, grant, h

pytestmark = pytest.mark.unit


@pytest.fixture
def env(monkeypatch):
    store, _directory, sent = K.install(monkeypatch)
    return {"store": store, "client": K.client(), "sent": sent}


def _sanction(c, by, target, kind="ban", room_id=None):
    body = {"kind": kind, "target_user_id": target, "reason": "review test"}
    if room_id:
        body["room_id"] = room_id
    return c.post("/api/chat/moderation/sanctions", json=body, headers=h(by))


def _member_role(store, rid, who):
    from database.community_models import CommunityRoomMember

    with store._session_factory() as s:
        return s.query(CommunityRoomMember).filter_by(room_id=rid, user_sub=who).one().role


@pytest.fixture
def room_banned_bob(env):
    """Alice's private room: Bob its moderator, then room-banned; Carol posts AFTER the ban."""
    c = env["client"]
    rid = c.post("/api/chat/rooms", json={"name": "desk", "type": "private"}, headers=h(ALICE)).json()["id"]
    for who in (BOB, CAROL):
        assert c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": who}, headers=h(ALICE)).status_code == 200
        assert c.post(f"/api/chat/rooms/{rid}/join", headers=h(who)).status_code == 200
    r = c.post(f"/api/chat/rooms/{rid}/moderators/{BOB}", json={"reason": "help me"}, headers=h(ALICE))
    assert r.status_code == 200
    assert _sanction(c, ALICE, BOB, room_id=rid).status_code == 200
    assert c.get(f"/api/chat/rooms/{rid}/messages", headers=h(BOB)).status_code == 404
    mid = c.post(f"/api/chat/rooms/{rid}/messages", json={"content": "said after the ban"}, headers=h(CAROL)).json()[
        "id"
    ]
    report = c.post(f"/api/chat/rooms/{rid}/messages/{mid}/report", json={"reason": "spam"}, headers=h(ALICE)).json()
    mute = _sanction(c, ALICE, CAROL, kind="mute", room_id=rid).json()
    return {**env, "rid": rid, "report": report["id"], "mute": mute["id"]}


class TestARoomBanEndsRoomModeration:
    def test_the_ban_demotes_the_moderator(self, room_banned_bob):
        e = room_banned_bob
        assert _member_role(e["store"], e["rid"], BOB) == "member"

    def test_the_report_queue_does_not_show_what_was_said_after_the_ban(self, room_banned_bob):
        c = room_banned_bob["client"]
        r = c.get("/api/chat/moderation/reports", headers=h(BOB))
        assert r.status_code == 403
        assert "said after the ban" not in r.text

    def test_the_report_cannot_be_resolved(self, room_banned_bob):
        e = room_banned_bob
        body = {"action": "delete_message", "reason": "spam"}
        r = e["client"].post(f"/api/chat/moderation/reports/{e['report']}/resolve", json=body, headers=h(BOB))
        assert r.status_code == 404

    def test_the_owners_sanction_cannot_be_lifted(self, room_banned_bob):
        e = room_banned_bob
        r = e["client"].post(
            f"/api/chat/moderation/sanctions/{e['mute']}/lift", json={"reason": "free"}, headers=h(BOB)
        )
        assert r.status_code == 403

    @pytest.mark.parametrize("path", ["sanctions", "actions"])
    def test_sanctions_and_the_log_are_closed(self, room_banned_bob, path):
        assert room_banned_bob["client"].get(f"/api/chat/moderation/{path}", headers=h(BOB)).status_code == 403

    def test_nobody_can_be_invited_or_sanctioned_by_him(self, room_banned_bob):
        from api.community_store import Caller, Refused

        e = room_banned_bob
        with pytest.raises(Refused):
            e["store"].invite(Caller(BOB, "trader", BOB), e["rid"], MOD)
        # The route hides the room from him (404), and the store refuses on its own too.
        assert _sanction(e["client"], BOB, CAROL, kind="mute", room_id=e["rid"]).status_code == 404
        with pytest.raises(Refused):
            e["store"].sanction(
                Caller(BOB, "trader", BOB),
                kind="mute",
                target=CAROL,
                target_role="trader",
                room_id=e["rid"],
                minutes=None,
                reason="review test",
            )

    def test_he_is_not_a_moderator_anywhere(self, room_banned_bob):
        r = room_banned_bob["client"].get("/api/chat/moderation/me", headers=h(BOB))
        assert r.json() == {"moderator": False}

    def test_the_owner_still_moderates(self, room_banned_bob):
        """Positive control (passed before too)."""
        c = room_banned_bob["client"]
        assert c.get("/api/chat/moderation/reports", headers=h(ALICE)).status_code == 200


@pytest.fixture
def banned_platform_moderator(env):
    """MOD holds the platform moderator grant and is then globally banned by BOB, another moderator."""
    c = env["client"]
    grant(c, MOD)
    grant(c, BOB)
    rid = c.post("/api/chat/rooms", json={"name": "desk", "type": "private"}, headers=h(ALICE)).json()["id"]
    c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": CAROL}, headers=h(ALICE))
    c.post(f"/api/chat/rooms/{rid}/join", headers=h(CAROL))
    mid = c.post(f"/api/chat/rooms/{rid}/messages", json={"content": "private words"}, headers=h(ALICE)).json()["id"]
    report = c.post(f"/api/chat/rooms/{rid}/messages/{mid}/report", json={"reason": "spam"}, headers=h(CAROL)).json()
    mute = _sanction(c, BOB, CAROL, kind="mute").json()
    assert _sanction(c, BOB, MOD).status_code == 200
    return {**env, "rid": rid, "report": report["id"], "mute": mute["id"]}


class TestAGlobalBanEndsPlatformModeration:
    def test_cannot_ban_anyone_globally(self, banned_platform_moderator):
        assert _sanction(banned_platform_moderator["client"], MOD, ALICE).status_code == 403

    def test_cannot_sanction_in_a_room(self, banned_platform_moderator):
        """Guard (passed before too): the route's room check already hides the room from him."""
        r = _sanction(banned_platform_moderator["client"], MOD, ALICE, kind="mute", room_id="general")
        assert r.status_code == 404

    def test_cannot_read_the_report_queue(self, banned_platform_moderator):
        r = banned_platform_moderator["client"].get("/api/chat/moderation/reports", headers=h(MOD))
        assert r.status_code == 403
        assert "private words" not in r.text

    def test_cannot_resolve_a_report(self, banned_platform_moderator):
        e = banned_platform_moderator
        body = {"action": "dismiss", "reason": "fine"}
        r = e["client"].post(f"/api/chat/moderation/reports/{e['report']}/resolve", json=body, headers=h(MOD))
        assert r.status_code == 404

    def test_cannot_lift(self, banned_platform_moderator):
        e = banned_platform_moderator
        r = e["client"].post(
            f"/api/chat/moderation/sanctions/{e['mute']}/lift", json={"reason": "free"}, headers=h(MOD)
        )
        assert r.status_code == 403

    @pytest.mark.parametrize("path", ["sanctions", "actions"])
    def test_cannot_list_sanctions_or_the_log(self, banned_platform_moderator, path):
        assert (
            banned_platform_moderator["client"].get(f"/api/chat/moderation/{path}", headers=h(MOD)).status_code == 403
        )

    def test_is_not_a_moderator(self, banned_platform_moderator):
        r = banned_platform_moderator["client"].get("/api/chat/moderation/me", headers=h(MOD))
        assert r.json() == {"moderator": False}

    def test_the_other_moderator_still_moderates(self, banned_platform_moderator):
        """Positive control (passed before too)."""
        c = banned_platform_moderator["client"]
        assert c.get("/api/chat/moderation/reports", headers=h(BOB)).status_code == 200


class TestABannedUserCannotBeInvited:
    def test_no_invite_row_and_no_notification(self, env):
        from database.community_models import CommunityRoomMember

        c, store = env["client"], env["store"]
        grant(c, MOD)
        assert _sanction(c, MOD, CAROL).status_code == 200
        rid = c.post("/api/chat/rooms", json={"name": "secret desk", "type": "private"}, headers=h(ALICE)).json()["id"]
        env["sent"].clear()
        r = c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": CAROL}, headers=h(ALICE))
        assert r.status_code == 403
        assert "ban" not in r.text.lower()
        assert env["sent"] == []
        with store._session_factory() as s:
            assert s.query(CommunityRoomMember).filter_by(room_id=rid, user_sub=CAROL).count() == 0


class TestAnAnonymousSupportSocketCreatesNothing:
    def test_no_support_room_row(self, monkeypatch):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from api.community_chat import router, ws_router
        from database.community_models import CommunityRoom

        store, _d, _s = K.install(monkeypatch)
        monkeypatch.setenv("WS_AUTH_REQUIRED", "false")
        app = FastAPI()
        app.include_router(router)
        app.include_router(ws_router)
        with TestClient(app) as tc:
            with tc.websocket_connect("/ws/chat/support") as ws:
                assert ws.receive_json()["code"] == "ROOM_NOT_FOUND"
        with store._session_factory() as s:
            assert s.query(CommunityRoom).filter_by(kind="support").count() == 0


@pytest.fixture
def platform_moderator_room_banned(env):
    """MOD holds the PLATFORM moderator grant and is room-banned from Alice's private room."""
    c = env["client"]
    grant(c, MOD)
    rid = c.post("/api/chat/rooms", json={"name": "desk", "type": "private"}, headers=h(ALICE)).json()["id"]
    for who in (BOB, CAROL):
        assert c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": who}, headers=h(ALICE)).status_code == 200
        assert c.post(f"/api/chat/rooms/{rid}/join", headers=h(who)).status_code == 200
    assert _sanction(c, ALICE, MOD, room_id=rid).status_code == 200
    assert c.get(f"/api/chat/rooms/{rid}/messages", headers=h(MOD)).status_code == 404
    mid = c.post(f"/api/chat/rooms/{rid}/messages", json={"content": "secret after the ban"}, headers=h(CAROL)).json()[
        "id"
    ]
    report = c.post(f"/api/chat/rooms/{rid}/messages/{mid}/report", json={"reason": "spam"}, headers=h(BOB)).json()
    mute = _sanction(c, ALICE, CAROL, kind="mute", room_id=rid).json()
    # Elsewhere he still moderates: a public-room report and a global mute he can see.
    gid = c.post("/api/chat/rooms/general/messages", json={"content": "public words"}, headers=h(CAROL)).json()["id"]
    c.post(f"/api/chat/rooms/general/messages/{gid}/report", json={"reason": "spam"}, headers=h(BOB))
    global_mute = _sanction(c, MOD, BOB, kind="mute").json()
    return {**env, "rid": rid, "report": report["id"], "mute": mute["id"], "global_mute": global_mute["id"]}


class TestARoomBanEndsPlatformModerationOfThatRoom:
    def test_the_report_queue_hides_the_banned_room(self, platform_moderator_room_banned):
        r = platform_moderator_room_banned["client"].get("/api/chat/moderation/reports", headers=h(MOD))
        assert r.status_code == 200
        assert "secret after the ban" not in r.text
        assert "public words" in r.text  # positive control: the rest of the queue

    def test_cannot_resolve_a_report_in_the_banned_room(self, platform_moderator_room_banned):
        e = platform_moderator_room_banned
        body = {"action": "delete_message", "reason": "spam"}
        r = e["client"].post(f"/api/chat/moderation/reports/{e['report']}/resolve", json=body, headers=h(MOD))
        assert r.status_code == 404

    def test_cannot_lift_in_the_banned_room(self, platform_moderator_room_banned):
        e = platform_moderator_room_banned
        r = e["client"].post(
            f"/api/chat/moderation/sanctions/{e['mute']}/lift", json={"reason": "free"}, headers=h(MOD)
        )
        assert r.status_code == 403

    def test_sanctions_and_the_log_exclude_the_banned_room(self, platform_moderator_room_banned):
        e = platform_moderator_room_banned
        for path in ("sanctions", "actions"):
            r = e["client"].get(f"/api/chat/moderation/{path}", headers=h(MOD))
            assert r.status_code == 200
            assert e["rid"] not in r.text
        # Positive control: global rows (room_id NULL) are still listed.
        assert e["global_mute"] in e["client"].get("/api/chat/moderation/sanctions", headers=h(MOD)).text

    def test_he_still_moderates_elsewhere(self, platform_moderator_room_banned):
        """Positive control (passed before too)."""
        e = platform_moderator_room_banned
        assert e["client"].get("/api/chat/moderation/me", headers=h(MOD)).json() == {"moderator": True}
        r = e["client"].post(
            f"/api/chat/moderation/sanctions/{e['global_mute']}/lift", json={"reason": "fine"}, headers=h(MOD)
        )
        assert r.status_code == 200


class TestABannedOwnerCannotAppoint:
    def test_the_store_refuses_a_globally_banned_owner(self, env):
        from api.community_store import Caller, Refused

        c, store = env["client"], env["store"]
        grant(c, MOD)
        rid = c.post("/api/chat/rooms", json={"name": "desk", "type": "private"}, headers=h(ALICE)).json()["id"]
        c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": BOB}, headers=h(ALICE))
        c.post(f"/api/chat/rooms/{rid}/join", headers=h(BOB))
        assert _sanction(c, MOD, ALICE).status_code == 200
        with pytest.raises(Refused):
            store.set_room_moderator(Caller(ALICE, "trader", ALICE), rid, BOB, True, "sock puppet")
        assert _member_role(store, rid, BOB) == "member"
