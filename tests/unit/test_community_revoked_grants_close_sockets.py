# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Revoking a community grant closes the sockets it was keeping open.

A socket is authorised once, when it subscribes, and frames are delivered to
it later without a new check. Revoking a support or moderator grant therefore
left the former staff member reading private customer support rooms (or
private rooms they had not joined) until they disconnected (Codex review of
PR #438, comment 4826819711).

A revoke now re-checks every socket the revoked user holds, on every worker,
and closes exactly those the user can no longer reach. Their own support room,
public rooms and private rooms they belong to stay open, because those were
never the grant's to give.

Every test below failed on 84f20b565, where the revoke routes evicted nothing.
"""

from __future__ import annotations

import asyncio
import json

import pytest

from tests.unit import _community as K
from tests.unit._community import ADMIN, ALICE, BOB, SUPER, grant, h

pytestmark = pytest.mark.unit


class _Sock:
    def __init__(self):
        self.closed: int | None = None
        self.frames: list[dict] = []

    async def send_json(self, frame):
        self.frames.append(frame)

    async def close(self, code=1000):
        self.closed = code


@pytest.fixture
def env(monkeypatch):
    from api import community_chat as cc

    K.install(monkeypatch)
    published: list[dict] = []
    monkeypatch.setattr(cc, "_publish", lambda envelope: published.append(envelope) or True)
    yield {"client": K.client(), "published": published}
    cc._CHAT_CONNECTIONS.clear()
    cc._SOCKET_OWNER.clear()


def _hold(room_id: str, owner: str) -> _Sock:
    from api import community_chat as cc

    sock = _Sock()
    cc._CHAT_CONNECTIONS.setdefault(room_id, []).append(sock)
    cc._SOCKET_OWNER[sock] = owner
    return sock


def _support_id(owner: str) -> str:
    from api import community_chat as cc

    return cc.CommunityStore.support_room_id(owner)


def _revoke(c, who: str, kind: str, by: str = SUPER):
    path = "moderators" if kind == "moderator" else "support-staff"
    return c.post(f"/api/chat/moderation/{path}/{who}/revoke", json={"reason": f"revoking {kind}"}, headers=h(by))


class TestSupportRevoke:
    def test_the_staff_socket_in_a_customer_support_room_is_closed(self, env):
        from api import community_chat as cc

        c = env["client"]
        grant(c, ADMIN, "support")
        customer = c.get("/api/chat/rooms/support", headers=h(ALICE)).json()["id"]
        staff_sock = _hold(customer, ADMIN)
        assert _revoke(c, ADMIN, "support").status_code == 200
        assert staff_sock.closed == cc.WS_EVICTED
        assert staff_sock not in cc._CHAT_CONNECTIONS[customer]
        assert {"type": "evicted", "room_id": customer} in staff_sock.frames

    def test_their_own_support_and_public_sockets_stay_open(self, env):
        c = env["client"]
        grant(c, ADMIN, "support")
        own_id = c.get("/api/chat/rooms/support", headers=h(ADMIN)).json()["id"]
        assert own_id == _support_id(ADMIN)
        own = _hold(own_id, ADMIN)
        public = _hold("general", ADMIN)
        assert _revoke(c, ADMIN, "support").status_code == 200
        assert own.closed is None and public.closed is None

    def test_another_users_socket_in_the_same_room_is_untouched(self, env):
        c = env["client"]
        grant(c, ADMIN, "support")
        customer = c.get("/api/chat/rooms/support", headers=h(ALICE)).json()["id"]
        alice = _hold(customer, ALICE)
        _hold(customer, ADMIN)
        assert _revoke(c, ADMIN, "support").status_code == 200
        assert alice.closed is None


class TestModeratorRevoke:
    def test_a_socket_in_a_private_room_they_never_joined_is_closed(self, env):
        from api import community_chat as cc

        c = env["client"]
        grant(c, ADMIN, "moderator")
        rid = c.post("/api/chat/rooms", json={"name": "desk", "type": "private"}, headers=h(ALICE)).json()["id"]
        watching = _hold(rid, ADMIN)
        assert _revoke(c, ADMIN, "moderator").status_code == 200
        assert watching.closed == cc.WS_EVICTED

    def test_a_private_room_they_belong_to_stays_open(self, env):
        c = env["client"]
        grant(c, ADMIN, "moderator")
        rid = c.post("/api/chat/rooms", json={"name": "desk", "type": "private"}, headers=h(ALICE)).json()["id"]
        assert c.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": ADMIN}, headers=h(ALICE)).status_code == 200
        assert c.post(f"/api/chat/rooms/{rid}/join", headers=h(ADMIN)).status_code == 200
        member = _hold(rid, ADMIN)
        public = _hold("general", ADMIN)
        assert _revoke(c, ADMIN, "moderator").status_code == 200
        assert member.closed is None and public.closed is None


class TestAcrossWorkers:
    def test_the_revoke_is_published_for_the_other_workers(self, env):
        c = env["client"]
        grant(c, ADMIN, "support")
        env["published"].clear()
        assert _revoke(c, ADMIN, "support").status_code == 200
        assert {"kind": "reauthorise", "target": ADMIN} in env["published"]

    def test_a_reauthorise_from_another_worker_closes_the_socket(self, env):
        from api import community_chat as cc

        c = env["client"]
        grant(c, ADMIN, "support")
        customer = c.get("/api/chat/rooms/support", headers=h(ALICE)).json()["id"]
        # The grant is revoked on another worker: this worker only hears the envelope.
        assert _revoke(c, ADMIN, "support").status_code == 200
        late = _hold(customer, ADMIN)
        envelope = {"kind": "reauthorise", "target": ADMIN, "origin": "another-worker"}
        asyncio.run(cc._on_remote(json.dumps(envelope)))
        assert late.closed == cc.WS_EVICTED


class TestFailsClosed:
    def test_a_refused_revoke_closes_nothing(self, env):
        c = env["client"]
        grant(c, ADMIN, "support")
        customer = c.get("/api/chat/rooms/support", headers=h(ALICE)).json()["id"]
        staff_sock = _hold(customer, ADMIN)
        assert _revoke(c, ADMIN, "support", by=BOB).status_code == 403
        assert staff_sock.closed is None

    def test_a_socket_whose_room_cannot_be_checked_is_closed(self, env, monkeypatch):
        from api import community_chat as cc

        c = env["client"]
        grant(c, ADMIN, "support")
        public = _hold("general", ADMIN)

        def boom(*_a, **_k):
            raise RuntimeError("database down")

        monkeypatch.setattr(cc._store(), "resolve", boom)
        asyncio.run(cc._reauthorise_local(ADMIN))
        # Closed, but as a failed CHECK: no evicted frame, so the client reconnects
        # (second independent review of PR #438; was 4403 + "evicted").
        assert public.closed == cc.WS_RECHECK_FAILED
        assert public.frames == []
