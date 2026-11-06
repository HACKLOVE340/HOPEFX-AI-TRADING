"""Contract tests for charting/websocket_server.py (the /ws/nuclear endpoint).

app.py mounts this endpoint at startup, and the nuclear dashboard depends on
it. Before these tests the module had one reference and no test that drove
the endpoint. The rate limiter and JWT decode are replaced with deterministic
fakes, so these tests need no Redis and no signing key.
"""

from __future__ import annotations

import asyncio
import gc
import json
import sys
import types

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("starlette.testclient")

from fastapi import FastAPI
from starlette.testclient import TestClient

import charting.websocket_server as ws_mod


class FakeEngine:
    def __init__(self) -> None:
        self.injected: list[tuple] = []

    def add_broadcast_callback(self, cb) -> None:
        self.cb = cb

    def get_snapshot(self) -> dict:
        return {"type": "snapshot", "nuclear": {"severity": 0}}

    def inject_news_event(self, text, vol, sentiment) -> dict:
        self.injected.append((text, vol, sentiment))
        return {"severity": 7, "action": "hedge_mode"}

    async def start(self) -> None:
        self.started = True

    async def stop(self) -> None:
        self.stopped = True


class FakeLimiter:
    def __init__(self) -> None:
        self.released = 0

    async def check_and_register(self, ws, ip):
        return True, ""

    async def release(self, ip):
        self.released += 1


@pytest.fixture
def client(monkeypatch):
    import rate_limiting.websocket_limiter as limiter_mod

    limiter = FakeLimiter()
    monkeypatch.setattr(limiter_mod, "get_ws_limiter", lambda: limiter)
    monkeypatch.setattr(ws_mod, "_manager", ws_mod.NuclearConnectionManager())

    def fake_decode(token):
        if token == "good":
            return {"sub": "trader-1"}
        raise ValueError("Invalid or expired token")

    # Fake only the signature check. The real _validate_ws_token still runs,
    # so the "Bearer " prefix handling is exercised.
    monkeypatch.setattr("auth.jwt.decode_access_token", fake_decode)
    app = FastAPI()
    engine = FakeEngine()
    ws_mod.mount_nuclear_routes(app, engine)
    app.state.engine = engine
    app.state.limiter = limiter
    return TestClient(app)


def _authenticate(ws, token="Bearer good"):
    assert ws.receive_json()["type"] == "connected"
    ws.send_json({"type": "auth", "token": token})
    return ws.receive_json()


# ── handshake ─────────────────────────────────────────────────────────────────


