# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""A private community room is readable only by the people it belongs to.

`POST /api/chat/rooms` accepts ``type: "private"`` and records ``created_by``,
but until 2026-11-23 nothing ever read either field back. Reproduced with two
signed-in users before the fix: Bob, who had never been told the room existed,

* saw Alice's private room in `GET /api/chat/rooms`, id included;
* read its messages with `GET /api/chat/rooms/{id}/messages`;
* posted into it, reacted to its messages and saw who else had reacted;
* subscribed to its WebSocket and was registered for its broadcasts.

The data model has no membership list, join or invite. The rule enforced here is
the smallest one that is certainly correct for that model: a private room
belongs to its creator; a community moderator may read it (every such access is
logged) — since 2026-12-07 only by an explicit, audited grant, never because the
account is an admin or superadmin; everyone else gets the same 404 a missing room gives, so a
refusal does not confirm that the room exists. Public rooms are unchanged.

Every route reaches the rule through one helper, ``_room_for(user, room_id)``;
`test_every_room_route_goes_through_one_helper` holds that in place.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

_ROOM_MARKER = "alice desk: moving 40 lots at the London fix"


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    # A private SQLite store and a fake user directory: no Redis, no app database,
    # and nothing leaks between tests (tests/unit/_community.py).
    from tests.unit import _community

    _community.install(monkeypatch)
    yield


def _token(sub: str, role: str = "trader") -> str:
    from tests.unit import _community

    return _community.token(sub, role)


def _h(sub: str, role: str = "trader") -> dict[str, str]:
    return {"Authorization": "Bearer " + _token(sub, role)}


def _grant_moderator(sub: str) -> None:
    """Owner decision 2026-12-07: moderating is an explicit grant by a superadmin."""
    from api import community_chat as cc
    from api.community_store import Caller

    cc._STORE.set_grant(Caller("boss-x", "superadmin", "boss"), sub, "moderator", True, "staff rota")


ALICE = "alice-0001"
BOB = "bob-0002"


@pytest.fixture
def client():
    from api.community_chat import router, ws_router

    app = FastAPI()
    app.include_router(router)
    app.include_router(ws_router)
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def private_room(client):
    """Alice's private room, holding one message from Alice."""
    room = client.post("/api/chat/rooms", json={"name": "alice-desk", "type": "private"}, headers=_h(ALICE))
    assert room.status_code == 200, room.text
    room_id = room.json()["id"]
    sent = client.post(f"/api/chat/rooms/{room_id}/messages", json={"content": _ROOM_MARKER}, headers=_h(ALICE))
    assert sent.status_code == 200, sent.text
    return room_id, sent.json()["id"]


def _missing(client, method: str, path: str, headers, **kw):
    return client.request(method, path, headers=headers, **kw)


# ── A non-member sees nothing ────────────────────────────────────────────────


