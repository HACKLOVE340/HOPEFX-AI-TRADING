# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""POST /api/ws/ticket issues a WebSocket ticket only to a signed-in caller.

The ticket is a credential: whoever holds one opens the live sockets as its
subject. The route named its token dependency ``_stats_caller()``, which Gate A's
source scan cannot recognise, so main's Gate A reported it as an unauthenticated
mutating route. This file pins the behaviour that matters (no token, a junk
token, a forged token and a Basic header are all 401, and no ticket is issued) and
that Gate A now sees the route as authenticated.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import auth as api_auth
from api import ws_live

REPO = Path(__file__).resolve().parents[2]


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(ws_live.router)
    return TestClient(app)


def test_the_ticket_dependency_is_the_access_token_check() -> None:
    assert ws_live._get_current_user_dep() is api_auth.get_current_user


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer not-a-token"},
        {"Authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.forged"},
        {"Authorization": "Basic dXNlcjpwYXNz"},
    ],
)
def test_no_valid_token_gets_no_ticket(headers: dict[str, str]) -> None:
    issued: list[str] = []
    real_issue = ws_live.issue_ws_ticket

    def recording_issue(*args, **kwargs):
        issued.append("issued")
        return real_issue(*args, **kwargs)

    ws_live.issue_ws_ticket = recording_issue
    try:
        with _client() as client:
            response = client.post("/api/ws/ticket", headers=headers)
    finally:
        ws_live.issue_ws_ticket = real_issue
    assert response.status_code == 401, response.text
    assert "ticket" not in response.text
    assert issued == []


def test_gate_a_sees_the_ticket_route_as_authenticated() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/ci/gate_a_auth_coverage.py"],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert "ws_live.py" not in result.stdout + result.stderr, result.stdout + result.stderr
    assert result.returncode == 0, result.stdout + result.stderr
