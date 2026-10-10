# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_auth_cookie_policy_hybrid.py
============================================
The SameSite/Secure policy for auth cookies, as merged from two branches.

Policy under test (``auth/router.py::_cookie_flags``):

* An explicit ``AUTH_COOKIE_SAMESITE`` always wins.
* Otherwise, a request that arrived over HTTPS (directly, via
  ``X-Forwarded-Proto``, or through a known HTTPS preview-proxy host such as
  ``*.e2b.app``) gets ``SameSite=None``. Browsers only accept ``None`` with
  ``Secure``, so it is forced on.
* Everywhere else gets the ``lax`` default.
* ``Secure`` comes from ``_cookies_require_secure()`` only; it is never
  computed inline at a call site.
"""

from __future__ import annotations

import pytest
from starlette.requests import Request

from auth import router as auth_router


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in ("AUTH_COOKIE_SAMESITE", "APP_ENV", "ENVIRONMENT"):
        monkeypatch.delenv(name, raising=False)


def _request(*, scheme: str = "http", host: str = "localhost:8000", headers: dict | None = None) -> Request:
    raw = [(b"host", host.encode())]
    for key, value in (headers or {}).items():
        raw.append((key.lower().encode(), value.encode()))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/auth/refresh",
        "scheme": scheme,
        "headers": raw,
        "query_string": b"",
        "server": ("localhost", 8000),
        "client": ("127.0.0.1", 50000),
    }
    return Request(scope)


class TestDirectHttp:
    def test_development_direct_http_is_lax_and_not_secure(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "development")
        assert auth_router._cookie_flags(_request()) == (False, "lax")

    def test_production_direct_http_is_lax_but_secure(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "production")
        assert auth_router._cookie_flags(_request()) == (True, "lax")


class TestProxiedHttps:
    def test_https_scheme_gets_none_and_secure(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "development")
        assert auth_router._cookie_flags(_request(scheme="https")) == (True, "none")

    def test_forwarded_proto_https_gets_none_and_secure(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "development")
        req = _request(headers={"X-Forwarded-Proto": "https"})
        assert auth_router._cookie_flags(req) == (True, "none")

    def test_e2b_preview_host_gets_none_and_secure(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "development")
        req = _request(host="8000-sandbox123.e2b.app")
        assert auth_router._cookie_flags(req) == (True, "none")

    def test_unrelated_host_is_not_treated_as_https(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "development")
        req = _request(host="evil-e2b.app.example.com")
        assert auth_router._cookie_flags(req) == (False, "lax")


class TestExplicitOverride:
    def test_explicit_strict_wins_over_https_upgrade(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("AUTH_COOKIE_SAMESITE", "strict")
        assert auth_router._cookie_flags(_request(scheme="https")) == (True, "strict")

    def test_explicit_none_on_direct_http_forces_secure(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("AUTH_COOKIE_SAMESITE", "none")
        assert auth_router._cookie_flags(_request()) == (True, "none")

    def test_invalid_explicit_value_falls_back_to_lax(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("AUTH_COOKIE_SAMESITE", "sometimes")
        assert auth_router._cookie_flags(_request()) == (False, "lax")


class TestSecureNeverInline:
    def test_none_always_implies_secure_in_every_environment(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "development")
        secure, samesite = auth_router._cookie_flags(_request(scheme="https"))
        assert samesite == "none"
        assert secure is True
