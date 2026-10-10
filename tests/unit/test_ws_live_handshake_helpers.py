"""WebSocket handshake helpers in api/ws_live.py.

These run before authentication, so every input is attacker-controlled. The
contract pinned here:

* a present Origin that is neither allow-listed nor same-origin is refused
  before accept (close code 4403), while a missing Origin (non-browser clients)
  still reaches the JWT gate;
* the bearer token travels in the subprotocol list, preferred over the query
  string, and the query-string fallback can be switched off;
* malformed handshake input never raises out of the helpers.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from api import ws_live


class _FakeWS:
    def __init__(self, headers=None, query=None, allowed=None, host="unknown"):
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}
        self.query_params = dict(query or {})
        self.app = SimpleNamespace(state=SimpleNamespace(allowed_origins=allowed or []))
        self.client = SimpleNamespace(host=host)
        self.closed: list[tuple[int, str]] = []

    async def close(self, code=1000, reason=""):
        self.closed.append((code, reason))


# ── Origin ────────────────────────────────────────────────────────────────


def test_missing_origin_is_allowed_so_non_browser_clients_reach_the_jwt_gate():
    assert ws_live._ws_origin_allowed(_FakeWS(allowed=["https://app.example"])) is True


def test_allow_listed_origin_is_accepted():
    ws = _FakeWS(headers={"origin": "https://app.example"}, allowed=["https://app.example"])
    assert ws_live._ws_origin_allowed(ws) is True


def test_same_origin_is_accepted_when_host_matches():
    ws = _FakeWS(
        headers={"origin": "https://ops.example", "host": "ops.example"},
        allowed=["https://app.example"],
    )
    assert ws_live._ws_origin_allowed(ws) is True


def test_foreign_origin_is_refused_when_an_allow_list_is_configured():
    ws = _FakeWS(headers={"origin": "https://evil.example", "host": "ops.example"}, allowed=["https://app.example"])
    assert ws_live._ws_origin_allowed(ws) is False


def test_no_allow_list_does_not_block_local_development():
    ws = _FakeWS(headers={"origin": "http://localhost:5173"}, allowed=[])
    assert ws_live._ws_origin_allowed(ws) is True


@pytest.mark.asyncio
async def test_rejected_origin_is_closed_before_accept_with_4403():
    ws = _FakeWS(headers={"origin": "https://evil.example", "host": "ops.example"}, allowed=["https://app.example"])
    assert await ws_live._reject_ws_bad_origin(ws) is True
    assert ws.closed == [(4403, "origin_not_allowed")]


@pytest.mark.asyncio
async def test_allowed_origin_is_not_closed():
    ws = _FakeWS(headers={"origin": "https://app.example"}, allowed=["https://app.example"])
    assert await ws_live._reject_ws_bad_origin(ws) is False
    assert ws.closed == []


@pytest.mark.asyncio
async def test_safe_close_ignores_an_already_closed_socket():
    class _Closed:
        async def close(self, **_):
            raise RuntimeError("already closed")

    await ws_live._safe_ws_close(_Closed(), code=1011, reason="bye")  # must not raise


# ── Subprotocol and token ─────────────────────────────────────────────────


def test_subprotocol_is_echoed_when_offered():
    ws = _FakeWS(headers={"sec-websocket-protocol": f"{ws_live.WS_AUTH_SUBPROTOCOL}, abc.def"})
    assert ws_live.ws_accept_subprotocol(ws) == ws_live.WS_AUTH_SUBPROTOCOL


def test_subprotocol_is_not_echoed_when_not_offered():
    assert ws_live.ws_accept_subprotocol(_FakeWS(headers={"sec-websocket-protocol": "chat"})) is None
    assert ws_live.ws_accept_subprotocol(_FakeWS()) is None


def test_token_is_read_from_the_subprotocol_list_first():
    ws = _FakeWS(
        headers={"sec-websocket-protocol": f"{ws_live.WS_AUTH_SUBPROTOCOL}, header-token"},
        query={"token": "query-token"},
    )
    assert ws_live.ws_auth_token(ws) == "header-token"


def test_query_token_is_still_accepted_as_a_deprecated_fallback(monkeypatch):
    monkeypatch.delenv("WS_ALLOW_QUERY_TOKEN", raising=False)
    assert ws_live.ws_auth_token(_FakeWS(query={"token": "legacy"}, host="10.0.0.5")) == "legacy"


def test_query_token_can_be_refused_outright(monkeypatch):
    monkeypatch.setenv("WS_ALLOW_QUERY_TOKEN", "false")
    assert ws_live.ws_auth_token(_FakeWS(query={"token": "legacy"})) is None


def test_no_token_anywhere_yields_none(monkeypatch):
    monkeypatch.delenv("WS_ALLOW_QUERY_TOKEN", raising=False)
    assert ws_live.ws_auth_token(_FakeWS()) is None


def test_validate_ws_token_rejects_garbage_without_raising():
    assert ws_live._validate_ws_token("not-a-jwt") is None
    assert ws_live._validate_ws_token("Bearer not-a-jwt") is None