@pytest.mark.unit
class TestANonMemberCannotReachAPrivateRoom:
    def test_it_is_not_listed(self, client, private_room):
        room_id, _ = private_room
        rooms = client.get("/api/chat/rooms", headers=_h(BOB)).json()["rooms"]
        assert room_id not in {r["id"] for r in rooms}, "a private room was listed to a non-member"

    def test_it_cannot_be_fetched(self, client, private_room):
        room_id, _ = private_room
        assert client.get(f"/api/chat/rooms/{room_id}", headers=_h(BOB)).status_code == 404

    def test_its_messages_cannot_be_read(self, client, private_room):
        room_id, _ = private_room
        r = client.get(f"/api/chat/rooms/{room_id}/messages", headers=_h(BOB))
        assert r.status_code == 404, r.text
        assert _ROOM_MARKER not in r.text

    def test_it_cannot_be_posted_to(self, client, private_room):
        room_id, _ = private_room
        r = client.post(f"/api/chat/rooms/{room_id}/messages", json={"content": "bob was here"}, headers=_h(BOB))
        assert r.status_code == 404, r.text
        texts = [
            m["content"]
            for m in client.get(f"/api/chat/rooms/{room_id}/messages", headers=_h(ALICE)).json()["messages"]
        ]
        assert "bob was here" not in texts

    def test_its_messages_cannot_be_deleted(self, client, private_room):
        room_id, msg_id = private_room
        assert client.delete(f"/api/chat/rooms/{room_id}/messages/{msg_id}", headers=_h(BOB)).status_code == 404

    def test_its_messages_cannot_be_reacted_to(self, client, private_room):
        room_id, msg_id = private_room
        client.post(
            f"/api/chat/rooms/{room_id}/messages/{msg_id}/reactions", json={"emoji": "\U0001f44d"}, headers=_h(ALICE)
        )
        r = client.post(
            f"/api/chat/rooms/{room_id}/messages/{msg_id}/reactions", json={"emoji": "\U0001f44d"}, headers=_h(BOB)
        )
        assert r.status_code == 404, r.text
        assert ALICE not in r.text, "the reaction response disclosed who reacted"
        r = client.delete(f"/api/chat/rooms/{room_id}/messages/{msg_id}/reactions/%F0%9F%91%8D", headers=_h(BOB))
        assert r.status_code == 404, r.text

    def test_its_reactions_cannot_be_reached_through_a_public_room(self, client, private_room):
        """Reactions were keyed on the message id alone, whatever room the path named."""
        _, msg_id = private_room
        client.post(
            f"/api/chat/rooms/{private_room[0]}/messages/{msg_id}/reactions",
            json={"emoji": "\U0001f44d"},
            headers=_h(ALICE),
        )
        r = client.post(
            f"/api/chat/rooms/general/messages/{msg_id}/reactions", json={"emoji": "\U0001f44d"}, headers=_h(BOB)
        )
        assert r.status_code == 404, r.text
        assert ALICE not in r.text

    def test_it_cannot_be_marked_read(self, client, private_room):
        room_id, _ = private_room
        assert client.post(f"/api/chat/rooms/{room_id}/read", headers=_h(BOB)).status_code == 404

    def test_a_refusal_looks_like_a_missing_room(self, client, private_room):
        room_id, _ = private_room
        refused = client.get(f"/api/chat/rooms/{room_id}/messages", headers=_h(BOB))
        missing = client.get("/api/chat/rooms/no-such-room/messages", headers=_h(BOB))
        assert refused.status_code == missing.status_code == 404
        assert refused.json() == missing.json()

    def test_its_websocket_refuses_the_subscription(self, client, private_room):
        from api import community_chat as cc

        room_id, _ = private_room
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(
                f"/ws/chat/{room_id}", subprotocols=["hopefx.auth.bearer", _token(BOB)]
            ) as ws:
                ws.receive_json()
                ws.receive_json()
        assert exc.value.code == 4404
        assert not cc._CHAT_CONNECTIONS.get(room_id), "a non-member was registered for the room's broadcasts"


# ── The people it belongs to still get everything ───────────────────────────


@pytest.mark.unit
class TestTheOwnerAndModeratorsStillReachIt:
    def test_the_creator_lists_reads_and_posts(self, client, private_room):
        room_id, msg_id = private_room
        rooms = client.get("/api/chat/rooms", headers=_h(ALICE)).json()["rooms"]
        assert room_id in {r["id"] for r in rooms}
        msgs = client.get(f"/api/chat/rooms/{room_id}/messages", headers=_h(ALICE)).json()["messages"]
        assert any(m["id"] == msg_id for m in msgs)
        assert client.post(f"/api/chat/rooms/{room_id}/read", headers=_h(ALICE)).status_code == 200
        r = client.post(
            f"/api/chat/rooms/{room_id}/messages/{msg_id}/reactions", json={"emoji": "\U0001f44d"}, headers=_h(ALICE)
        )
        assert r.status_code == 200 and r.json()["count"] == 1

    def test_the_creator_can_subscribe(self, client, private_room):
        from api import community_chat as cc

        room_id, _ = private_room
        with client.websocket_connect(f"/ws/chat/{room_id}", subprotocols=["hopefx.auth.bearer", _token(ALICE)]) as ws:
            ws.send_json({"type": "ping"})
            assert ws.receive_json() == {"type": "pong"}
            assert len(cc._CHAT_CONNECTIONS[room_id]) == 1

    @pytest.mark.parametrize("role", ["admin", "superadmin"])
    def test_a_moderator_can_read_and_the_access_is_logged(self, client, private_room, role, caplog):
        room_id, msg_id = private_room
        assert client.get(f"/api/chat/rooms/{room_id}/messages", headers=_h("mod-9", role)).status_code == 404, (
            "the account role alone opened a private room"
        )
        _grant_moderator("mod-9")
        with caplog.at_level("WARNING", logger="api.community_chat"):
            r = client.get(f"/api/chat/rooms/{room_id}/messages", headers=_h("mod-9", role))
        assert r.status_code == 200
        assert any(m["id"] == msg_id for m in r.json()["messages"])
        assert any("moderator access" in rec.getMessage() and room_id in rec.getMessage() for rec in caplog.records), (
            "a moderator read a private room and nothing recorded it"
        )

    def test_a_moderator_is_not_shown_other_peoples_private_rooms_in_the_list(self, client, private_room):
        """Decision pinned here: listing is not moderation. A moderator reaches a
        private room by id (logged); the sidebar does not list or poll it."""
        room_id, _ = private_room
        _grant_moderator("mod-9")
        rooms = client.get("/api/chat/rooms", headers=_h("mod-9", "superadmin")).json()["rooms"]
        assert room_id not in {r["id"] for r in rooms}

    def test_a_failed_audit_write_does_not_break_a_moderator_read(self, client, private_room, monkeypatch):
        import api.superadmin._shared as shared

        def _boom(*_a, **_k):
            raise RuntimeError("audit store down")

        monkeypatch.setattr(shared, "_log_superadmin_action", _boom)
        room_id, _ = private_room
        _grant_moderator("mod-9")
        assert client.get(f"/api/chat/rooms/{room_id}/messages", headers=_h("mod-9", "admin")).status_code == 200

    def test_an_anonymous_socket_never_reaches_a_private_room(self, client, private_room, monkeypatch):
        monkeypatch.setenv("WS_AUTH_REQUIRED", "false")
        room_id, _ = private_room
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(f"/ws/chat/{room_id}") as ws:
                ws.receive_json()
                ws.receive_json()
        assert exc.value.code == 4404

    def test_a_member_subscriber_receives_the_rooms_frames(self, private_room):
        """Positive control: without it, "not registered" could pass because
        broadcast never fires under test."""
        from api.community_chat import router, ws_router

        room_id, _ = private_room
        app = FastAPI()
        app.include_router(router)
        app.include_router(ws_router)
        with TestClient(app) as tc:
            with tc.websocket_connect(f"/ws/chat/{room_id}", subprotocols=["hopefx.auth.bearer", _token(ALICE)]) as ws:
                sent = tc.post(f"/api/chat/rooms/{room_id}/messages", json={"content": "frame"}, headers=_h(ALICE))
                assert sent.status_code == 200
                frame = ws.receive_json()
                assert frame["type"] == "message" and frame["message"]["id"] == sent.json()["id"]

    def test_a_case_variant_or_unknown_type_is_not_public(self, client):
        """Fail closed: only a known open type is public."""
        for typ in ("Private", " private ", "secret", "dm"):
            rid = client.post("/api/chat/rooms", json={"name": typ, "type": typ}, headers=_h(ALICE)).json()["id"]
            assert client.get(f"/api/chat/rooms/{rid}", headers=_h(BOB)).status_code == 404, typ


