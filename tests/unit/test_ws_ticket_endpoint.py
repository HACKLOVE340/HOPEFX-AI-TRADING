"""Tests for POST /api/ws/ticket single-use 30s WebSocket auth ticket endpoint (Directive 76)."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import auth as api_auth
from api import ws_live


def test_post_ws_ticket_requires_auth_and_issues_single_use_ticket() -> None:
    app = FastAPI()
    app.include_router(ws_live.router)

    with TestClient(app) as anon_client:
        unauth = anon_client.post("/api/ws/ticket")
        assert unauth.status_code == 401

    app.dependency_overrides[api_auth.get_current_user] = lambda: SimpleNamespace(sub="trader-7", role="trader")
    with TestClient(app) as client:
        resp = client.post("/api/ws/ticket")
        assert resp.status_code == 200
        body = resp.json()
        assert body["expires_in_s"] == 30
        ticket = body["ticket"]
        assert isinstance(ticket, str) and len(ticket) >= 16

        payload = ws_live._validate_ws_token(f"{ws_live._WS_TICKET_PREFIX}{ticket}")
        assert payload is not None
        assert payload["sub"] == "trader-7"
        assert payload["role"] == "trader"

        # Single-use: second validation fails closed.
        assert ws_live._validate_ws_token(f"{ws_live._WS_TICKET_PREFIX}{ticket}") is None
