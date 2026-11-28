# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Replay sessions and stress-test jobs belong to the user who started them.

Found while building the cross-tenant access matrix
(``test_cross_tenant_access_matrix.py``). Both routers mounted at
``/api/replay`` required a token and then served every user's state to every
other user:

* ``replay/router.py`` — ``GET /sessions`` listed every user's sessions with
  their equity and P&L; ``GET /sessions/{id}`` returned another user's trades;
  ``play`` / ``pause`` / ``stop`` / ``speed`` / ``step`` / ``run`` drove it,
  ``POST /sessions/{id}/orders`` placed practice orders in it, and ``DELETE``
  removed it. Session ids are ``replay_<n>_<unix seconds>``, so the next user's
  id is a counter away.
* ``backtesting/replay_connector.py`` — ``GET /stress/{job_id}`` returned any
  user's stress-test result, and its own session routes had the same shape.

The rule now, the same one ``api/backtesting.py::_owned_run`` already applies to
backtest results: the session or job records the ``sub`` of the token that
created it; lists show only the caller's; every route that names an id answers
404 for an id that is not the caller's — the same answer as an id that does not
exist, so an id cannot be confirmed. Operators get no exception on these
ordinary routes (``core/tenancy.py``: every role acts on its own account).
Practice sessions move no money; the defect is that one user could read and
destroy another's work.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

ALICE, BOB = "replay-alice", "replay-bob"
_WINDOW = {
    "symbol": "XAUUSD",
    "timeframe": "1h",
    "start_date": "2024-01-01T00:00:00",
    "end_date": "2024-01-10T00:00:00",
}


@pytest.fixture(autouse=True)
def _in_process_revocation_store():
    """Real signed tokens through the real auth dependency; revocation is in-process (no Redis here)."""
    from auth.service import _blacklist
    from tests.support.revocation_store import revocation_store_installed

    with revocation_store_installed(_blacklist):
        yield


def _as(sub: str, role: str = "trader") -> dict[str, str]:
    from auth.jwt import create_access_token

    return {"Authorization": "Bearer " + create_access_token({"sub": sub, "role": role})}


# ── replay/router.py ─────────────────────────────────────────────────────────


@pytest.fixture
def engine_client():
    from replay.engine import ChartReplayEngine
    from replay.router import create_replay_router

    engine = ChartReplayEngine()
    app = FastAPI()
    app.include_router(create_replay_router(engine))
    return engine, TestClient(app, raise_server_exceptions=False)


def test_a_session_list_shows_only_the_callers_sessions(engine_client):
    _, client = engine_client
    sid = client.post("/api/replay/sessions", json=_WINDOW, headers=_as(ALICE)).json()["session_id"]

    assert [s["session_id"] for s in client.get("/api/replay/sessions", headers=_as(ALICE)).json()] == [sid]
    assert client.get("/api/replay/sessions", headers=_as(BOB)).json() == [], "bob listed alice's replay session"
    assert client.get("/api/replay/sessions", headers=_as(BOB, "superadmin")).json() == []


@pytest.mark.parametrize(
    ("method", "suffix", "body"),
    [
        ("GET", "", None),
        ("GET", "/summary", None),
        ("POST", "/play", None),
        ("POST", "/pause", None),
        ("POST", "/resume", None),
        ("POST", "/stop", None),
        ("PUT", "/speed", {"speed": 2}),
        ("POST", "/speed", {"speed": 2}),
        ("POST", "/step", None),
        ("POST", "/run", None),
        ("POST", "/orders", {"side": "buy", "size": 1.0}),
        ("DELETE", "", None),
    ],
)
def test_every_route_that_names_a_session_refuses_another_users_id(engine_client, method, suffix, body):
    engine, client = engine_client
    sid = client.post("/api/replay/sessions", json=_WINDOW, headers=_as(ALICE)).json()["session_id"]
    before = engine.sessions[sid]
    bar_before, trades_before = getattr(before, "current_bar_index", 0), list(before.trades)

    response = client.request(method, f"/api/replay/sessions/{sid}{suffix}", json=body, headers=_as(BOB))

    assert response.status_code == 404, f"{method} {suffix or '/'} on alice's session answered {response.status_code}"
    assert sid in engine.sessions, "bob deleted alice's session"
    after = engine.sessions[sid]
    assert getattr(after, "current_bar_index", 0) == bar_before and list(after.trades) == trades_before
    # control: alice herself is served (a 400 from the order validator is still "hers", not "not found")
    assert (
        client.request(method, f"/api/replay/sessions/{sid}{suffix}", json=body, headers=_as(ALICE)).status_code != 404
    )


def test_a_session_without_a_recorded_owner_is_nobodys(engine_client):
    """Fail closed: a session created behind the router's back has no owner, so no caller may name it."""
    from datetime import datetime

    engine, client = engine_client
    orphan = engine.create_session("XAUUSD", "1h", datetime(2024, 1, 1), datetime(2024, 1, 5))
    assert client.get(f"/api/replay/sessions/{orphan.session_id}", headers=_as(ALICE)).status_code == 404
    assert client.get("/api/replay/sessions", headers=_as(ALICE)).json() == []


# ── backtesting/replay_connector.py ──────────────────────────────────────────


@pytest.fixture
def connector_client():
    from backtesting.replay_connector import create_replay_router

    app = FastAPI()
    app.include_router(create_replay_router())
    return TestClient(app, raise_server_exceptions=False)


def test_a_stress_job_is_readable_only_by_whoever_started_it(connector_client):
    # An unknown strategy fails fast in the background task; the job still exists.
    job_id = connector_client.post(
        "/api/replay/stress", json={"strategy": "no-such-strategy"}, headers=_as(ALICE)
    ).json()["job_id"]

    assert connector_client.get(f"/api/replay/stress/{job_id}", headers=_as(ALICE)).status_code == 200
    assert connector_client.get(f"/api/replay/stress/{job_id}", headers=_as(BOB)).status_code == 404
    assert connector_client.get(f"/api/replay/stress/{job_id}", headers=_as(BOB, "superadmin")).status_code == 404


def test_connector_sessions_are_owner_scoped(connector_client):
    created = connector_client.post("/api/replay/sessions", json={"end_date": "2024-01-05"}, headers=_as(ALICE)).json()
    sid = created["session_id"]

    assert sid in {
        s["session_id"] for s in connector_client.get("/api/replay/sessions", headers=_as(ALICE)).json()["sessions"]
    }
    assert connector_client.get("/api/replay/sessions", headers=_as(BOB)).json()["sessions"] == []
    for method, suffix in (("GET", ""), ("POST", "/step"), ("POST", "/run"), ("DELETE", "")):
        response = connector_client.request(method, f"/api/replay/sessions/{sid}{suffix}", headers=_as(BOB))
        assert response.status_code == 404, f"{method} {suffix or '/'} -> {response.status_code}"
    assert connector_client.get(f"/api/replay/sessions/{sid}", headers=_as(ALICE)).json()["current_bar"] == 0
