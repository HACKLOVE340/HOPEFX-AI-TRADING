# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A pending invite appears in the invitee's room list (Codex review of PR #438).

``invite`` stores the membership as ``invited``, but ``list_rooms`` listed only
active memberships, so the invitee had no room entry to accept from (comments
4826819769 and 4826819822). The room is now listed to the invitee with
``"invited": true``; it still reads nothing until ``/join``, and a ban hides it
as it hides any other room. The page side is
``frontend/src/test/community_pending_invites_and_room_switches.test.tsx``.

The first test failed on 84f20b565 (the room was not listed); the others are
guards that passed there too: joining, reading, someone not invited, bans.
"""

from __future__ import annotations

import pytest

from tests.unit import _community as K
from tests.unit._community import ALICE, BOB, CAROL, MOD, grant, h

pytestmark = pytest.mark.unit


@pytest.fixture
def c(monkeypatch):
    K.install(monkeypatch)
    return K.client()


def _invited_room(c):
    rid = c.post("/api/chat/rooms", json={"name": "desk", "type": "private"}, headers=h(ALICE)).json()["id"]
    assert c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": BOB}, headers=h(ALICE)).status_code == 200
    return rid


def _listed(c, who):
    return {r["id"]: r for r in c.get("/api/chat/rooms", headers=h(who)).json()["rooms"]}


def test_the_invitee_sees_the_pending_room_marked_invited(c):
    from api import community_chat

    rid = _invited_room(c)
    room = _listed(c, BOB)[rid]
    assert room["invited"] is True and room["name"] == "desk"
    # the marker reflects the stored membership: invited, not yet active
    states = {m["user_id"]: m["state"] for m in community_chat._store().members(rid)}
    assert states[BOB] == "invited" and states[ALICE] == "active"


def test_joining_clears_the_marker(c):
    rid = _invited_room(c)
    assert c.post(f"/api/chat/rooms/{rid}/join", headers=h(BOB)).status_code == 200
    assert _listed(c, BOB)[rid].get("invited") is not True


def test_a_pending_invite_still_reads_nothing(c):
    rid = _invited_room(c)
    assert c.get(f"/api/chat/rooms/{rid}/messages", headers=h(BOB)).status_code == 404


def test_someone_not_invited_does_not_see_it(c):
    rid = _invited_room(c)
    assert rid not in _listed(c, CAROL)


@pytest.mark.parametrize("scoped", [True, False])
def test_a_banned_invitee_does_not_see_it(c, scoped):
    rid = _invited_room(c)
    grant(c, MOD)
    body = {"kind": "ban", "target_user_id": BOB, "reason": "abuse"}
    if scoped:
        body["room_id"] = rid
    assert c.post("/api/chat/moderation/sanctions", json=body, headers=h(MOD)).status_code == 200
    assert rid not in _listed(c, BOB)
