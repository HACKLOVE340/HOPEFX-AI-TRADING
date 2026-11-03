"""`POST /api/safe-platform/supervisor/trade-argument` — the route, measured.

Three capabilities met in a route for the first time here: `analyse_trade`
(thesis against counter-thesis, with the evidence that supports each side),
`explain` (the same reasoning at the register the caller asked for) and
`correlate` (whether a signal shares a window with a move). Each of them
existed and was reachable by nothing but its own module and its own tests.

These cases pin the contract the route claims:

  1. it renders the argument at the requested depth, and an unknown register is
     a 400 rather than a silent fall back to `standard`
  2. it is read-only — `actionable` is false, no side effects are claimed
  3. correlation is present only when a move is supplied, and out-of-window
     signals are counted rather than assumed related
  4. the role gate holds: a trader is refused, an admin is not
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.safe_agent_platform as sp
from api.auth import TokenPayload, get_current_user

AT = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)


def _client(role: str = "admin", monkeypatch: pytest.MonkeyPatch | None = None) -> TestClient:
    app = FastAPI()
    app.include_router(sp.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="op", role=role)
    if monkeypatch is not None:

        async def _no_limit(_user: TokenPayload) -> None:
            return None

        monkeypatch.setattr(sp, "_enforce_rate_limit", _no_limit)
    return TestClient(app)


def _payload(**overrides: object) -> dict:
    body = {
        "symbol": "XAUUSD",
        "thesis": "Real yields are falling while the dollar stalls, so the metal grinds higher.",
        "counter_thesis": "Positioning is already long and the move is three weeks old; a squeeze lower is as likely.",
        "depth": "plain",
        "supporting": [
            {
                "claim": "Ten-year real yield fell 18bp this week",
                "source": "Treasury par yield curve, 2026-11-02 close",
                "quality": "measured",
                "observed_at": AT.isoformat(),
            }
        ],
        "opposing": [
            {
                "claim": "Managed-money net length at a 14-month high",
                "source": "CFTC disaggregated report, 2026-10-28",
                "quality": "reported",
            }
        ],
        "assumptions": ["The Fed does not surprise hawkish at the December meeting."],
        "missing": ["Options-implied skew for the December expiry"],
        "what_would_change_it": ["A real-yield print above 2.1% would void the thesis."],
    }
    body.update(overrides)
    return body


def test_renders_the_argument_at_the_requested_depth(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _client(monkeypatch=monkeypatch).post("/api/safe-platform/supervisor/trade-argument", json=_payload())

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["depth"] == "plain"
    assert body["rendered"]
    assert body["analysis"]["symbol"] == "XAUUSD"
    assert body["actionable"] is False
    assert body["side_effects"] == "none"
    assert body["correlation"] is None
    assert body["requested_by"] == "op"


def test_the_same_request_at_two_depths_renders_differently(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch=monkeypatch)
    plain = client.post("/api/safe-platform/supervisor/trade-argument", json=_payload(depth="plain")).json()
    standard = client.post("/api/safe-platform/supervisor/trade-argument", json=_payload(depth="standard")).json()

    assert plain["rendered"] != standard["rendered"]
    # Same reasoning underneath: the register changes the words, not the verdict.
    # (The analysis carries its own generated-at stamp, so the stable fields are
    # compared rather than the whole dict.)
    assert plain["analysis"]["symbol"] == standard["analysis"]["symbol"]
    assert plain["analysis"]["actionable"] is False
    assert plain["analysis"]["reasoning"]["thesis"] == standard["analysis"]["reasoning"]["thesis"]
    assert plain["analysis"]["reasoning"]["counter_thesis"] == standard["analysis"]["reasoning"]["counter_thesis"]
    assert plain["analysis"]["reasoning"]["confidence"] == standard["analysis"]["reasoning"]["confidence"]


def test_an_unknown_depth_is_refused_not_defaulted(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _client(monkeypatch=monkeypatch).post(
        "/api/safe-platform/supervisor/trade-argument", json=_payload(depth="loud")
    )

    assert response.status_code == 400
    assert "depth" in response.json()["detail"]


def test_correlation_counts_signals_outside_the_window(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _payload(
        move={"at": AT.isoformat(), "change": 1.4},
        signals=[
            {
                "domain": "macro",
                "label": "CPI print landed 20 minutes before the move",
                "at": (AT - timedelta(minutes=10)).isoformat(),
                "direction": 1,
                "source": "BLS release",
            },
            {
                "domain": "news",
                "label": "A headline from two days ago",
                "at": (AT - timedelta(days=2)).isoformat(),
                "direction": 1,
                "source": "wire",
            },
        ],
    )
    body = _client(monkeypatch=monkeypatch).post("/api/safe-platform/supervisor/trade-argument", json=payload).json()

    assert body["correlation"]["symbol"] == "XAUUSD"
    assert body["correlation"]["out_of_window"] == 1
    # The signal inside the 900 s window is kept and sorted, not counted as related:
    # `caveat` says the sharing of a window is a fact about timestamps, not a cause.
    assert len(body["correlation"]["aligned"]) == 1
    assert "timestamps" in body["correlation"]["caveat"]


def test_incomplete_argument_is_refused_with_the_caller_s_own_word(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _client(monkeypatch=monkeypatch).post(
        "/api/safe-platform/supervisor/trade-argument", json=_payload(counter_thesis="   ")
    )

    # A whitespace-only counter-thesis passes the request model's `min_length`
    # (three characters) and is refused by `analyse_trade`, which names the
    # missing half rather than building the debate first and failing inside it.
    assert response.status_code == 400
    assert "counter" in response.json()["detail"].lower()


def test_a_trader_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _client(role="trader", monkeypatch=monkeypatch).post(
        "/api/safe-platform/supervisor/trade-argument", json=_payload()
    )

    assert response.status_code == 403
