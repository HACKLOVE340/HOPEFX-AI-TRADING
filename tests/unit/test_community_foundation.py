# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Community foundation (owner decision 2026-12-07): durable storage, limits,
moderation and privacy for `api/community_chat.py`.

Before this, rooms, messages, reactions and DMs lived in Redis lists capped at
1,000 or in process memory (PAGE_DEFECTS M-05); a message had no length limit
(M-06), anyone could post as fast as they liked, any string was a reaction,
``reply_to`` was dropped, there was no report, mute, ban or audit (M-07), a DM
could go to a user who did not exist or to oneself, ``/api/chat/online``
returned raw user ids (M-08) and the "support" room was one public room shared
by every customer (M-09). Each class below failed on the pre-change router.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from starlette.websockets import WebSocketDisconnect

from tests.unit import _community as K
from tests.unit._community import ADMIN, ALICE, BOB, CAROL, DIRECTORY, MOD, SUPER, h

pytestmark = pytest.mark.unit


@pytest.fixture
def env(monkeypatch):
    store, directory, sent = K.install(monkeypatch)
    return {"store": store, "users": directory, "sent": sent, "client": K.client()}


def _post(c, sub, room="general", text="hello", **extra):
    return c.post(f"/api/chat/rooms/{room}/messages", json={"content": text, **extra}, headers=h(sub))


def _private_room(c, owner=ALICE, name="desk"):
    r = c.post("/api/chat/rooms", json={"name": name, "type": "private"}, headers=h(owner))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _make_moderator(c, who=MOD):
    # Owner decision 2026-12-07: an explicit grant by a superadmin, never a role.
    K.grant(c, who)


# ── 1. durable storage ───────────────────────────────────────────────────────


class TestMessagesAreDurable:
    def test_a_posted_message_is_a_database_row(self, env):
        r = _post(env["client"], ALICE, text="kept")
        assert r.status_code == 200, r.text
        from database.community_models import CommunityMessage

        with env["store"]._session_factory() as s:
            rows = s.query(CommunityMessage).filter_by(public_id=r.json()["id"]).all()
        assert len(rows) == 1 and rows[0].content == "kept"

    def test_history_pages_back_oldest_first_and_loses_nothing(self, env):
        c = env["client"]
        ids = [_post(c, ALICE, text=f"m{i}").json()["id"] for i in range(5)]
        seen: list[str] = []
        before = None
        for _ in range(5):
            params = {"limit": 2, **({"before": before} if before else {})}
            page = c.get("/api/chat/rooms/general/messages", params=params, headers=h(BOB)).json()
            seen = [m["id"] for m in page["messages"]] + seen
            if not page["has_more"]:
                break
            before = page["next_before"]
        assert seen == ids, "paging back must return every message, oldest first"

    def test_a_bad_cursor_is_refused_not_ignored(self, env):
        r = env["client"].get("/api/chat/rooms/general/messages?before=nope", headers=h(BOB))
        assert r.status_code == 422

    def test_another_tenant_cannot_see_the_rows(self, env):
        from api.community_store import Caller, CommunityStore

        _post(env["client"], ALICE, text="tenant-a only")
        other = CommunityStore(env["store"]._session_factory, tenant="other-tenant")
        other.seed_defaults()
        assert other.resolve(Caller(BOB, "trader", "bob"), "general") is not None
        page = other.history("general")
        assert all("tenant-a only" not in m["content"] for m in page["messages"])
        assert other.search(Caller(BOB, "trader", "bob"), "tenant-a") == []

    def test_a_database_outage_is_503_not_a_memory_fallback(self, env, monkeypatch):
        from sqlalchemy.exc import OperationalError

        def down(*_a, **_k):
            raise OperationalError("select", {}, Exception("db down"))

        monkeypatch.setattr(env["store"], "post", down)
        r = _post(env["client"], ALICE)
        assert r.status_code == 503


# ── 2. limits ────────────────────────────────────────────────────────────────