def test_good_token_is_acknowledged_with_the_subject_and_then_gets_a_snapshot(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        assert ws.receive_json() == {"type": "connected", "auth_required": True}
        ws.send_json({"type": "auth", "token": "Bearer good"})
        assert ws.receive_json() == {"type": "auth_ok", "user_id": "trader-1"}
        assert ws.receive_json()["type"] == "snapshot"


def test_bad_token_is_refused_with_auth_failed(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        reply = _authenticate(ws, token="Bearer nope")
        assert reply["type"] == "error"
        assert reply["code"] == "AUTH_FAILED"


def test_a_non_auth_first_message_is_refused(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        assert ws.receive_json()["type"] == "connected"
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["code"] == "AUTH_REQUIRED"


def test_invalid_json_during_auth_is_refused(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        assert ws.receive_json()["type"] == "connected"
        ws.send_text("{not json")
        assert ws.receive_json()["code"] == "INVALID_JSON"


def test_a_json_array_during_auth_is_refused_not_crashed(client):
    # Valid JSON that is not an object used to raise AttributeError inside the
    # handler. The client must get a refusal, not a dropped socket.
    with client.websocket_connect("/ws/nuclear") as ws:
        assert ws.receive_json()["type"] == "connected"
        ws.send_text(json.dumps([1, 2, 3]))
        reply = ws.receive_json()
        assert reply["type"] == "error"
        assert reply["code"] == "AUTH_REQUIRED"


def test_a_non_string_token_is_refused_not_crashed(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        reply = _authenticate(ws, token=12345)
        assert reply["type"] == "error"
        assert reply["code"] == "AUTH_FAILED"


# ── authenticated session ─────────────────────────────────────────────────────


def test_ping_is_answered_with_pong(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        _authenticate(ws)
        ws.receive_json()  # snapshot
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"


def test_subscribe_echoes_the_requested_channels(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        _authenticate(ws)
        ws.receive_json()
        ws.send_json({"type": "subscribe", "channels": ["nuclear", "gauge"]})
        reply = ws.receive_json()
        assert reply["type"] == "subscribed"
        assert reply["channels"] == ["nuclear", "gauge"]


def test_get_snapshot_returns_the_engine_snapshot(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        _authenticate(ws)
        ws.receive_json()
        ws.send_json({"type": "get_snapshot"})
        assert ws.receive_json() == {"type": "snapshot", "nuclear": {"severity": 0}}


def test_inject_event_is_scored_by_the_engine_and_replied_to(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        _authenticate(ws)
        ws.receive_json()
        ws.send_json({"type": "inject_event", "text": "missile test", "vol": 2.0, "sentiment": -0.5})
        reply = ws.receive_json()
        assert reply["type"] == "event_scored"
        assert reply["result"] == {"severity": 7, "action": "hedge_mode"}
    assert client.app.state.engine.injected == [("missile test", 2.0, -0.5)]


def test_inject_event_without_text_is_ignored_silently(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        _authenticate(ws)
        ws.receive_json()
        ws.send_json({"type": "inject_event", "text": ""})
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"
    assert client.app.state.engine.injected == []


def test_get_history_returns_the_supervisor_events(client, monkeypatch):
    fake_sup = types.SimpleNamespace(get_event_history=lambda n: [{"n": n}])
    fake_mod = types.ModuleType("brain.nuclear_supervisor")
    fake_mod.get_nuclear_supervisor = lambda: fake_sup
    monkeypatch.setitem(sys.modules, "brain.nuclear_supervisor", fake_mod)
    with client.websocket_connect("/ws/nuclear") as ws:
        _authenticate(ws)
        ws.receive_json()
        ws.send_json({"type": "get_history", "n": 5})
        reply = ws.receive_json()
        assert reply["type"] == "nuclear_history"
        assert reply["events"] == [{"n": 5}]


def test_get_history_is_empty_when_the_supervisor_cannot_be_imported(client, monkeypatch):
    # sys.modules[name] = None makes the import raise ImportError.
    monkeypatch.setitem(sys.modules, "brain.nuclear_supervisor", None)
    with client.websocket_connect("/ws/nuclear") as ws:
        _authenticate(ws)
        ws.receive_json()
        ws.send_json({"type": "get_history"})
        reply = ws.receive_json()
        assert reply["type"] == "nuclear_history"
        assert reply["events"] == []


def test_a_non_integer_history_count_is_refused_without_dropping_the_session(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        _authenticate(ws)
        ws.receive_json()
        ws.send_json({"type": "get_history", "n": "many"})
        assert ws.receive_json()["code"] == "BAD_NUMERIC"
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"


def test_a_non_string_inject_text_is_refused(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        _authenticate(ws)
        ws.receive_json()
        ws.send_json({"type": "inject_event", "text": 42})
        assert ws.receive_json()["code"] == "BAD_TEXT"
    assert client.app.state.engine.injected == []


def test_a_non_finite_volatility_is_refused(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        _authenticate(ws)
        ws.receive_json()
        ws.send_text('{"type": "inject_event", "text": "x", "vol": NaN}')
        assert ws.receive_json()["code"] == "BAD_NUMERIC"
    assert client.app.state.engine.injected == []


def test_a_non_object_message_after_auth_does_not_drop_the_session(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        _authenticate(ws)
        ws.receive_json()
        ws.send_text(json.dumps(["not", "an", "object"]))
        reply = ws.receive_json()
        assert reply["type"] == "error"
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"


def test_a_non_numeric_volatility_does_not_drop_the_session(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        _authenticate(ws)
        ws.receive_json()
        ws.send_json({"type": "inject_event", "text": "x", "vol": "loud"})
        reply = ws.receive_json()
        assert reply["type"] == "error"
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"
    assert client.app.state.engine.injected == []


# ── connection slot accounting ────────────────────────────────────────────────


def test_the_connection_slot_is_released_when_a_session_ends(client):
    with client.websocket_connect("/ws/nuclear") as ws:
        _authenticate(ws)
        ws.receive_json()
    assert client.app.state.limiter.released == 1


def test_the_connection_slot_is_released_when_registration_fails(client, monkeypatch):
    async def refuse(ws, *, already_accepted=False):
        raise RuntimeError("registration failed")

    monkeypatch.setattr(ws_mod._manager, "connect", refuse)
    with pytest.raises(Exception):  # noqa: B017 - the server-side failure surfaces to the test client
        with client.websocket_connect("/ws/nuclear") as ws:
            _authenticate(ws)
    # Before the fix the slot leaked here: the release sat inside the loop's
    # finally, which a failed registration never reached.
    assert client.app.state.limiter.released == 1


def test_a_refused_token_releases_nothing_because_no_slot_was_taken_by_a_session(client):
    # Refusals close the socket before the session starts; the limiter is
    # released on that path too, so a flood of bad tokens cannot exhaust slots.
    with client.websocket_connect("/ws/nuclear") as ws:
        _authenticate(ws, token="Bearer nope")
    assert client.app.state.limiter.released == 1


# ── standalone app and heartbeat ─────────────────────────────────────────────


def test_standalone_app_mounts_the_socket_and_runs_the_engine_for_its_lifetime(monkeypatch):
    engine = FakeEngine()
    monkeypatch.setattr(ws_mod, "get_chart_engine", lambda: engine)
    monkeypatch.setenv("ALLOWED_ORIGINS", "http://dashboard.example")
    app = ws_mod.create_standalone_app()
    assert any(getattr(r, "path", "") == "/ws/nuclear" for r in app.routes)
    with TestClient(app):
        assert getattr(engine, "started", False) is True
    assert getattr(engine, "stopped", False) is True


def test_standalone_app_refuses_to_start_without_fastapi(monkeypatch):
    monkeypatch.setattr(ws_mod, "_FASTAPI_AVAILABLE", False)
    with pytest.raises(RuntimeError, match="FastAPI is required"):
        ws_mod.create_standalone_app()


def test_heartbeat_sends_frames_until_the_socket_fails(monkeypatch):
    monkeypatch.setattr(ws_mod, "HEARTBEAT_INTERVAL_S", 0.001)

    class Flaky(FakeSocket):
        async def send_text(self, text):
            if len(self.sent) >= 2:
                raise RuntimeError("closed")
            await super().send_text(text)

    async def scenario():
        sock = Flaky()
        await asyncio.wait_for(ws_mod._heartbeat_loop(sock), timeout=2)
        return [json.loads(m)["type"] for m in sock.sent]

    # The loop stops itself on the first failed send; it does not spin.
    assert asyncio.run(scenario()) == ["heartbeat", "heartbeat"]


# ── token helper ──────────────────────────────────────────────────────────────


def test_validate_ws_token_strips_the_bearer_prefix_before_decoding(monkeypatch):
    seen = []

    def fake_decode(token):
        seen.append(token)
        return {"sub": "u"}

    monkeypatch.setattr("auth.jwt.decode_access_token", fake_decode)
    assert ws_mod._validate_ws_token("Bearer abc.def") == {"sub": "u"}
    assert seen == ["abc.def"]


def test_validate_ws_token_returns_none_when_decoding_fails(monkeypatch):
    def boom(token):
        raise ValueError("expired")

    monkeypatch.setattr("auth.jwt.decode_access_token", boom)
    assert ws_mod._validate_ws_token("Bearer abc") is None


# ── connection manager ────────────────────────────────────────────────────────


class FakeSocket:
    def __init__(self, fail: bool = False) -> None:
        self.sent: list[str] = []
        self.accepted = False
        self.fail = fail

    async def accept(self) -> None:
        self.accepted = True

    async def send_text(self, text: str) -> None:
        if self.fail:
            raise RuntimeError("socket closed")
        self.sent.append(text)


def test_manager_connect_disconnect_and_count():
    async def scenario():
        mgr = ws_mod.NuclearConnectionManager()
        ws = FakeSocket()
        await mgr.connect(ws)
        assert ws.accepted and mgr.count == 1
        await mgr.disconnect(ws)
        assert mgr.count == 0

    asyncio.run(scenario())


def test_manager_broadcast_reaches_every_live_client_and_drops_dead_ones():
    async def scenario():
        mgr = ws_mod.NuclearConnectionManager()
        good, dead = FakeSocket(), FakeSocket(fail=True)
        await mgr.connect(good)
        await mgr.connect(dead)
        await mgr.broadcast({"type": "x", "n": 1})
        assert json.loads(good.sent[0]) == {"type": "x", "n": 1}
        assert mgr.count == 1

    asyncio.run(scenario())


def test_manager_send_to_swallows_a_closed_socket():
    async def scenario():
        mgr = ws_mod.NuclearConnectionManager()
        await mgr.send_to(FakeSocket(fail=True), {"type": "x"})  # must not raise

    asyncio.run(scenario())


def test_async_broadcast_adds_an_alert_only_at_high_severity(monkeypatch):
    async def scenario(severity, alert_active):
        mgr = ws_mod.NuclearConnectionManager()
        monkeypatch.setattr(ws_mod, "_manager", mgr)
        ws = FakeSocket()
        await mgr.connect(ws)
        state = {
            "ts": 1,
            "nuclear": {"severity": severity, "alert_active": alert_active, "action": "hedge_mode"},
            "geopolitical_gauge": {"g": 1},
        }
        await ws_mod._async_broadcast(state)
        # The plain state frame has no "type"; tag it so the sequence reads clearly.
        return [json.loads(m).get("type", "state") for m in ws.sent]

    # A high-severity active alert is followed by a separate nuclear_alert.
    assert asyncio.run(scenario(7, True)) == ["state", "nuclear_alert"]
    # Below the alert severity, or with no active alert, only the state goes out.
    assert asyncio.run(scenario(6, True)) == ["state"]
    assert asyncio.run(scenario(9, False)) == ["state"]


def test_sync_callback_keeps_its_task_alive_until_it_finishes(monkeypatch):
    # asyncio holds only weak references to tasks. The scheduled broadcast
    # must be held strongly, or the garbage collector can drop it mid-send.
    async def scenario():
        ran = []

        async def slow_broadcast(state):
            await asyncio.sleep(0.01)
            ran.append(state)

        monkeypatch.setattr(ws_mod, "_async_broadcast", slow_broadcast)
        ws_mod._sync_broadcast_callback({"k": 1})
        gc.collect()
        await asyncio.sleep(0.05)
        return ran

    assert asyncio.run(scenario()) == [{"k": 1}]


def test_sync_callback_outside_a_loop_is_a_no_op():
    ws_mod._sync_broadcast_callback({"k": 1})  # no running loop: must not raise