# ── Public rooms are unchanged ──────────────────────────────────────────────


@pytest.mark.unit
class TestPublicRoomsAreUnchanged:
    def test_anyone_signed_in_reads_and_posts_a_public_room(self, client):
        sent = client.post("/api/chat/rooms/general/messages", json={"content": "hi all"}, headers=_h(ALICE))
        assert sent.status_code == 200
        msgs = client.get("/api/chat/rooms/general/messages", headers=_h(BOB)).json()["messages"]
        assert any(m["id"] == sent.json()["id"] for m in msgs)

    def test_a_user_created_public_room_is_listed_to_everyone(self, client):
        rid = client.post("/api/chat/rooms", json={"name": "open"}, headers=_h(ALICE)).json()["id"]
        assert rid in {r["id"] for r in client.get("/api/chat/rooms", headers=_h(BOB)).json()["rooms"]}

    def test_a_public_room_can_be_subscribed_to(self, client):
        with client.websocket_connect("/ws/chat/general", subprotocols=["hopefx.auth.bearer", _token(BOB)]) as ws:
            ws.send_json({"type": "ping"})
            assert ws.receive_json() == {"type": "pong"}


# ── DMs ─────────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestADirectMessageIsVisibleOnlyToItsTwoParties:
    def test_a_third_user_cannot_read_it_by_naming_either_party(self, client):
        assert client.post(f"/api/chat/dm/{BOB}", json={"content": _ROOM_MARKER}, headers=_h(ALICE)).status_code == 200
        assert _ROOM_MARKER in client.get(f"/api/chat/dm/{ALICE}", headers=_h(BOB)).text
        for target in (ALICE, BOB, f"{ALICE}_{BOB}", f"{BOB}_{ALICE}"):
            r = client.get(f"/api/chat/dm/{target}", headers=_h("carol-0003"))
            assert _ROOM_MARKER not in r.text, target


# ── One helper, every route ─────────────────────────────────────────────────


@pytest.mark.unit
def test_every_room_route_goes_through_one_helper():
    from api import community_chat as cc

    src = Path(inspect.getsourcefile(cc)).read_text()
    tree = ast.parse(src)
    room_routes = []
    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncFunctionDef):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and dec.args and isinstance(dec.args[0], ast.Constant):
                    path = str(dec.args[0].value)
                    if "{room_id}" in path:
                        room_routes.append(node)
    assert len(room_routes) >= 8, [n.name for n in room_routes]
    for fn in room_routes:
        calls = {c.func.id for c in ast.walk(fn) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
        assert calls & {"_room_for", "_ws_room_for"}, f"{fn.name} reaches a room without the access helper"