class TestLimits:
    def test_an_overlong_message_is_422_with_the_limit(self, env):
        from api.community_store import MAX_MESSAGE_CHARS

        assert _post(env["client"], ALICE, text="x" * MAX_MESSAGE_CHARS).status_code == 200
        r = _post(env["client"], BOB, text="x" * (MAX_MESSAGE_CHARS + 1))
        assert r.status_code == 422
        assert str(MAX_MESSAGE_CHARS) in r.json()["detail"]

    def test_too_many_attachments_are_refused(self, env):
        r = _post(env["client"], ALICE, attachments=[f"a{i}" for i in range(6)])
        assert r.status_code == 422

    def test_a_burst_is_refused_with_retry_after(self, env, monkeypatch):
        monkeypatch.setenv("COMMUNITY_BURST_MESSAGES", "3")
        c = env["client"]
        assert [_post(c, ALICE, text=f"b{i}").status_code for i in range(3)] == [200, 200, 200]
        r = _post(c, ALICE, text="one too many")
        assert r.status_code == 429
        assert int(r.headers["Retry-After"]) > 0
        assert _post(c, BOB, text="someone else is unaffected").status_code == 200

    def test_dms_count_toward_the_same_flood_limit(self, env, monkeypatch):
        monkeypatch.setenv("COMMUNITY_BURST_MESSAGES", "2")
        c = env["client"]
        assert c.post(f"/api/chat/dm/{BOB}", json={"content": "1"}, headers=h(ALICE)).status_code == 200
        assert _post(c, ALICE, text="2").status_code == 200
        assert c.post(f"/api/chat/dm/{BOB}", json={"content": "3"}, headers=h(ALICE)).status_code == 429

    def test_a_reaction_outside_the_allow_list_is_refused(self, env):
        c = env["client"]
        mid = _post(c, ALICE).json()["id"]
        r = c.post(f"/api/chat/rooms/general/messages/{mid}/reactions", json={"emoji": "<img src=x>"}, headers=h(BOB))
        assert r.status_code == 422
        ok = c.post(f"/api/chat/rooms/general/messages/{mid}/reactions", json={"emoji": "\U0001f44d"}, headers=h(BOB))
        assert ok.status_code == 200 and ok.json()["count"] == 1

    def test_reply_to_is_stored_and_must_be_in_the_same_room(self, env):
        c = env["client"]
        parent = _post(c, ALICE, text="parent").json()["id"]
        child = _post(c, BOB, text="child", reply_to=parent)
        assert child.status_code == 200 and child.json()["reply_to"] == parent
        page = c.get("/api/chat/rooms/general/messages", headers=h(CAROL)).json()["messages"]
        assert next(m for m in page if m["id"] == child.json()["id"])["reply_to"] == parent
        elsewhere = _post(c, ALICE, room="signals", text="other room").json()["id"]
        assert _post(c, BOB, text="x", reply_to=elsewhere).status_code == 422
        assert _post(c, BOB, text="x", reply_to="does-not-exist").status_code == 422


# ── 3. moderation ────────────────────────────────────────────────────────────


