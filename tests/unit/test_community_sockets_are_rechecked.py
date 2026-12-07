# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""An open chat socket is re-authorised on every heartbeat interval.

A socket was authorised once, at subscribe, and closed later only by an
``evict`` or ``reauthorise`` envelope. ``_publish`` swallows a failed Redis
publish, so on another worker a lost envelope left a revoked or banned user's
socket receiving frames until they disconnected (independent review of PR
#438, blocker 4). Each socket now re-runs ``resolve()`` every
``COMMUNITY_WS_RECHECK_S`` seconds (30 by default, the heartbeat) and closes
itself with 4403 when its room no longer resolves, so a missed message heals
within one interval. The re-check writes no moderator-access row: only the
subscribe does.

Each test here failed on 743d1adef (run on a ``git archive`` copy), except the
positive control, which says so.
"""

from __future__ import annotations

import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.unit import _community as K
from tests.unit._community import ADMIN, ALICE, MOD, SUPER, grant, h

pytestmark = pytest.mark.unit


@pytest.fixture
def tc(monkeypatch):
    from api.community_chat import router, ws_router

    monkeypatch.setenv("COMMUNITY_WS_RECHECK_S", "0.1")
    store, _d, _s = K.install(monkeypatch)
    app = FastAPI()
    app.include_router(router)
    app.include_router(ws_router)
    with TestClient(app) as client:
        yield client, store


def _caller(sub, role):
    from api.community_chat import Caller

    return Caller(sub, role, sub)


def _frames_until_closed(ws, limit=60):
    """Read frames until the server closes; the close code, or None if it never does."""
    for _ in range(limit):
        try:
            frame = ws.receive_json()
        except WebSocketDisconnect as exc:
            return exc.code
        if frame.get("type") == "evicted":
            try:
                ws.receive_json()
            except WebSocketDisconnect as exc:
                return exc.code
    return None


@pytest.mark.timeout(10)
def test_a_lost_revoke_envelope_heals_within_one_interval(tc):
    from api.community_chat import WS_EVICTED

    c, store = tc
    grant(c, ADMIN, "support")
    room = c.get("/api/chat/rooms/support", headers=h(ALICE)).json()["id"]
    with c.websocket_connect(f"/ws/chat/{room}", subprotocols=["hopefx.auth.bearer", K.token(ADMIN)]) as ws:
        # Revoked in the store only: no envelope reaches this worker.
        store.set_grant(_caller(SUPER, "superadmin"), ADMIN, "support", False, "rota change")
        assert _frames_until_closed(ws) == WS_EVICTED


@pytest.mark.timeout(10)
def test_a_lost_ban_envelope_heals_within_one_interval(tc):
    from api.community_chat import WS_EVICTED

    c, store = tc
    grant(c, MOD)
    with c.websocket_connect("/ws/chat/general", subprotocols=["hopefx.auth.bearer", K.token(ALICE)]) as ws:
        store.sanction(
            _caller(MOD, "trader"),
            kind="ban",
            target=ALICE,
            target_role="trader",
            room_id=None,
            minutes=None,
            reason="abuse",
        )
        assert _frames_until_closed(ws) == WS_EVICTED


@pytest.mark.timeout(10)
def test_the_recheck_writes_no_access_row_and_keeps_a_valid_socket(tc):
    """Positive control (passed before too): a valid socket stays open and only its subscribe is logged."""
    from database.community_models import CommunityModerationAction

    c, store = tc
    grant(c, MOD)
    rid = c.post("/api/chat/rooms", json={"name": "desk", "type": "private"}, headers=h(ALICE)).json()["id"]
    with c.websocket_connect(f"/ws/chat/{rid}", subprotocols=["hopefx.auth.bearer", K.token(MOD)]) as ws:
        # Six re-check intervals of traffic: the socket stays open throughout.
        end = time.monotonic() + 0.6
        while time.monotonic() < end:
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] in ("pong", "heartbeat")
            time.sleep(0.05)
    with store._session_factory() as s:
        rows = s.query(CommunityModerationAction).filter_by(action="private_room_access").count()
    assert rows == 1


def test_a_failed_publish_on_an_eviction_is_an_error(tc, monkeypatch, caplog):
    import asyncio
    import logging

    from api import community_chat as cc

    monkeypatch.setattr(cc, "_redis", lambda: object())
    monkeypatch.setattr(cc, "_publish", lambda envelope: False)
    with caplog.at_level(logging.ERROR, logger=cc.logger.name):
        asyncio.run(cc._fanout_evict(ALICE, None))
        asyncio.run(cc._fanout_reauthorise(ADMIN))
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 2


@pytest.mark.timeout(10)
def test_a_failed_recheck_closes_without_an_evicted_frame(tc, monkeypatch):
    """A brief database error during the periodic re-check is not an eviction.

    It closed with an ``evicted`` frame and 4403, so ChatPage cleared the room,
    said "You no longer have access" and never reconnected (second independent
    review of PR #438). It still closes (fail-closed), with 1013 and no frame.
    Failed on 30e0989dc.
    """
    from api import community_chat as cc

    c, store = tc
    with c.websocket_connect("/ws/chat/general", subprotocols=["hopefx.auth.bearer", K.token(ALICE)]) as ws:

        def boom(*_a, **_k):
            raise RuntimeError("database blip")

        monkeypatch.setattr(store, "resolve", boom)
        frames = []
        code = None
        for _ in range(60):
            try:
                frames.append(ws.receive_json())
            except WebSocketDisconnect as exc:
                code = exc.code
                break
        assert code == cc.WS_RECHECK_FAILED
        assert all(f.get("type") != "evicted" for f in frames)


def test_the_recheck_interval_is_jittered():
    """Sockets opened together must not re-check, or reconnect, in lockstep. Failed on 30e0989dc."""
    from api import community_chat as cc

    draws = {round(cc._jittered(30.0), 6) for _ in range(50)}
    assert len(draws) > 1
    assert all(24.0 <= d <= 36.0 for d in draws)


@pytest.mark.timeout(10)
def test_a_reconnect_whose_check_fails_is_not_room_not_found(tc, monkeypatch):
    """After a 1013 the client reconnects; if the store still raises, the answer is
    1013 again, not ROOM_NOT_FOUND/4404, which ChatPage treats as terminal
    (third independent review of PR #438). Failed on 5ef7cb812."""
    from api import community_chat as cc

    c, store = tc

    def boom(*_a, **_k):
        raise RuntimeError("database still down")

    monkeypatch.setattr(store, "resolve", boom)
    with c.websocket_connect("/ws/chat/general", subprotocols=["hopefx.auth.bearer", K.token(ALICE)]) as ws:
        frames = []
        code = None
        for _ in range(5):
            try:
                frames.append(ws.receive_json())
            except WebSocketDisconnect as exc:
                code = exc.code
                break
    assert code == cc.WS_RECHECK_FAILED
    assert all(f.get("code") != "ROOM_NOT_FOUND" for f in frames)


@pytest.mark.timeout(10)
def test_a_missing_room_is_still_room_not_found(tc):
    """Positive control (passed before too): a real not-found keeps 4404."""
    c, _store = tc
    with c.websocket_connect("/ws/chat/no-such-room", subprotocols=["hopefx.auth.bearer", K.token(ALICE)]) as ws:
        assert ws.receive_json()["code"] == "ROOM_NOT_FOUND"
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
    assert exc.value.code == 4404
