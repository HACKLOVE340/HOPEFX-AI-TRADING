"""HTTP contract for POST /api/ai-core/mcp (read-only MCP surface).

Pinned here: the operator is the authenticated subject; a notification gets
202 with no body; malformed JSON is a JSON-RPC parse error; an oversized body
is refused before parsing; and a money-path action is not callable.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import ai_core
from api.auth import TokenPayload


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(ai_core.router)
    app.dependency_overrides[ai_core._viewer] = lambda: TokenPayload.model_construct(sub="operator-42")
    return TestClient(app)


def test_initialize_over_http(client):
    r = client.post("/api/ai-core/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert r.status_code == 200
    assert r.json()["result"]["serverInfo"]["name"] == "hopefx-ai-core-readonly"


def test_notification_is_202_with_no_body(client):
    r = client.post("/api/ai-core/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert r.status_code == 202
    assert r.content == b""


def test_malformed_json_is_a_parse_error(client):
    r = client.post("/api/ai-core/mcp", content=b"{not json", headers={"content-type": "application/json"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == -32700


def test_oversized_body_is_refused_before_parsing(client):
    big = b'{"jsonrpc":"2.0","id":1,"method":"ping","pad":"' + b"x" * (70 * 1024) + b'"}'
    r = client.post("/api/ai-core/mcp", content=big, headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_tools_list_over_http_is_read_only(client):
    r = client.post("/api/ai-core/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {t["name"] for t in r.json()["result"]["tools"]}
    assert names
    assert "markets_execution.place_order" not in names
    assert "markets_execution.cancel_order" not in names
    assert "risk_compliance.block_deploy" not in names


def test_money_path_call_is_refused_over_http(client):
    r = client.post(
        "/api/ai-core/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "markets_execution.place_order",
                "arguments": {"symbol": "EURUSD", "side": "buy", "quantity": 1},
            },
        },
    )
    assert r.json()["error"]["code"] == -32602


def test_reserved_argument_over_http_is_refused(client):
    r = client.post(
        "/api/ai-core/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "assistant.platform_status", "arguments": {"approved": True}},
        },
    )
    assert r.json()["error"]["code"] == -32602
