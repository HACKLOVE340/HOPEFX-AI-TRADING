# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""auth.router.validate_csrf_token: double-submit cookie rules.

A state-changing request needs the X-CSRF-Token header to equal the hopefx_csrf
cookie. Safe methods and the documented exempt paths pass without it.
"""

from __future__ import annotations

from starlette.requests import Request

from auth import router as router_mod

TOKEN = "t" * 43


def _request(method: str, path: str, *, cookie: str | None = None, header: str | None = None) -> Request:
    headers = []
    if cookie is not None:
        headers.append((b"cookie", f"{router_mod._CSRF_COOKIE_NAME}={cookie}".encode()))
    if header is not None:
        headers.append((b"x-csrf-token", header.encode()))
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "headers": headers,
        "query_string": b"",
        "scheme": "https",
        "server": ("testserver", 443),
    }
    return Request(scope)


def test_safe_methods_always_pass():
    for method in ("GET", "HEAD", "OPTIONS"):
        assert router_mod.validate_csrf_token(_request(method, "/api/trading/orders")) is True


def test_exempt_auth_paths_pass_without_a_token():
    assert router_mod.validate_csrf_token(_request("POST", "/api/auth/login")) is True
    assert router_mod.validate_csrf_token(_request("POST", "/api/auth/refresh")) is True


def test_auth_lookalike_paths_are_not_exempt():
    assert router_mod.validate_csrf_token(_request("POST", "/api/auth/login-evil")) is False
    assert router_mod.validate_csrf_token(_request("POST", "/api/auth/refresh-extra")) is False


def test_only_slash_delimited_webhook_children_use_a_prefix_exemption():
    assert router_mod.validate_csrf_token(_request("POST", "/api/webhooks/tradingview")) is True
    assert router_mod.validate_csrf_token(_request("POST", "/api/webhooksevil")) is False


def test_a_state_change_with_a_matching_cookie_and_header_passes():
    req = _request("POST", "/api/trading/orders", cookie=TOKEN, header=TOKEN)
    assert router_mod.validate_csrf_token(req) is True


def test_a_state_change_without_the_cookie_is_refused():
    req = _request("POST", "/api/trading/orders", header=TOKEN)
    assert router_mod.validate_csrf_token(req) is False


def test_a_state_change_without_the_header_is_refused():
    req = _request("POST", "/api/trading/orders", cookie=TOKEN)
    assert router_mod.validate_csrf_token(req) is False


def test_a_mismatched_header_is_refused():
    req = _request("DELETE", "/api/trading/orders/1", cookie=TOKEN, header="x" * 43)
    assert router_mod.validate_csrf_token(req) is False