class TestModeration:
    def test_moderator_is_an_explicit_role(self, env):
        c = env["client"]
        body = {"kind": "mute", "target_user_id": BOB, "reason": "spamming"}
        assert c.post("/api/chat/moderation/sanctions", json=body, headers=h(MOD)).status_code == 403
        # Only a superadmin grants it (owner decision 2026-12-07).
        r = c.post(f"/api/chat/moderation/moderators/{MOD}", json={"reason": "trusted"}, headers=h(CAROL))
        assert r.status_code == 403
        _make_moderator(c)
        assert c.post("/api/chat/moderation/sanctions", json=body, headers=h(MOD)).status_code == 200

    def test_report_reaches_the_queue_and_resolution_leaves_a_tombstone(self, env):
        c = env["client"]
        _make_moderator(c)
        mid = _post(c, ALICE, text="buy my signals, guaranteed 300%").json()["id"]
        rep = c.post(
            f"/api/chat/rooms/general/messages/{mid}/report", json={"reason": "financial_promotion"}, headers=h(BOB)
        )
        assert rep.status_code == 200, rep.text
        assert c.get("/api/chat/moderation/reports", headers=h(CAROL)).status_code == 403
        queue = c.get("/api/chat/moderation/reports", headers=h(MOD)).json()["reports"]
        assert [q["message_id"] for q in queue] == [mid]
        done = c.post(
            f"/api/chat/moderation/reports/{rep.json()['id']}/resolve",
            json={"action": "delete_message", "reason": "guaranteed-return promotion"},
            headers=h(MOD),
        )
        assert done.status_code == 200, done.text
        hist = c.get("/api/chat/rooms/general/messages", headers=h(CAROL)).json()["messages"]
        tomb = next(m for m in hist if m["id"] == mid)
        assert tomb["deleted"] and tomb["deleted_by_moderator"] and tomb["content"] == ""
        log = c.get("/api/chat/moderation/actions", headers=h(MOD)).json()["actions"]
        entry = next(a for a in log if a["action"] == "delete_message")
        assert entry["actor_id"] == MOD and entry["target_id"] == ALICE
        assert entry["reason"] == "guaranteed-return promotion" and entry["at"]

    def test_reporting_your_own_message_or_twice_is_refused(self, env):
        c = env["client"]
        mid = _post(c, ALICE).json()["id"]
        path = f"/api/chat/rooms/general/messages/{mid}/report"
        assert c.post(path, json={"reason": "spam"}, headers=h(ALICE)).status_code == 409
        assert c.post(path, json={"reason": "spam"}, headers=h(BOB)).status_code == 200
        assert c.post(path, json={"reason": "spam"}, headers=h(BOB)).status_code == 409
        assert c.post(path, json={"reason": "not-a-reason"}, headers=h(CAROL)).status_code == 422

    def test_a_room_mute_expires(self, env):
        c, store = env["client"], env["store"]
        _make_moderator(c)
        body = {"kind": "mute", "target_user_id": BOB, "room_id": "general", "minutes": 5, "reason": "cool off"}
        sid = c.post("/api/chat/moderation/sanctions", json=body, headers=h(MOD)).json()["id"]
        assert _post(c, BOB).status_code == 403
        assert _post(c, BOB, room="signals").status_code == 200, "a room mute is that room only"
        from database.community_models import CommunitySanction

        with store._session_factory() as s:
            row = s.get(CommunitySanction, sid)
            row.expires_at = row.created_at - timedelta(seconds=1)
            s.commit()
        assert _post(c, BOB).status_code == 200

    def test_a_global_ban_hides_every_room_but_support_and_can_be_lifted(self, env):
        c = env["client"]
        _make_moderator(c)
        body = {"kind": "ban", "target_user_id": BOB, "reason": "repeated abuse"}
        sid = c.post("/api/chat/moderation/sanctions", json=body, headers=h(MOD)).json()["id"]
        # Owner decision 2026-12-07: a global ban keeps the user's own support room.
        assert [r["type"] for r in c.get("/api/chat/rooms", headers=h(BOB)).json()["rooms"]] == ["support"]
        assert c.get("/api/chat/rooms/general/messages", headers=h(BOB)).status_code == 404
        assert c.get("/api/chat/search?q=hello", headers=h(BOB)).json()["results"] == []
        lift = c.post(f"/api/chat/moderation/sanctions/{sid}/lift", json={"reason": "appeal upheld"}, headers=h(MOD))
        assert lift.status_code == 200
        assert c.get("/api/chat/rooms/general/messages", headers=h(BOB)).status_code == 200

    def test_slow_mode_spaces_members_but_not_moderators(self, env):
        c = env["client"]
        _make_moderator(c)
        r = c.post("/api/chat/rooms/general/slow-mode", json={"seconds": 60, "reason": "heated"}, headers=h(MOD))
        assert r.status_code == 200 and r.json()["slow_mode_s"] == 60
        # A valid reason, so the answer is the moderator check and not the reason check: with
        # reason "x" this was always the 422 for a too-short reason, and never reached the 403.
        refused = c.post(
            "/api/chat/rooms/general/slow-mode", json={"seconds": 0, "reason": "turn it off"}, headers=h(BOB)
        )
        assert refused.status_code == 403, refused.text
        assert _post(c, BOB, text="first").status_code == 200
        second = _post(c, BOB, text="second")
        assert second.status_code == 429 and int(second.headers["Retry-After"]) > 0
        assert _post(c, MOD, text="mod 1").status_code == 200
        assert _post(c, MOD, text="mod 2").status_code == 200

    def test_a_moderator_delete_needs_a_reason_and_is_audited(self, env):
        c = env["client"]
        _make_moderator(c)
        mid = _post(c, ALICE).json()["id"]
        path = f"/api/chat/rooms/general/messages/{mid}"
        assert c.delete(path, headers=h(MOD)).status_code == 422
        assert c.delete(path + "?reason=off+topic", headers=h(MOD)).status_code == 200
        log = c.get("/api/chat/moderation/actions", headers=h(MOD)).json()["actions"]
        assert any(a["action"] == "delete_message" and a["message_id"] == mid for a in log)

    def test_every_action_is_audited_in_the_same_transaction(self, env, monkeypatch):
        """Injection: make the audit row unwritable; the sanction must not survive alone."""
        from database.community_models import CommunityModerationAction, CommunitySanction

        c, store = env["client"], env["store"]
        _make_moderator(c)
        real = store._audit

        def broken(session, **kw):
            session.add(CommunityModerationAction(tenant_id=store.tenant, actor_sub=None, action="x", reason="r"))

        monkeypatch.setattr(store, "_audit", broken)
        body = {"kind": "ban", "target_user_id": BOB, "reason": "test injection"}
        assert c.post("/api/chat/moderation/sanctions", json=body, headers=h(MOD)).status_code == 503
        with store._session_factory() as s:
            assert s.query(CommunitySanction).count() == 0, "a sanction committed without its audit row"
        monkeypatch.setattr(store, "_audit", real)
        assert c.post("/api/chat/moderation/sanctions", json=body, headers=h(MOD)).status_code == 200

    def test_nobody_moderates_themselves(self, env):
        from api.community_store import Caller

        c, store = env["client"], env["store"]
        _make_moderator(c)
        self_ban = {"kind": "mute", "target_user_id": MOD, "reason": "self"}
        assert c.post("/api/chat/moderation/sanctions", json=self_ban, headers=h(MOD)).status_code == 403
        # A report about a moderator's own message is not theirs to resolve.
        mid = store.post(Caller(MOD, "trader", "mia"), "signals", "my post")["id"]
        rep = c.post(f"/api/chat/rooms/signals/messages/{mid}/report", json={"reason": "spam"}, headers=h(BOB))
        res = c.post(
            f"/api/chat/moderation/reports/{rep.json()['id']}/resolve",
            json={"action": "dismiss", "reason": "fine"},
            headers=h(MOD),
        )
        assert res.status_code == 403
        # A sanction ON a moderator cannot be lifted by that moderator.
        _make_moderator(c, ADMIN)
        other = store.sanction(
            Caller(ADMIN, "admin", "root"),
            kind="mute",
            target=MOD,
            target_role="trader",
            room_id=None,
            minutes=None,
            reason="cool off",
        )
        lift = c.post(f"/api/chat/moderation/sanctions/{other['id']}/lift", json={"reason": "mine"}, headers=h(MOD))
        assert lift.status_code == 403
        # Nor can a superadmin grant or revoke its own moderator status.
        assert (
            c.post(
                f"/api/chat/moderation/moderators/{SUPER}", json={"reason": "granting myself"}, headers=h(SUPER)
            ).status_code
            == 403
        )


