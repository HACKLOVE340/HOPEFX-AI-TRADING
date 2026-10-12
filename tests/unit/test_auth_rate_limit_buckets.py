"""
Auth rate limiting: login and refresh must not share a bucket.

Owner's report, 2026-10-08: *"I can't even access the app when I logged in —
it logged me out back, doesn't give me a chance to login."*

Mechanism found: ``/api/auth/refresh`` called the same
``_check_ip_rate_limit`` as ``/api/auth/login`` (10 attempts / 60 s per IP,
one shared bucket). When the access token expires, every poller 401s at once
and each fires a silent refresh — a small refresh storm. That storm counted
against the LOGIN bucket, so the user was 429'd out of the login endpoint
("doesn't give me a chance to login"), and a 429'd refresh was read by the
frontend as "session gone" → logged out.

Token rotations are not credential guesses: they now have their own, much
higher bucket (REFRESH_RATE_LIMIT_REQUESTS, default 120/60s), and login keeps
its tight bucket. Also pinned here: the SameSite/Secure cookie helpers
(default lax — Strict silently dropped the refresh cookie in embedded previews
and after cross-site redirects, which is the other half of the logout loop).
"""

from __future__ import annotations

import uuid

import pytest
from fastapi import HTTPException

import auth.router as auth_router


@pytest.fixture(autouse=True)
def _clean_buckets(monkeypatch):
    # These are unit tests for bucket semantics. A real Redis server keeps
    # rate-limit keys beyond this module's process-local reset, so use the
    # deterministic in-memory fallback rather than sharing external test state.
    monkeypatch.setattr(auth_router, "_get_rl_redis", lambda: None)
    auth_router.reset_rate_limit_state()
    yield
    auth_router.reset_rate_limit_state()


def _raises_429(fn, *args, **kwargs) -> HTTPException:
    with pytest.raises(HTTPException) as exc_info:
        fn(*args, **kwargs)
    assert exc_info.value.status_code == 429
    return exc_info.value


@pytest.fixture
def fresh_ip():
    """A unique rate-limit key per test. Redis-backed windows (auth_rl:*) survive
    reset_rate_limit_state(), so fixed IPs made these tests depend on earlier runs."""
    return f"test-{uuid.uuid4().hex}"


class TestSeparateBuckets:
    def test_login_bucket_still_enforces_its_limit(self, monkeypatch, fresh_ip):
        monkeypatch.setenv("AUTH_RATE_LIMIT_REQUESTS", "10")
        monkeypatch.setenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", "60")
        for _ in range(10):
            auth_router._check_ip_rate_limit(fresh_ip, kind="login")
        exc = _raises_429(auth_router._check_ip_rate_limit, fresh_ip, kind="login")
        assert "login" in exc.detail

    def test_refresh_storm_does_not_lock_out_login(self, monkeypatch, fresh_ip):
        """The regression: exhausting the refresh bucket must not 429 login."""
        monkeypatch.setenv("AUTH_RATE_LIMIT_REQUESTS", "10")
        monkeypatch.setenv("REFRESH_RATE_LIMIT_REQUESTS", "5")
        monkeypatch.setenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", "60")

        # A refresh storm (token expiry → every poller 401s at once).
        for _ in range(5):
            auth_router._check_ip_rate_limit(fresh_ip, kind="refresh")
        _raises_429(auth_router._check_ip_rate_limit, fresh_ip, kind="refresh")

        # Login is a DIFFERENT bucket — the user can still log in.
        for _ in range(10):
            auth_router._check_ip_rate_limit(fresh_ip, kind="login")
        exc = _raises_429(auth_router._check_ip_rate_limit, fresh_ip, kind="login")
        assert "login" in exc.detail

    def test_login_lockout_does_not_block_refresh(self, monkeypatch, fresh_ip):
        monkeypatch.setenv("AUTH_RATE_LIMIT_REQUESTS", "3")
        monkeypatch.setenv("REFRESH_RATE_LIMIT_REQUESTS", "120")
        monkeypatch.setenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", "60")

        for _ in range(3):
            auth_router._check_ip_rate_limit(fresh_ip, kind="login")
        _raises_429(auth_router._check_ip_rate_limit, fresh_ip, kind="login")

        # Refresh still works — an expired access token can always be rotated.
        for _ in range(50):
            auth_router._check_ip_rate_limit(fresh_ip, kind="refresh")

    def test_default_kind_is_login(self, monkeypatch, fresh_ip):
        """Callers that do not name a kind get the tight login bucket."""
        monkeypatch.setenv("AUTH_RATE_LIMIT_REQUESTS", "2")
        monkeypatch.setenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", "60")
        auth_router._check_ip_rate_limit(fresh_ip)
        auth_router._check_ip_rate_limit(fresh_ip)
        _raises_429(auth_router._check_ip_rate_limit, fresh_ip)

    def test_buckets_are_per_ip(self, monkeypatch, fresh_ip):
        monkeypatch.setenv("AUTH_RATE_LIMIT_REQUESTS", "1")
        monkeypatch.setenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", "60")
        auth_router._check_ip_rate_limit(fresh_ip, kind="login")
        _raises_429(auth_router._check_ip_rate_limit, fresh_ip, kind="login")
        # A different IP is unaffected.
        auth_router._check_ip_rate_limit(f"{fresh_ip}-other", kind="login")


class TestCookieHelpers:
    def test_samesite_defaults_to_lax(self, monkeypatch):
        monkeypatch.delenv("AUTH_COOKIE_SAMESITE", raising=False)
        assert auth_router._cookie_samesite() == "lax"

    @pytest.mark.parametrize("value", ["strict", "STRICT", "none", "None"])
    def test_samesite_env_override(self, monkeypatch, value):
        monkeypatch.setenv("AUTH_COOKIE_SAMESITE", value)
        assert auth_router._cookie_samesite() == value.lower()

    def test_samesite_garbage_falls_back_to_lax(self, monkeypatch):
        monkeypatch.setenv("AUTH_COOKIE_SAMESITE", "bogus")
        assert auth_router._cookie_samesite() == "lax"

    def test_secure_forced_when_samesite_none(self, monkeypatch):
        """Browsers reject SameSite=None without Secure — asking for none
        must imply it, even in development."""
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("AUTH_COOKIE_SAMESITE", "none")
        assert auth_router._cookie_secure() is True

    def test_secure_follows_environment_otherwise(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("AUTH_COOKIE_SAMESITE", "lax")
        assert auth_router._cookie_secure() is False
        monkeypatch.setenv("APP_ENV", "production")
        assert auth_router._cookie_secure() is True
