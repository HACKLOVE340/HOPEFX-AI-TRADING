# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Owner decisions of 2026-12-07 for community moderation and support.

1. Explicit grant only. An admin or superadmin account is NOT a community
   moderator or support staff by its role. Each right is an explicit, audited
   grant. Bootstrap: only a superadmin may grant or revoke, never to itself, and
   granting gives the granter no power of its own.
2. Only a superadmin can sanction staff. A moderator cannot mute or ban an
   admin or superadmin account; a superadmin who holds the moderator grant for
   that scope can, audited. Self-sanction stays refused.
3. A global ban keeps support open. A globally banned user loses public and
   private rooms and DMs (sending and reading), but can still read and post in
   their OWN support room with support staff.

Every class below failed on the tree before these decisions were implemented,
where admin and superadmin were moderators and support staff by role.
"""

from __future__ import annotations

import asyncio

import pytest

from tests.unit import _community as K
from tests.unit._community import ADMIN, ALICE, BOB, MOD, SUPER, SUPER2, grant, h

pytestmark = pytest.mark.unit


@pytest.fixture
def env(monkeypatch):
    store, directory, sent = K.install(monkeypatch)
    return {"store": store, "users": directory, "sent": sent, "client": K.client()}


def _post(c, sub, room="general", text="hello"):
    return c.post(f"/api/chat/rooms/{room}/messages", json={"content": text}, headers=h(sub))


def _support_room(c, owner=ALICE):
    return c.get("/api/chat/rooms/support", headers=h(owner)).json()["id"]


def _actions(store):
    from database.community_models import CommunityModerationAction

    with store._session_factory() as s:
        return [(r.actor_sub, r.action, r.target_sub) for r in s.query(CommunityModerationAction).all()]


# ── 1. explicit grant only ───────────────────────────────────────────────────


class TestNoPowerByRole:
    """A refused delete answers 404, as for any non-moderator: the message is not disclosed."""

    @pytest.mark.parametrize("staff", [ADMIN, SUPER])
    def test_a_staff_account_cannot_moderate_without_a_grant(self, env, staff):
        c = env["client"]
        mid = _post(c, ALICE, text="ordinary post").json()["id"]
        assert c.delete(f"/api/chat/rooms/general/messages/{mid}?reason=tidy", headers=h(staff)).status_code == 404
        assert c.get("/api/chat/moderation/reports", headers=h(staff)).status_code == 403
        ban = {"kind": "ban", "target_user_id": BOB, "reason": "no grant"}
        assert c.post("/api/chat/moderation/sanctions", json=ban, headers=h(staff)).status_code == 403
        assert c.get("/api/chat/moderation/me", headers=h(staff)).json() == {"moderator": False}

    @pytest.mark.parametrize("staff", [ADMIN, SUPER])
    def test_a_staff_account_cannot_read_a_private_room_without_a_grant(self, env, staff):
        c = env["client"]
        rid = c.post("/api/chat/rooms", json={"name": "desk", "type": "private"}, headers=h(ALICE)).json()["id"]
        assert c.get(f"/api/chat/rooms/{rid}/messages", headers=h(staff)).status_code == 404

    @pytest.mark.parametrize("staff", [ADMIN, SUPER])
    def test_a_staff_account_is_not_support_staff_without_a_grant(self, env, staff):
        c = env["client"]
        assert _post(c, ALICE, room="support", text="account 5150").status_code == 200
        room = _support_room(c)
        assert c.get(f"/api/chat/rooms/{room}/messages", headers=h(staff)).status_code == 404
        assert room not in {r["id"] for r in c.get("/api/chat/rooms", headers=h(staff)).json()["rooms"]}
        hits = c.get("/api/chat/search", params={"q": "5150"}, headers=h(staff)).json()["results"]
        assert hits == []


class TestGrantsAreExplicitAndAudited:
    def test_a_support_grant_opens_support_rooms_and_is_audited(self, env):
        c, store = env["client"], env["store"]
        _post(c, ALICE, room="support", text="account 5150")
        room = _support_room(c)
        grant(c, ADMIN, "support")
        assert "5150" in c.get(f"/api/chat/rooms/{room}/messages", headers=h(ADMIN)).text
        assert (SUPER, "grant_support", ADMIN) in _actions(store)
        r = c.post(f"/api/chat/moderation/support-staff/{ADMIN}/revoke", json={"reason": "rota"}, headers=h(SUPER))
        assert r.status_code == 200, r.text
        assert c.get(f"/api/chat/rooms/{room}/messages", headers=h(ADMIN)).status_code == 404
        assert (SUPER, "revoke_support", ADMIN) in _actions(store)

    def test_a_moderator_grant_does_not_open_support_rooms(self, env):
        c = env["client"]
        _post(c, ALICE, room="support", text="account 5150")
        room = _support_room(c)
        grant(c, MOD)
        assert c.get(f"/api/chat/rooms/{room}/messages", headers=h(MOD)).status_code == 404

    def test_a_support_grant_is_not_a_moderator_grant(self, env):
        c = env["client"]
        grant(c, ADMIN, "support")
        mid = _post(c, ALICE, text="ordinary post").json()["id"]
        assert c.delete(f"/api/chat/rooms/general/messages/{mid}?reason=tidy", headers=h(ADMIN)).status_code == 404

    def test_a_moderator_grant_gives_moderator_power_and_is_audited(self, env):
        c, store = env["client"], env["store"]
        grant(c, ADMIN)
        mid = _post(c, ALICE, text="spam link").json()["id"]
        assert c.delete(f"/api/chat/rooms/general/messages/{mid}?reason=spam", headers=h(ADMIN)).status_code == 200
        assert (SUPER, "grant_moderator", ADMIN) in _actions(store)

    @pytest.mark.parametrize("path", ["moderators", "support-staff"])
    def test_only_a_superadmin_grants(self, env, path):
        c = env["client"]
        r = c.post(f"/api/chat/moderation/{path}/{MOD}", json={"reason": "please"}, headers=h(ADMIN))
        assert r.status_code == 403
        grant(c, ADMIN, "moderator")
        r = c.post(f"/api/chat/moderation/{path}/{MOD}", json={"reason": "please"}, headers=h(ADMIN))
        assert r.status_code == 403, "a granted moderator is still not a granter"

    @pytest.mark.parametrize("path", ["moderators", "support-staff"])
    def test_a_superadmin_cannot_grant_itself(self, env, path):
        c = env["client"]
        r = c.post(f"/api/chat/moderation/{path}/{SUPER}", json={"reason": "myself"}, headers=h(SUPER))
        assert r.status_code == 403

    def test_granting_gives_the_granter_no_power(self, env):
        c = env["client"]
        grant(c, MOD)
        mid = _post(c, ALICE, text="ordinary post").json()["id"]
        assert c.delete(f"/api/chat/rooms/general/messages/{mid}?reason=tidy", headers=h(SUPER)).status_code == 404

    def test_a_superadmin_can_list_grants_to_revoke_them(self, env):
        c = env["client"]
        grant(c, MOD)
        grant(c, ADMIN, "support")
        r = c.get("/api/chat/moderation/grants", headers=h(SUPER))
        assert r.status_code == 200, r.text
        seen = {(g["user_id"], g["kind"]) for g in r.json()["grants"]}
        assert seen == {(MOD, "moderator"), (ADMIN, "support")}
        assert c.get("/api/chat/moderation/grants", headers=h(ADMIN)).status_code == 403


# ── 2. only a superadmin sanctions staff ─────────────────────────────────────


class TestOnlyASuperadminSanctionsStaff:
    @pytest.mark.parametrize("target", [ADMIN, SUPER])
    @pytest.mark.parametrize("kind", ["mute", "ban"])
    def test_a_moderator_cannot_sanction_staff(self, env, target, kind):
        c = env["client"]
        grant(c, MOD)
        for room in (None, "general"):
            body = {"kind": kind, "target_user_id": target, "room_id": room, "reason": "trying"}
            r = c.post("/api/chat/moderation/sanctions", json=body, headers=h(MOD))
            assert r.status_code == 403, r.text
            assert r.json()["detail"] and "superadmin" in r.text.lower()

    def test_an_admin_moderator_cannot_sanction_another_admin(self, env):
        c = env["client"]
        env["users"].entries["admin-0020"] = ("root2", "admin")
        grant(c, ADMIN)
        body = {"kind": "mute", "target_user_id": "admin-0020", "reason": "trying"}
        assert c.post("/api/chat/moderation/sanctions", json=body, headers=h(ADMIN)).status_code == 403

    def test_a_superadmin_moderator_can_sanction_staff_audited(self, env):
        c, store = env["client"], env["store"]
        grant(c, SUPER, by=SUPER2)
        body = {"kind": "mute", "target_user_id": ADMIN, "reason": "cool off"}
        r = c.post("/api/chat/moderation/sanctions", json=body, headers=h(SUPER))
        assert r.status_code == 200, r.text
        assert (SUPER, "mute", ADMIN) in _actions(store)

    def test_a_superadmin_without_the_grant_cannot_sanction_staff(self, env):
        c = env["client"]
        body = {"kind": "mute", "target_user_id": ADMIN, "reason": "cool off"}
        assert c.post("/api/chat/moderation/sanctions", json=body, headers=h(SUPER)).status_code == 403

    def test_self_sanction_is_still_refused(self, env):
        c = env["client"]
        grant(c, SUPER, by=SUPER2)
        body = {"kind": "mute", "target_user_id": SUPER, "reason": "myself"}
        assert c.post("/api/chat/moderation/sanctions", json=body, headers=h(SUPER)).status_code == 403

    def test_the_target_role_is_looked_up_and_fails_closed(self, env):
        c, store = env["client"], env["store"]
        grant(c, MOD)
        ghost = {"kind": "mute", "target_user_id": "ghost-9999", "reason": "who"}
        assert c.post("/api/chat/moderation/sanctions", json=ghost, headers=h(MOD)).status_code == 404
        env["users"].fail = True
        body = {"kind": "mute", "target_user_id": BOB, "reason": "spam"}
        assert c.post("/api/chat/moderation/sanctions", json=body, headers=h(MOD)).status_code == 503
        assert not [a for a in _actions(store) if a[1] == "mute"], "a sanction was written without knowing the target"

    def test_the_store_requires_the_target_role(self, env):
        from api.community_store import Caller

        with pytest.raises(TypeError):
            env["store"].sanction(
                Caller(MOD, "trader", "mia"), kind="mute", target=BOB, room_id=None, minutes=None, reason="spam"
            )


# ── 3. a global ban keeps the user's own support room open ───────────────────


class TestAGlobalBanKeepsSupportOpen:
    def _ban_alice(self, c):
        grant(c, MOD)
        body = {"kind": "ban", "target_user_id": ALICE, "reason": "abuse"}
        assert c.post("/api/chat/moderation/sanctions", json=body, headers=h(MOD)).status_code == 200

    def test_the_banned_user_still_reads_and_posts_in_their_support_room(self, env):
        c = env["client"]
        _post(c, ALICE, room="support", text="before the ban")
        room = _support_room(c)
        self._ban_alice(c)
        assert _post(c, ALICE, room="support", text="why was I banned").status_code == 200
        assert "why was I banned" in c.get("/api/chat/rooms/support/messages", headers=h(ALICE)).text
        listed = c.get("/api/chat/rooms", headers=h(ALICE)).json()["rooms"]
        assert [r["type"] for r in listed] == ["support"]
        grant(c, ADMIN, "support")
        assert "why was I banned" in c.get(f"/api/chat/rooms/{room}/messages", headers=h(ADMIN)).text
        hits = c.get("/api/chat/search", params={"q": "banned"}, headers=h(ALICE)).json()["results"]
        assert [m["content"] for m in hits] == ["why was I banned"]

    def test_the_banned_user_loses_public_rooms_and_dms(self, env):
        c = env["client"]
        c.post(f"/api/chat/dm/{BOB}", json={"content": "earlier"}, headers=h(ALICE))
        self._ban_alice(c)
        assert c.get("/api/chat/rooms/general/messages", headers=h(ALICE)).status_code == 404
        assert _post(c, ALICE, text="still here").status_code == 404
        assert c.post(f"/api/chat/dm/{BOB}", json={"content": "hi"}, headers=h(ALICE)).status_code == 403
        assert c.get(f"/api/chat/dm/{BOB}", headers=h(ALICE)).status_code == 403

    def test_nobody_can_dm_a_banned_user_and_no_text_reaches_them(self, env):
        """A DM stored for the banned user notified them with its first 200 characters."""
        c, sent = env["client"], env["sent"]
        self._ban_alice(c)
        r = c.post(f"/api/chat/dm/{ALICE}", json={"content": "secret via notification"}, headers=h(BOB))
        assert r.status_code == 403, r.text
        assert "banned" not in r.text.lower(), "the refusal must not disclose the sanction"
        assert not [n for n in sent if n[0] == ALICE], "the banned user was notified of a DM"
        from database.community_models import CommunityDirectMessage

        with env["store"]._session_factory() as s:
            assert s.query(CommunityDirectMessage).filter_by(recipient_sub=ALICE).count() == 0

    def test_the_banned_user_still_opens_a_support_socket(self, env):
        c = env["client"]
        self._ban_alice(c)
        with c.websocket_connect("/ws/chat/support", subprotocols=["hopefx.auth.bearer", K.token(ALICE)]) as ws:
            ws.send_json({"type": "ping"})
            assert ws.receive_json() == {"type": "pong"}

    def test_a_global_ban_does_not_evict_the_users_support_socket(self, env):
        from api import community_chat as cc
        from api.community_store import CommunityStore

        class _Sock:
            def __init__(self):
                self.closed = False

            async def send_json(self, _frame):
                return None

            async def close(self, code=1000):
                self.closed = True

        support, general = _Sock(), _Sock()
        support_id = CommunityStore.support_room_id(ALICE)
        cc._CHAT_CONNECTIONS[support_id] = [support]
        cc._CHAT_CONNECTIONS["general"] = [general]
        cc._SOCKET_OWNER[support] = ALICE
        cc._SOCKET_OWNER[general] = ALICE
        asyncio.run(cc._evict_local(ALICE, None))
        assert general.closed and general not in cc._CHAT_CONNECTIONS["general"]
        assert not support.closed and support in cc._CHAT_CONNECTIONS[support_id]

    def test_a_ban_cannot_be_scoped_to_a_support_room(self, env):
        from api.community_store import Caller, Refused

        c, store = env["client"], env["store"]
        _post(c, ALICE, room="support", text="open ticket")
        grant(c, MOD)
        with pytest.raises(Refused) as exc:
            store.sanction(
                Caller(MOD, "trader", "mia"),
                kind="ban",
                target=ALICE,
                target_role="trader",
                room_id=_support_room(c),
                minutes=None,
                reason="from support",
            )
        assert exc.value.status == 422
