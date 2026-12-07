"""The market-data WebSocket needs a token, like the REST routes beside it.

T0-02 (owner decision 2026-11-27): market data requires a token. The registry attached
``get_current_user`` to every ``APIRoute`` of the streaming router, but a WebSocket route is
not an ``APIRoute``, so ``/api/stream/{symbol}/ws`` still accepted anonymous connections and
streamed the live tick feed (Greptile P2 on PR 420).

The socket is now gated BEFORE ``accept()``: a connection without a valid access token is
refused at the handshake, so no tick is ever sent to it.
"""

from __future__ import annotations

import pytest
from fastapi import APIRouter, FastAPI, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from core import router_registry


@pytest.fixture
def client(monkeypatch):
    from auth import jwt as auth_jwt

    router = APIRouter(prefix="/api/stream")
    accepted: list[str] = []

    @router.websocket("/{symbol}/ws")
    async def ws(websocket: WebSocket, symbol: str):
        await websocket.accept()
        accepted.append(symbol)
        await websocket.send_text("tick")
        await websocket.close()

    def fake_decode(token: str) -> dict:
        if token == "good":
            return {"sub": "u1", "type": "access"}
        raise ValueError("bad token")

    monkeypatch.setattr(auth_jwt, "decode_access_token", fake_decode)
    router_registry._require_ws_token(router)
    app = FastAPI()
    app.include_router(router)
    c = TestClient(app)
    c.accepted = accepted  # type: ignore[attr-defined]
    return c


def test_an_anonymous_connection_is_refused_before_any_tick(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/stream/XAUUSD/ws") as ws:
            ws.receive_text()
    assert client.accepted == [], "the handler ran for an anonymous caller"


def test_a_bad_token_is_refused(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/stream/XAUUSD/ws?token=nope") as ws:
            ws.receive_text()
    assert client.accepted == []


def test_a_valid_token_in_the_query_is_accepted(client):
    with client.websocket_connect("/api/stream/XAUUSD/ws?token=good") as ws:
        assert ws.receive_text() == "tick"
    assert client.accepted == ["XAUUSD"]


def test_a_valid_bearer_header_is_accepted(client):
    with client.websocket_connect("/api/stream/XAUUSD/ws", headers={"Authorization": "Bearer good"}) as ws:
        assert ws.receive_text() == "tick"


def test_attaching_twice_does_not_stack_the_gate():
    router = APIRouter()

    @router.websocket("/x")
    async def ws(websocket: WebSocket):
        await websocket.accept()

    router_registry._require_ws_token(router)
    router_registry._require_ws_token(router)
    from fastapi.routing import APIWebSocketRoute

    route = next(r for r in router.routes if isinstance(r, APIWebSocketRoute))
    assert len(route.dependencies) == 1
