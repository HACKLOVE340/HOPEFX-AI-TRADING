# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Gateway authentication must use the canonical access-token contract."""

from __future__ import annotations

import time

import jwt
import pytest
from fastapi import HTTPException

from api.gateway import APIGateway
from auth.jwt import JWT_AUDIENCE, JWT_ISSUER, _get_secret

pytestmark = [pytest.mark.unit]


@pytest.fixture
def gateway(monkeypatch):
    # Avoid Redis initialization and any network access; the token blacklist is
    # patched below to a deterministic local test double.
    monkeypatch.setattr("api.gateway._REDIS_AVAILABLE", False)
    monkeypatch.setattr("auth.service.is_access_token_revoked", lambda _jti: False)
    return APIGateway.__new__(APIGateway)


def _encode(**overrides) -> str:
    now = int(time.time())
    claims = {
        "sub": "user-123",
        "role": "user",
        "iat": now,
        "exp": now + 900,
        "jti": "test-jti",
        "type": "access",
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
    }
    claims.update(overrides)
    return jwt.encode(claims, _get_secret(), algorithm="HS256")


@pytest.mark.parametrize("missing", ["sub", "exp", "iat", "jti", "type", "iss", "aud"])
def test_missing_required_access_claim_is_denied(gateway, missing):
    claims = {
        "sub": "user-123",
        "role": "user",
        "iat": int(time.time()),
        "exp": int(time.time()) + 900,
        "jti": "test-jti",
        "type": "access",
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
    }
    claims.pop(missing)
    token = jwt.encode(claims, _get_secret(), algorithm="HS256")

    with pytest.raises(HTTPException) as denied:
        gateway._verify_token(token)
    assert denied.value.status_code == 401


@pytest.mark.parametrize(
    "claims",
    [
        {"exp": int(time.time()) - 1},
        {"type": "refresh"},
        {"iss": "untrusted-issuer"},
        {"aud": "another-service"},
    ],
    ids=["expired", "wrong-purpose", "wrong-issuer", "wrong-audience"],
)
def test_expired_or_wrong_context_token_is_denied(gateway, claims):
    with pytest.raises(HTTPException) as denied:
        gateway._verify_token(_encode(**claims))
    assert denied.value.status_code == 401


def test_revoked_access_token_is_denied(gateway, monkeypatch):
    monkeypatch.setattr("auth.service.is_access_token_revoked", lambda _jti: True)

    with pytest.raises(HTTPException) as denied:
        gateway._verify_token(_encode())
    assert denied.value.status_code == 401


def test_legacy_user_id_only_token_is_not_accepted(gateway):
    token = _encode(sub=None, user_id="legacy-user")
    with pytest.raises(HTTPException) as denied:
        gateway._verify_token(token)
    assert denied.value.status_code == 401


def test_gateway_issues_a_canonical_access_token(gateway, monkeypatch):
    monkeypatch.setattr("auth.service.is_access_token_revoked", lambda _jti: False)
    token = gateway.generate_token("user-123", "trader")

    assert gateway._verify_token(token, required_role="trader") is True
