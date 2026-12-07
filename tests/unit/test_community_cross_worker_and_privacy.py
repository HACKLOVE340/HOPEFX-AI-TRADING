# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Community chat, second pass (review of 4ee06df98): three privacy holes and the
cross-worker fan-out run against a REAL Redis with a second process.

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
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.unit import _community as K
from tests.unit._community import ADMIN, ALICE, BOB, CAROL, MOD, h

pytestmark = pytest.mark.unit
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def env(monkeypatch):
    store, directory, sent = K.install(monkeypatch)
    return {"store": store, "client": K.client(), "sent": sent}


def _grant(c, who=MOD):
    assert (
        c.post(f"/api/chat/moderation/moderators/{who}", json={"reason": "trusted"}, headers=h(ADMIN)).status_code
        == 200
    )


class TestSupportStaysWithSupport:
    def test_a_community_moderator_cannot_read_support_through_the_queue(self, env):
        c = env["client"]
        _grant(c)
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
        # Positive control: another staff member sees and resolves it.
        staff = "admin-0011"
        assert "4242" in c.get("/api/chat/moderation/reports", headers=h(staff, "admin")).text


class TestABanReachesDMs:
    def test_a_globally_banned_user_cannot_dm(self, env):
        c = env["client"]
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


# ── a real Redis, a second process ───────────────────────────────────────────


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_redis(port: int) -> subprocess.Popen:
    proc = subprocess.Popen(
        [shutil.which("redis-server"), "--port", str(port), "--bind", "127.0.0.1", "--save", "", "--appendonly", "no"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return proc
        except OSError:
            time.sleep(0.05)
    proc.kill()
    pytest.skip("redis-server did not start")


_PUBLISHER = """
import json, sys
from api import community_chat as cc
envelope = json.loads(sys.argv[1])
assert cc._publish(envelope), "publish failed"
print(cc._WORKER_ID)
"""


def _other_worker_publishes(port: int, envelope: dict) -> str:
    child_env = {k: v for k, v in os.environ.items() if not k.startswith("REDIS_")}
    child_env.update({"REDIS_URL": f"redis://127.0.0.1:{port}/0", "APP_ENV": "test", "PYTHONPATH": str(REPO)})
    out = subprocess.run(
        [sys.executable, "-c", _PUBLISHER, json.dumps(envelope)],
        cwd=REPO,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert out.returncode == 0, out.stderr[-2000:]
    return out.stdout.strip().splitlines()[-1]


@pytest.mark.skipif(shutil.which("redis-server") is None, reason="no local redis-server")
def test_frames_cross_processes_through_a_real_redis_and_survive_a_restart(monkeypatch):
    from api import community_chat as cc

    port = _free_port()
    for key in [k for k in os.environ if k.startswith("REDIS_")]:
        monkeypatch.delenv(key)
    monkeypatch.setenv("REDIS_URL", f"redis://127.0.0.1:{port}/0")
    monkeypatch.setenv("APP_ENV", "test")
    redis_proc = _start_redis(port)
    got: list[dict] = []
    closed: list[int] = []

    class Sock:
        async def send_json(self, frame):
            got.append(frame)

        async def close(self, code):
            closed.append(code)

    async def wait_for(cond, timeout=15.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if cond():
                return True
            await asyncio.sleep(0.05)
        return False

    async def scenario():
        nonlocal redis_proc
        sock = Sock()
        cc._CHAT_CONNECTIONS["general"] = [sock]
        cc._SOCKET_OWNER[sock] = BOB
        task = asyncio.create_task(cc._subscribe_forever())
        try:
            assert await wait_for(lambda: cc._SUBSCRIBER.get("connected")), "subscriber never connected"
            # Another process publishes a frame: it reaches this worker's socket.
            frame = {"type": "message", "message": {"id": "from-other-process"}}
            other = await asyncio.to_thread(
                _other_worker_publishes, port, {"kind": "frame", "room_id": "general", "frame": frame}
            )
            assert other != cc._WORKER_ID
            assert await wait_for(lambda: len(got) == 1), got
            # This worker's own frame: delivered locally once, its echo ignored.
            await cc._fanout("general", {"type": "message", "message": {"id": "mine"}})
            await asyncio.sleep(0.5)
            assert [f["message"]["id"] for f in got] == ["from-other-process", "mine"]
            # Redis restarts; the subscriber reconnects and eviction still crosses processes.
            redis_proc.kill()
            redis_proc.wait()
            assert await wait_for(lambda: not cc._SUBSCRIBER.get("connected")), "drop not noticed"
            redis_proc = _start_redis(port)
            assert await wait_for(lambda: cc._SUBSCRIBER.get("connected"), timeout=40), "never reconnected"
            await asyncio.to_thread(_other_worker_publishes, port, {"kind": "evict", "target": BOB, "room_id": None})
            assert await wait_for(lambda: closed == [cc.WS_EVICTED]), closed
        finally:
            task.cancel()
            try:
                await task
            except BaseException:  # nosec B110 — cancelled on purpose
                pass

    try:
        asyncio.run(scenario())
    finally:
        cc._CHAT_CONNECTIONS.clear()
        cc._SOCKET_OWNER.clear()
        redis_proc.kill()
        redis_proc.wait()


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