# ── 4. privacy ───────────────────────────────────────────────────────────────


class TestPrivacy:
    def test_a_dm_to_nobody_or_to_yourself_is_refused(self, env):
        c = env["client"]
        assert c.post("/api/chat/dm/ghost-9999", json={"content": "hi"}, headers=h(ALICE)).status_code == 404
        assert c.post(f"/api/chat/dm/{ALICE}", json={"content": "hi"}, headers=h(ALICE)).status_code == 422
        env["users"].fail = True
        assert c.post(f"/api/chat/dm/{BOB}", json={"content": "hi"}, headers=h(ALICE)).status_code == 503

    def test_the_dm_pair_cannot_collide(self, env):
        """Joined-string keys made ("a_b","c") and ("a","b_c") one conversation."""
        from api.community_store import Caller

        store = env["store"]
        store.send_dm(Caller("a_b", None, "x"), "c", "first pair")
        page = store.dms(Caller("a", None, "y"), "b_c")
        assert page["messages"] == []

    def test_online_returns_display_names_never_ids(self, env):
        c = env["client"]
        for sub in (ALICE, BOB, "unknown-sub-77"):
            r = c.get("/api/chat/online", headers=h(sub))
            assert r.status_code == 200
        body = r.json()
        names = {u["username"] for u in body["online_users"]}
        assert names == {"alice", "bob"}
        ids = set(DIRECTORY) | {"unknown-sub-77"}
        assert not any(sub in r.text for sub in ids), "a raw user id was returned"

    def test_support_is_one_room_per_customer(self, env):
        c = env["client"]
        assert _post(c, ALICE, room="support", text="my account number is 4411").status_code == 200
        bob_view = c.get("/api/chat/rooms/support/messages", headers=h(BOB))
        assert bob_view.status_code == 200 and "4411" not in bob_view.text
        alice_room = c.get("/api/chat/rooms/support", headers=h(ALICE)).json()["id"]
        assert alice_room != "support"
        assert c.get(f"/api/chat/rooms/{alice_room}/messages", headers=h(BOB)).status_code == 404
        K.grant(c, ADMIN, "support")  # support staff by explicit grant only (2026-12-07)
        staff = c.get(f"/api/chat/rooms/{alice_room}/messages", headers=h(ADMIN))
        assert staff.status_code == 200 and "4411" in staff.text
        assert alice_room in {r["id"] for r in c.get("/api/chat/rooms", headers=h(ADMIN)).json()["rooms"]}
        assert alice_room not in {r["id"] for r in c.get("/api/chat/rooms", headers=h(BOB)).json()["rooms"]}

    def test_a_support_socket_is_keyed_on_the_callers_own_room(self, env):
        from api import community_chat as cc

        c = env["client"]
        _post(c, ALICE, room="support", text="open my ticket")
        alice_room = c.get("/api/chat/rooms/support", headers=h(ALICE)).json()["id"]
        with c.websocket_connect("/ws/chat/support", subprotocols=["hopefx.auth.bearer", K.token(BOB)]) as ws:
            ws.send_json({"type": "ping"})
            assert ws.receive_json() == {"type": "pong"}
            assert not cc._CHAT_CONNECTIONS.get(alice_room), "Bob was registered for Alice's support room"

    def test_a_private_room_needs_an_invitation_and_a_join(self, env):
        c, sent = env["client"], env["sent"]
        rid = _private_room(c)
        _post(c, ALICE, room=rid, text="desk secret")
        assert c.post(f"/api/chat/rooms/{rid}/join", headers=h(CAROL)).status_code == 404
        assert c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": CAROL}, headers=h(BOB)).status_code == 404
        inv = c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": CAROL}, headers=h(ALICE))
        assert inv.status_code == 200 and inv.json()["state"] == "invited"
        assert any(n[0] == CAROL and n[1] == "community_invite" for n in sent)
        assert c.get(f"/api/chat/rooms/{rid}/messages", headers=h(CAROL)).status_code == 404, "invited is not joined"
        assert c.post(f"/api/chat/rooms/{rid}/join", headers=h(CAROL)).status_code == 200
        assert "desk secret" in c.get(f"/api/chat/rooms/{rid}/messages", headers=h(CAROL)).text
        assert c.get(f"/api/chat/rooms/{rid}/messages", headers=h(BOB)).status_code == 404
        assert c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": "ghost"}, headers=h(ALICE)).status_code == 404

    def test_a_moderator_reading_a_private_room_does_not_become_a_member(self, env):
        c = env["client"]
        rid = _private_room(c)
        _make_moderator(c, ADMIN)
        assert c.post(f"/api/chat/rooms/{rid}/read", headers=h(ADMIN)).status_code == 200
        assert rid not in {r["id"] for r in c.get("/api/chat/rooms", headers=h(ADMIN)).json()["rooms"]}
        members = c.get(f"/api/chat/rooms/{rid}/members", headers=h(ALICE)).json()["members"]
        assert [m["user_id"] for m in members] == [ALICE]


