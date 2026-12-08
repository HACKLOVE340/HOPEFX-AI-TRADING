# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The community store's rules, called directly (no HTTP): membership, room
moderators, input bounds, paging and the moderation log's scope.

The router tests (`test_community_foundation.py`) prove the routes; these pin
the store's own refusals so a second caller of the store gets the same rules.
"""

from __future__ import annotations

import pytest

from api.community_store import Caller, CommunityStore, Refused, burst_limit, rate_limit, tenant_id
from tests.unit._community import make_store

pytestmark = pytest.mark.unit

A = Caller("a-1", "trader", "alice")
B = Caller("b-2", "trader", "bob")
C = Caller("c-3", "trader", "carol")
ADMIN = Caller("root-1", "admin", "root")
SUPER = Caller("boss-1", "superadmin", "boss")


@pytest.fixture
def store() -> CommunityStore:
    s, _ = make_store()
    s.seed_defaults()
    s.seed_defaults()  # idempotent
    # Owner decision 2026-12-07: the admin account below moderates and reads
    # support only because a superadmin granted it both, never by its role.
    s.set_grant(SUPER, ADMIN.sub, "moderator", True, "staff rota")
    s.set_grant(SUPER, ADMIN.sub, "support", True, "staff rota")
    return s


def _refused(fn, *args, status: int, **kw) -> Refused:
    with pytest.raises(Refused) as exc:
        fn(*args, **kw)
    assert exc.value.status == status, exc.value.message
    return exc.value


def _room_with(store, *members) -> str:
    rid = store.create_room(A, name="desk", description="", kind="private")["id"]
    for m in members:
        store.invite(A, rid, m.sub)
        store.join(m, rid)
    return rid


class TestMembership:
    def test_join_leave_and_rejoin_a_public_room(self, store):
        assert store.join(B, "general")["state"] == "active"
        assert store.leave(B, "general")["state"] == "left"
        _refused(store.leave, B, "general", status=404)
        assert store.join(B, "general")["state"] == "active"

    def test_the_owner_cannot_leave_and_support_cannot_be_joined(self, store):
        rid = _room_with(store)
        _refused(store.leave, A, rid, status=409)
        _refused(store.join, B, "support", status=404)
        _refused(store.join, B, "no-such-room", status=404)

    def test_invite_rules(self, store):
        rid = _room_with(store, B)
        _refused(store.invite, A, rid, A.sub, status=409)
        _refused(store.invite, B, rid, C.sub, status=403)
        _refused(store.invite, A, "general", C.sub, status=404)
        assert store.invite(A, rid, B.sub)["state"] == "active"
        assert {m["user_id"] for m in store.members(rid)} == {A.sub, B.sub}

    def test_remove_member_and_owner_protection(self, store):
        rid = _room_with(store, B, C)
        _refused(store.remove_member, A, rid, A.sub, "self removal", status=403)
        _refused(store.remove_member, B, rid, C.sub, "not mine", status=403)
        _refused(store.remove_member, A, rid, "ghost", "not here", status=404)
        _refused(store.remove_member, A, "nope", C.sub, "missing", status=404)
        assert store.remove_member(A, rid, C.sub, "left the desk")["state"] == "removed"
        assert store.resolve(C, rid) is None
        _refused(store.remove_member, ADMIN, rid, A.sub, "owner", status=409)
        _refused(store.join, C, rid, status=404)

    def test_room_moderators_are_appointed_by_the_owner(self, store):
        rid = _room_with(store, B, C)
        _refused(store.set_room_moderator, B, rid, C.sub, True, "promote", status=403)
        _refused(store.set_room_moderator, A, rid, A.sub, True, "promote", status=403)
        _refused(store.set_room_moderator, A, rid, "ghost", True, "promote", status=404)
        _refused(store.set_room_moderator, A, "nope", B.sub, True, "promote", status=404)
        # A platform moderator is not the room's owner: appointing is the owner's alone
        # (independent review of PR #438; this was 409, reaching the owner check).
        _refused(store.set_room_moderator, ADMIN, rid, A.sub, True, "promote", status=403)
        assert store.set_room_moderator(A, rid, B.sub, True, "trusted")["role"] == "moderator"
        assert store.is_moderator_anywhere(B)
        # A room moderator sanctions in their room and reads only that room's log.
        store.sanction(B, kind="mute", target=C.sub, target_role="trader", room_id=rid, minutes=10, reason="spam")
        assert [s["target_id"] for s in store.sanctions(B)] == [C.sub]
        assert all(a["room_id"] == rid for a in store.actions(B))
        _refused(
            store.sanction,
            B,
            kind="mute",
            target=C.sub,
            target_role="trader",
            room_id="general",
            minutes=1,
            reason="x" * 5,
            status=403,
        )
        assert store.set_room_moderator(A, rid, B.sub, False, "stepping down")["role"] == "member"
        assert not store.is_moderator_anywhere(B)

    def test_platform_moderator_grant_and_revoke(self, store):
        _refused(store.set_platform_moderator, SUPER, B.sub, False, "never was", status=404)
        _refused(store.set_platform_moderator, ADMIN, B.sub, True, "not a granter", status=403)
        _refused(store.set_grant, SUPER, B.sub, "owner", True, "no such kind", status=422)
        store.set_platform_moderator(SUPER, B.sub, True, "trusted member")
        store.set_platform_moderator(SUPER, B.sub, True, "regranted again")
        assert store.is_moderator_anywhere(B)
        store.set_platform_moderator(SUPER, B.sub, False, "stepped down")
        assert not store.is_moderator_anywhere(B)
        _refused(store.reports, B, status=403)
        _refused(store.sanctions, B, status=403)
        _refused(store.actions, B, status=403)


class TestBounds:
    def test_room_name_description_and_slow_mode(self, store):
        _refused(store.create_room, A, name=" ", description="", kind="public", status=422)
        _refused(store.create_room, A, name="x" * 81, description="", kind="public", status=422)
        _refused(store.create_room, A, name="ok", description="d" * 501, kind="public", status=422)
        _refused(store.set_slow_mode, ADMIN, "general", 3601, "too slow", status=422)
        _refused(store.set_slow_mode, ADMIN, "nope", 10, "missing", status=404)
        _refused(store.set_slow_mode, ADMIN, "general", 10, "", status=422)

    def test_sanction_and_report_inputs(self, store):
        _refused(
            store.sanction,
            ADMIN,
            kind="kick",
            target=B.sub,
            target_role="trader",
            room_id=None,
            minutes=None,
            reason="abc",
            status=422,
        )
        _refused(
            store.sanction,
            ADMIN,
            kind="ban",
            target=B.sub,
            target_role="trader",
            room_id=None,
            minutes=0,
            reason="abc",
            status=422,
        )
        _refused(
            store.sanction,
            A,
            kind="ban",
            target=B.sub,
            target_role="trader",
            room_id=None,
            minutes=None,
            reason="abc",
            status=403,
        )
        _refused(
            store.sanction,
            ADMIN,
            kind="ban",
            target=B.sub,
            target_role="trader",
            room_id="nope",
            minutes=None,
            reason="abc",
            status=403,
        )
        _refused(store.lift, ADMIN, "no-such-sanction", "abc", status=404)
        mid = store.post(A, "general", "hello")["id"]
        _refused(store.report, B, "general", "missing", "spam", None, status=404)
        rep = store.report(B, "general", mid, "spam", "n" * 900)
        assert len(rep["note"]) == 500
        _refused(store.resolve_report, ADMIN, rep["id"], "explode", "abc", status=422)
        _refused(store.resolve_report, ADMIN, "missing", "dismiss", "abc", status=404)
        _refused(store.resolve_report, C, rep["id"], "dismiss", "abc", status=404)
        assert store.resolve_report(ADMIN, rep["id"], "dismiss", "not spam")["state"] == "dismissed"
        _refused(store.resolve_report, ADMIN, rep["id"], "dismiss", "again", status=409)
        assert [r["id"] for r in store.reports(ADMIN, "dismissed")] == [rep["id"]]

    def test_search_bounds_and_room_filter(self, store):
        _refused(store.search, A, "x", status=422)
        store.post(A, "general", "needle here")
        store.post(A, "signals", "needle there")
        assert [m["room_id"] for m in store.search(B, "needle", room_id="signals")] == ["signals"]

    def test_env_knobs_fall_back_on_garbage(self, monkeypatch):
        monkeypatch.setenv("COMMUNITY_BURST_MESSAGES", "lots")
        monkeypatch.setenv("COMMUNITY_RATE_WINDOW_S", "-4")
        monkeypatch.setenv("COMMUNITY_TENANT_ID", "  ")
        assert burst_limit()[0] == 5
        assert rate_limit()[1] == 60
        assert tenant_id() == "default"


class TestMessages:
    def test_posting_to_a_missing_room_and_reading_one_message(self, store):
        _refused(store.post, A, "nope", "hi", status=404)
        mid = store.post(A, "general", "one")["id"]
        assert store.message("general", mid)["content"] == "one"
        _refused(store.message, "general", "missing", status=404)
        _refused(store.message, "signals", mid, status=404)

    def test_delete_own_twice_and_missing(self, store):
        mid = store.post(A, "general", "mine")["id"]
        assert store.delete(A, "general", mid, None)["deleted"]
        assert store.delete(A, "general", mid, None)["deleted"]
        _refused(store.delete, A, "general", "missing", None, status=404)
        _refused(store.delete, A, "nope", mid, None, status=404)

    def test_reactions_add_remove_and_on_a_tombstone(self, store):
        mid = store.post(A, "general", "react")["id"]
        assert store.react(B, "general", mid, "\U0001f525", True)["count"] == 1
        assert store.react(B, "general", mid, "\U0001f525", True)["count"] == 1
        assert store.react(B, "general", mid, "\U0001f525", False)["count"] == 0
        assert store.react(B, "general", mid, "\U0001f525", False)["count"] == 0
        store.delete(A, "general", mid, None)
        _refused(store.react, B, "general", mid, "\U0001f525", True, status=404)

    def test_dm_paging_and_mute(self, store):
        ids = [store.send_dm(A, B.sub, f"dm{i}")["id"] for i in range(3)]
        page = store.dms(B, A.sub, limit=2)
        assert [m["id"] for m in page["messages"]] == ids[1:] and page["has_more"]
        older = store.dms(B, A.sub, limit=2, before=page["next_before"])
        assert [m["id"] for m in older["messages"]] == ids[:1] and not older["has_more"]
        _refused(store.dms, B, A.sub, before="missing", status=422)
        _refused(store.send_dm, A, A.sub, "me", status=422)
        store.sanction(
            ADMIN, kind="mute", target=A.sub, target_role="trader", room_id=None, minutes=None, reason="global mute"
        )
        _refused(store.send_dm, A, B.sub, "muted", status=403)

    def test_mark_read_and_staff_listing(self, store):
        store.mark_read(B, "general")
        store.mark_read(B, "general")
        store.mark_read(B, "nope")
        support = store.resolve(A, "support")[0]["id"]
        store.post(A, support, "help")
        staff_rooms = {r["type"] for r in store.list_rooms(ADMIN)}
        assert "support" in staff_rooms
        assert all(r["id"] != "support" for r in store.list_rooms(ADMIN)), "staff get the queue, not a placeholder"

    def test_mentions_are_deduplicated_and_capped(self):
        text = "@Bob @bob @carol. " + " ".join(f"@user{i}" for i in range(20))
        handles = CommunityStore.mentioned_handles(text)
        assert handles[:2] == ["Bob", "carol"] and len(handles) == 10
        assert CommunityStore.mentioned_handles("mail me at a@b.com") == []
