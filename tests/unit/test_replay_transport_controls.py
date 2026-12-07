"""The replay session's own transport, and the practice order ticket.

`frontend/src/pages/ReplayPage.tsx` could step and run a session but not drive
it: play, pause, resume, stop and speed had no caller on any screen
(`audit-2026-10/source/write-route-reachability.json`). The page's own playback
is a browser interval calling `/step`; the engine's transport is a server-side
loop, and the two are not the same thing.

The page's own half of this is where a rejected `play()` was caught into
`console.error` and shown to nobody. The router's half is the ticket: `price` was
accepted and ignored — the order always filled at the bar's close, because the
handler never passed an order type — and `stop_loss` / `take_profit` were
accepted and dropped on the floor. Both are asserted below on the terms the
screen now states.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from replay.engine import ChartReplayEngine
from replay.router import create_replay_router


@pytest.fixture()
def engine() -> ChartReplayEngine:
    instance = ChartReplayEngine()
    # Bars, so an order has a bar to fill against. The session itself is created
    # through the router in `client` below: a session is owned by whoever created
    # it, and one created on the engine directly is nobody's
    # (test_replay_sessions_are_owner_scoped.py). The engine keeps a cached
    # series, so creating the session after this does not replace these bars.
    start = datetime(2024, 1, 1, tzinfo=UTC)
    instance.data_cache["XAUUSD_1h"] = [
        type(
            "Bar",
            (),
            {
                "timestamp": start + timedelta(hours=index),
                "close": 2000.0 + index,
                "open": 2000.0,
                "high": 2001.0,
                "low": 1999.0,
                "volume": 1.0,
            },
        )()
        for index in range(40)
    ]
    return instance


@pytest.fixture()
def client(engine: ChartReplayEngine, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    app = FastAPI()
    app.include_router(create_replay_router(engine))
    # The router depends on the platform's auth; the transport is the subject here.
    from api.auth import get_current_user

    app.dependency_overrides[get_current_user] = lambda: type("U", (), {"sub": "operator-1", "role": "admin"})()
    client = TestClient(app, raise_server_exceptions=True)
    created = client.post(
        "/api/replay/sessions",
        json={
            "symbol": "XAUUSD",
            "timeframe": "1h",
            "start_date": "2024-01-01T00:00:00+00:00",
            "end_date": "2024-01-31T00:00:00+00:00",
        },
    )
    assert created.status_code == 200, created.text
    return client


def _a_session(engine: ChartReplayEngine) -> str:
    return next(iter(engine.sessions))


def test_the_transport_moves_the_session_and_says_what_it_did(client: TestClient, engine: ChartReplayEngine) -> None:
    session_id = _a_session(engine)

    played = client.post(f"/api/replay/sessions/{session_id}/play")
    assert played.status_code == 200, played.text
    assert played.json()["status"] == "playing"
    assert engine.sessions[session_id].state.value == "playing"

    paused = client.post(f"/api/replay/sessions/{session_id}/pause")
    assert paused.status_code == 200
    assert paused.json()["status"] == "paused"

    resumed = client.post(f"/api/replay/sessions/{session_id}/resume")
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "playing"

    stopped = client.post(f"/api/replay/sessions/{session_id}/stop")
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "idle"
    assert engine.sessions[session_id].state.value == "finished"


def test_speed_is_one_of_the_engines_own_values(client: TestClient, engine: ChartReplayEngine) -> None:
    session_id = _a_session(engine)
    accepted = client.post(f"/api/replay/sessions/{session_id}/speed", json={"speed": 10})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["speed"] == 10
    assert engine.sessions[session_id].speed.value == 10

    refused = client.post(f"/api/replay/sessions/{session_id}/speed", json={"speed": 3})
    assert refused.status_code == 400
    # The refusal names the speeds that do exist, so the caller is not guessing.
    assert "Choose from" in refused.json()["detail"]


def test_a_transport_call_on_no_session_is_a_named_404(client: TestClient) -> None:
    for action in ("play", "pause", "resume", "stop"):
        response = client.post(f"/api/replay/sessions/does-not-exist/{action}")
        assert response.status_code == 404, action
        assert response.json()["detail"] == "Session does-not-exist not found"


def test_a_market_order_fills_at_the_bar_and_refuses_a_price_it_cannot_honour(
    client: TestClient, engine: ChartReplayEngine
) -> None:
    session_id = _a_session(engine)
    filled = client.post(
        f"/api/replay/sessions/{session_id}/orders",
        json={"side": "BUY", "size": 0.1},
    )
    assert filled.status_code == 200, filled.text
    trade = filled.json()
    assert trade["order_type"] == "MARKET"
    # Filled at the bar, not at whatever price happened to be passed.
    assert trade["price"] == 2000.0
    assert trade["status"] == "FILLED"

    contradictory = client.post(
        f"/api/replay/sessions/{session_id}/orders",
        json={"side": "BUY", "size": 0.1, "price": 1900.0},
    )
    assert contradictory.status_code == 400
    assert contradictory.json()["detail"] == (
        "A MARKET practice order fills at the replay bar's close; drop the price, or send "
        "order_type=LIMIT to have it filled at yours."
    )


def test_a_limit_order_fills_at_its_own_price_or_is_refused_without_one(
    client: TestClient, engine: ChartReplayEngine
) -> None:
    session_id = _a_session(engine)
    limited = client.post(
        f"/api/replay/sessions/{session_id}/orders",
        json={"side": "SELL", "size": 0.2, "order_type": "LIMIT", "price": 1990.0},
    )
    assert limited.status_code == 200, limited.text
    assert limited.json()["price"] == 1990.0
    assert limited.json()["order_type"] == "LIMIT"

    missing = client.post(
        f"/api/replay/sessions/{session_id}/orders",
        json={"side": "SELL", "size": 0.2, "order_type": "LIMIT"},
    )
    assert missing.status_code == 400
    assert missing.json()["detail"] == "A LIMIT practice order needs the price it is limited to."

    unknown = client.post(
        f"/api/replay/sessions/{session_id}/orders",
        json={"side": "SELL", "size": 0.2, "order_type": "STOP"},
    )
    assert unknown.status_code == 400
    assert unknown.json()["detail"] == "Order type must be MARKET or LIMIT, not 'STOP'"


def test_a_stop_is_recorded_and_reported_as_not_enforced(client: TestClient, engine: ChartReplayEngine) -> None:
    """The field was accepted and silently dropped by the handler.

    The engine has no trigger loop, so the honest options were to refuse the
    field or to record it and say it is not enforced. It is recorded, and the
    response carries the flag — a stop on the blotter must not read as a
    position that is protected.
    """
    session_id = _a_session(engine)
    response = client.post(
        f"/api/replay/sessions/{session_id}/orders",
        json={"side": "BUY", "size": 0.3, "stop_loss": 1950.0, "take_profit": 2100.0},
    )
    assert response.status_code == 200, response.text
    trade = response.json()
    assert trade["stop_loss"] == 1950.0
    assert trade["take_profit"] == 2100.0
    assert trade["stops_enforced"] is False
    # …and the session kept it, so the blotter can show it after a refresh.
    assert engine.sessions[session_id].trades[-1]["stop_loss"] == 1950.0
