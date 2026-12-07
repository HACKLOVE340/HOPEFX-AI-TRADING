"""`/mobile/api/v2/auth/refresh` re-minted credentials from ANY token signed with the secret.

It decoded the presented string with ``jwt.decode(token, secret, ["HS256"])``:
no ``type``, ``iss`` or ``aud`` check, no revocation, no session. A canonical
ACCESS token, a token minted for another audience, or a token carrying any
claims an attacker with the signing secret chose was turned into a fresh 24 h
access token and a 7-day refresh token for its ``sub``. A stolen access token
became a permanent credential through this route.

The platform's refresh token is not a JWT at all: it is an opaque string whose
hash is a ``UserSession`` row (``AuthService.refresh`` rotates it, revokes the
old session, checks expiry and that the user is active). The mobile route now
hands the presented token to that same service and returns what it issues.
Nothing else is accepted.
"""

from __future__ import annotations

import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

SECRET = "mobile-refresh-test-secret-at-least-32-characters"  # pragma: allowlist secret


class _Service:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def refresh(self, raw, ip_address="unknown", old_access_token=None):
        self.calls.append(raw)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.fixture
def mobile(monkeypatch):
    monkeypatch.setenv("SECURITY_JWT_SECRET", SECRET)
    monkeypatch.setenv("JWT_SECRET_KEY", SECRET)
    import auth.router as auth_router
    import mobile.api_v2 as m

    def install(service):
        monkeypatch.setattr(auth_router, "_auth_service", service)

    srv = m.MobileAPIServer(jwt_secret=SECRET)
    return TestClient(srv.app), srv, install


def _jwt(**claims):
    now = int(time.time())
    payload = {"sub": "victim", "iat": now, "exp": now + 600, **claims}
    return jwt.encode(payload, SECRET, algorithm="HS256")


def _refresh(client, token):
    return client.post("/api/v2/auth/refresh", json={"refresh_token": token})


def _forged_tokens(srv):
    from auth.jwt import JWT_AUDIENCE, JWT_ISSUER, create_access_token

    return {
        "canonical access token": create_access_token({"sub": "victim", "role": "trader"}),
        "other audience": _jwt(type="refresh", iss=JWT_ISSUER, aud="someone-else", jti=str(uuid.uuid4())),
        "forged refresh-shaped claims": _jwt(
            type="refresh", iss=JWT_ISSUER, aud=JWT_AUDIENCE, jti=str(uuid.uuid4()), role="superadmin"
        ),
        "bare sub": _jwt(),
        "legacy user_id claim": _jwt(sub=None, user_id="victim"),
        "mobile-minted token": srv._generate_token("victim", expires_hours=168),
    }


@pytest.mark.parametrize(
    "kind",
    [
        "canonical access token",
        "other audience",
        "forged refresh-shaped claims",
        "bare sub",
        "legacy user_id claim",
        "mobile-minted token",
    ],
)
def test_a_token_that_is_not_a_live_refresh_session_is_refused(mobile, kind):
    client, srv, install = mobile
    service = _Service((False, "Invalid or expired refresh token", None))
    install(service)
    token = _forged_tokens(srv)[kind]
    r = _refresh(client, token)
    assert r.status_code == 401, (kind, r.status_code, r.text[:200])
    assert "access_token" not in r.text
    assert service.calls == [token], "the presented token was not checked against the session store"


def test_a_genuine_refresh_token_is_rotated_by_the_auth_service(mobile):
    client, _, install = mobile
    issued = {"access_token": "A2", "refresh_token": "R2", "token_type": "bearer", "expires_in": 900}
    service = _Service((True, "Token refreshed", issued))
    install(service)
    r = _refresh(client, "opaque-refresh-1")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["access_token"], body["refresh_token"], body["expires_in"]) == ("A2", "R2", 900)
    assert service.calls == ["opaque-refresh-1"]


def test_the_token_is_not_accepted_in_the_query_string(mobile):
    """The refresh credential must not be read from the URL (access logs)."""
    client, _, install = mobile
    service = _Service((True, "Token refreshed", {"access_token": "A", "refresh_token": "R", "expires_in": 1}))
    install(service)
    r = client.post("/api/v2/auth/refresh", params={"refresh_token": "opaque-refresh-1"})
    assert r.status_code == 422, r.text
    assert service.calls == []


def test_no_auth_service_refuses_rather_than_minting(mobile):
    client, srv, install = mobile
    install(None)
    r = _refresh(client, _forged_tokens(srv)["bare sub"])
    assert r.status_code == 503, r.text
    assert "access_token" not in r.text


def test_an_unavailable_revocation_store_refuses(mobile):
    from auth.service import TokenRevocationUnavailable

    client, _, install = mobile
    install(_Service(TokenRevocationUnavailable("redis down")))
    r = _refresh(client, "opaque-refresh-1")
    assert r.status_code == 503, r.text
