# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Community chat, second pass (review of 4ee06df98): three privacy holes and the
cross-worker fan-out (the real-Redis run is in
`test_community_fanout_through_real_redis.py`).

* A community moderator who is not support staff read support conversations
  through the report queue (`reports` / `resolve_report` never went through
  `_room_for`).
* A globally banned user could still send DMs (`send_dm` checked mute only).
* Leaving a private room left the leaver's open socket receiving its frames.
* The fan-out subscriber had never executed and had no reconnect: one Redis drop
  ended cross-worker delivery and ban eviction for the life of the process.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.unit import _community as K
from tests.unit._community import ADMIN, ALICE, BOB, CAROL, MOD, SUPER2, h

pytestmark = pytest.mark.unit
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def env(monkeypatch):
    store, directory, sent = K.install(monkeypatch)
    return {"store": store, "client": K.client(), "sent": sent}


def _grant(c, who=MOD, kind="moderator"):
    # Owner decision 2026-12-07: every right is an explicit grant by a superadmin.
    K.grant(c, who, kind)


class TestSupportStaysWithSupport:
    def test_a_community_moderator_cannot_read_support_through_the_queue(self, env):
        c = env["client"]
        _grant(c)
        _grant(c, ADMIN, "support")
        sent = c.post("/api/chat/rooms/support/messages", json={"content": "my card ends 4242"}, headers=h(ALICE))
        assert sent.status_code == 200
        # Support staff file the report (only they and Alice can reach the room).
        alice_room = c.get("/api/chat/rooms/support", headers=h(ALICE)).json()["id"]
        rep = c.post(
            f"/api/chat/rooms/{alice_room}/messages/{sent.json()['id']}/report",
            json={"reason": "spam"},
            headers=h(ADMIN),
        )
        assert rep.status_code == 200, rep.text
        queue = c.get("/api/chat/moderation/reports", headers=h(MOD))
        assert queue.status_code == 200 and "4242" not in queue.text and queue.json()["reports"] == []
        res = c.post(
            f"/api/chat/moderation/reports/{rep.json()['id']}/resolve",
            json={"action": "dismiss", "reason": "looking anyway"},
            headers=h(MOD),
        )
        assert res.status_code == 404 and "4242" not in res.text
        # Positive control: someone holding both grants sees it in the queue.
        _grant(c, SUPER2)
        _grant(c, SUPER2, "support")
        assert "4242" in c.get("/api/chat/moderation/reports", headers=h(SUPER2)).text


class TestABanReachesDMs:
    def test_a_globally_banned_user_cannot_dm(self, env):
        c = env["client"]
        _grant(c, ADMIN)
        body = {"kind": "ban", "target_user_id": BOB, "reason": "abuse"}
        assert c.post("/api/chat/moderation/sanctions", json=body, headers=h(ADMIN)).status_code == 200
        r = c.post(f"/api/chat/dm/{ALICE}", json={"content": "still here"}, headers=h(BOB))
        assert r.status_code == 403


class TestLeavingStopsTheFrames:
    def test_leaving_a_private_room_closes_the_leavers_socket(self, monkeypatch):
        from api.community_chat import WS_EVICTED, router, ws_router

        K.install(monkeypatch)
        app = FastAPI()
        app.include_router(router)
        app.include_router(ws_router)
        with TestClient(app) as tc:
            rid = tc.post("/api/chat/rooms", json={"name": "desk", "type": "private"}, headers=h(ALICE)).json()["id"]
            tc.post(f"/api/chat/rooms/{rid}/invite", json={"user_id": CAROL}, headers=h(ALICE))
            tc.post(f"/api/chat/rooms/{rid}/join", headers=h(CAROL))
            with pytest.raises(WebSocketDisconnect) as exc:
                with tc.websocket_connect(f"/ws/chat/{rid}", subprotocols=["hopefx.auth.bearer", K.token(CAROL)]) as ws:
                    assert tc.post(f"/api/chat/rooms/{rid}/leave", headers=h(CAROL)).status_code == 200
                    assert ws.receive_json()["type"] == "evicted"
                    ws.receive_json()
            assert exc.value.code == WS_EVICTED

    def test_an_evict_from_another_worker_closes_the_socket(self, monkeypatch):
        from api import community_chat as cc

        K.install(monkeypatch)
        closed: list[int] = []

        class Sock:
            async def send_json(self, frame):
                pass

            async def close(self, code):
                closed.append(code)

        sock = Sock()
        cc._CHAT_CONNECTIONS["general"] = [sock]
        cc._SOCKET_OWNER[sock] = BOB
        envelope = {"kind": "evict", "target": BOB, "room_id": None, "origin": "another-worker"}
        asyncio.run(cc._on_remote(json.dumps(envelope)))
        assert closed == [cc.WS_EVICTED] and not cc._CHAT_CONNECTIONS["general"]
        cc._CHAT_CONNECTIONS.clear()


class TestDirectMessagePairs:
    def test_a_pair_the_database_might_order_differently_is_stored(self, env):
        from api.community_store import Caller

        store = env["store"]
        store.send_dm(Caller("User1", None, "u"), "admin", "mixed case pair")
        assert store.dms(Caller("admin", None, "a"), "User1")["messages"][0]["content"] == "mixed case pair"


class TestRoutesDoNotCollide:
    def test_no_community_route_shadows_an_assistant_route(self):
        """Both routers sit under /api/chat. The assistant's GET /api/chat/status was
        registered first, so a community GET /status was never reachable."""
        from api import chat as assistant
        from api import community_chat as community

        def pairs(router):
            return {(m, r.path) for r in router.routes for m in getattr(r, "methods", None) or ()}

        assert pairs(assistant.router).isdisjoint(pairs(community.router)), pairs(assistant.router) & pairs(
            community.router
        )


class TestTheFirstSupportOpenIsRaceSafe:
    def test_two_concurrent_first_opens_make_one_room(self, tmp_path):
        """ChatPage opens history, mark-read and the socket at once. With a random
        room id each request could insert its own support room, after which every
        lookup for that customer raised and support was 503 for good."""
        import threading

        from sqlalchemy import create_engine, event
        from sqlalchemy.orm import sessionmaker

        import database.community_models as cm
        from api.community_store import Caller, CommunityStore

        engine = create_engine(f"sqlite:///{tmp_path / 'race.db'}", connect_args={"check_same_thread": False})
        cm.CommunityRoom.metadata.create_all(
            engine,
            tables=[
                cm.CommunityRoom.__table__,
                cm.CommunityRoomMember.__table__,
                cm.CommunitySanction.__table__,
                cm.CommunityModerator.__table__,
            ],
        )
        factory = sessionmaker(bind=engine)
        barrier = threading.Barrier(2, timeout=10)

        @event.listens_for(factory, "before_flush")
        def _both_looked_first(session, _ctx, _instances):
            # Every thread has done its SELECT before any INSERT reaches the database.
            if any(isinstance(o, cm.CommunityRoom) and o.kind == "support" for o in session.new):
                try:
                    barrier.wait()
                except threading.BrokenBarrierError:
                    pass

        store = CommunityStore(factory, tenant="race")
        alice = Caller(ALICE, "trader", "alice")
        results: list = []
        errors: list = []

        def open_support():
            try:
                results.append(store.resolve(alice, "support"))
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=open_support) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        assert not errors, errors
        assert len({r[0]["id"] for r in results}) == 1, results
        with factory() as s:
            assert s.query(cm.CommunityRoom).filter_by(kind="support", owner_sub=ALICE).count() == 1
        assert store.resolve(alice, "support") is not None, "the customer's support room stopped resolving"
        engine.dispose()