# ── 5. search and mentions ───────────────────────────────────────────────────


class TestSearchAndMentions:
    def test_search_returns_only_rooms_the_caller_can_read(self, env):
        c = env["client"]
        rid = _private_room(c)
        _post(c, ALICE, room=rid, text="zebra private")
        _post(c, ALICE, text="zebra public")
        _post(c, ALICE, room="support", text="zebra support")
        bob = c.get("/api/chat/search?q=zebra", headers=h(BOB)).json()["results"]
        assert [m["content"] for m in bob] == ["zebra public"]
        alice = {m["content"] for m in c.get("/api/chat/search?q=zebra", headers=h(ALICE)).json()["results"]}
        assert alice == {"zebra private", "zebra public", "zebra support"}
        assert c.get(f"/api/chat/search?q=zebra&room_id={rid}", headers=h(BOB)).status_code == 404

    def test_search_treats_wildcards_as_text(self, env):
        c = env["client"]
        _post(c, ALICE, text="plain words")
        assert c.get("/api/chat/search?q=%25%25", headers=h(BOB)).json()["results"] == []

    def test_a_mention_notifies_only_a_reader(self, env):
        c, sent = env["client"], env["sent"]
        _post(c, ALICE, text="@bob have you seen this?")
        assert any(n[0] == BOB and n[1] == "community_mention" for n in sent)
        rid = _private_room(c)
        sent.clear()
        _post(c, ALICE, room=rid, text="@carol is not here")
        assert not any(n[0] == CAROL for n in sent), "a mention leaked a private room to a non-member"

    def test_a_dm_notifies_its_recipient(self, env):
        c, sent = env["client"], env["sent"]
        assert c.post(f"/api/chat/dm/{BOB}", json={"content": "ping"}, headers=h(ALICE)).status_code == 200
        assert any(n[0] == BOB and n[1] == "community_dm" for n in sent)


