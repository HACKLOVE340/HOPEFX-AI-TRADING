# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Regression tests for the 2FA, JWT revocation, and CSRF security repairs."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt
import pytest
from fastapi import HTTPException


@pytest.mark.unit
def test_db_store_encrypts_totp_secret_values(monkeypatch):
    from api import db_store

    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "k" * 40)
    encoded = db_store._encode_value("2fa:secret:user-1", "JBSWY3DPEHPK3PXP")

    assert "JBSWY3DPEHPK3PXP" not in encoded
    assert db_store._decode_value("2fa:secret:user-1", encoded) == "JBSWY3DPEHPK3PXP"


@pytest.mark.unit
def test_db_store_refuses_totp_plaintext_without_key(monkeypatch):
    from api import db_store

    monkeypatch.delenv("CONFIG_ENCRYPTION_KEY", raising=False)
    with pytest.raises(RuntimeError, match="refusing plaintext storage"):
        db_store._encode_value("2fa:secret:user-1", "JBSWY3DPEHPK3PXP")


@pytest.mark.unit
def test_api_two_factor_memory_fallback_keeps_secret_encrypted(monkeypatch):
    from api import two_factor

    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "k" * 40)
    monkeypatch.setattr(two_factor, "db_set", lambda *_args, **_kwargs: False)
    two_factor._secrets_mem.pop("user-1", None)
    try:
        two_factor._set_secret("user-1", "JBSWY3DPEHPK3PXP")
        assert two_factor._secrets_mem["user-1"] != "JBSWY3DPEHPK3PXP"
        assert two_factor._get_secret("user-1") == "JBSWY3DPEHPK3PXP"
    finally:
        two_factor._secrets_mem.pop("user-1", None)


@pytest.mark.unit
def test_api_auth_rejects_when_revocation_status_is_unavailable(monkeypatch):
    from api.auth import _decode_token
    from auth.service import TokenRevocationUnavailable

    secret = "a" * 40
    monkeypatch.setenv("SECURITY_JWT_SECRET", secret)
    token = jwt.encode(
        {
            "sub": "user-1",
            "type": "access",
            "jti": "jti-unknown",
            "iat": int(datetime.now(timezone.utc).timestamp()),
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp()),
        },
        secret,
        algorithm="HS256",
    )
    with patch(
        "auth.service.is_access_token_revoked",
        side_effect=TokenRevocationUnavailable("redis unavailable"),
    ):
        with pytest.raises(HTTPException) as exc:
            _decode_token(token)

    assert exc.value.status_code == 503
    assert "temporarily unavailable" in str(exc.value.detail).lower()