# ── 6. frames and fan-out ────────────────────────────────────────────────────

#: PR #423 pinned ChatPage to the nested {"type":"message","message":{...}} frame.
MESSAGE_KEYS = {
    "id",
    "room_id",
    "user_id",
    "username",
    "content",
    "attachments",
    "reply_to",
    "created_at",
    "edited",
    "deleted",
    "deleted_by_moderator",
    "reactions",
}


class TestFrames:
    def test_message_and_tombstone_frames(self, monkeypatch):
        from fastapi.testclient import TestClient

        from api.community_chat import router, ws_router
        from fastapi import FastAPI

        K.install(monkeypatch)
        app = FastAPI()
        app.include_router(router)
        app.include_router(ws_router)
        with TestClient(app) as tc:
            with tc.websocket_connect("/ws/chat/general", subprotocols=["hopefx.auth.bearer", K.token(BOB)]) as ws:
                sent = _post(tc, ALICE, text="framed")
                frame = ws.receive_json()
                assert frame["type"] == "message" and set(frame["message"]) == MESSAGE_KEYS
                assert frame["message"]["id"] == sent.json()["id"]
                tc.delete(f"/api/chat/rooms/general/messages/{sent.json()['id']}", headers=h(ALICE))
                tomb = ws.receive_json()
                assert tomb["type"] == "message_deleted" and tomb["message"]["deleted"] is True
                assert tomb["message"]["content"] == ""

    def test_a_ban_closes_the_banned_users_socket(self, monkeypatch):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from api.community_chat import WS_EVICTED, router, ws_router

        K.install(monkeypatch)
        app = FastAPI()
        app.include_router(router)
        app.include_router(ws_router)
        with TestClient(app) as tc:
            K.grant(tc, ADMIN)
            with pytest.raises(WebSocketDisconnect) as exc:
                with tc.websocket_connect("/ws/chat/general", subprotocols=["hopefx.auth.bearer", K.token(BOB)]) as ws:
                    body = {"kind": "ban", "target_user_id": BOB, "room_id": "general", "reason": "abuse"}
                    assert tc.post("/api/chat/moderation/sanctions", json=body, headers=h(ADMIN)).status_code == 200
                    assert ws.receive_json()["type"] == "evicted"
                    ws.receive_json()
            assert exc.value.code == WS_EVICTED

    def test_fanout_delivers_once_per_worker(self, monkeypatch):
        """The producer delivers locally and publishes; it ignores its own echo,
        and another worker's frame is delivered. Measured with a fake Redis — no
        two real processes against a real Redis were run here."""
        import asyncio
        import json

        from api import community_chat as cc

        K.install(monkeypatch)
        published: list[str] = []

        class FakeRedis:
            def publish(self, channel, data):
                assert channel == cc._FANOUT_CHANNEL
                published.append(data)

        monkeypatch.setattr(cc, "_redis", lambda: FakeRedis())
        got: list[dict] = []

        class Sock:
            async def send_json(self, frame):
                got.append(frame)

        sock = Sock()
        cc._CHAT_CONNECTIONS["general"] = [sock]

        async def run():
            await cc._fanout("general", {"type": "message", "message": {"id": "1"}})
            await cc._on_remote(published[0])  # our own echo
            other = json.loads(published[0]) | {"origin": "another-worker"}
            other["frame"] = {"type": "message", "message": {"id": "2"}}
            await cc._on_remote(json.dumps(other))

        asyncio.run(run())
        cc._CHAT_CONNECTIONS.clear()
        assert len(published) == 1
        assert [f["message"]["id"] for f in got] == ["1", "2"]

    def test_status_states_the_fanout_scope(self, env):
        body = env["client"].get("/api/chat/community/status", headers=h(ALICE)).json()
        assert body["storage"] == "database" and body["fanout"] == "this_process_only"
