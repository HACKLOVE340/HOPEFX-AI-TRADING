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
    """The in-memory path must never hold the secret in the clear.

    Scope narrowed 2026-11-18, on the owner's ruling on `CONFIG-STORE-WRITE-RESULT-DISCARDED`:
    this test used to pass `db_set` a `False` and still expect `_set_secret` to enrol the
    user, which is the behaviour rejected — "2FA must be durable or enrolment fails". What
    is still worth pinning is the *read* path: `_get_secret` prefers the store and falls
    back to `_secrets_mem`, so the fallback has to be ciphertext, and the encryption helper
    is what makes it so. The refusal is asserted by
    `test_a_refused_store_write_refuses_before_memory_is_touched` below, so the two tests
    between them cover both halves: durable-or-nothing, and never-plaintext.
    """
    from api import two_factor

    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "k" * 40)
    # No store row, accepted write: the fallback is what is under observation here.
    monkeypatch.setattr(two_factor, "db_get", lambda _key: None)
    monkeypatch.setattr("api.db_store.db_set", lambda *_args, **_kwargs: True)
    two_factor._secrets_mem.pop("user-1", None)
    try:
        two_factor._set_secret("user-1", "JBSWY3DPEHPK3PXP")
        assert two_factor._secrets_mem["user-1"] != "JBSWY3DPEHPK3PXP"
        assert two_factor._get_secret("user-1") == "JBSWY3DPEHPK3PXP"
    finally:
        two_factor._secrets_mem.pop("user-1", None)


@pytest.mark.unit
def test_a_refused_store_write_refuses_before_memory_is_touched(monkeypatch):
    """All three setters: durable write first, so a refusal leaves nothing behind.

    Each helper gets its own case because they fail differently. A secret left only in
    memory is an enrolment that silently expires at the next restart; an `_enabled_mem`
    entry is a user told 2FA is on who is not protected; a backup-code list is a set of
    recovery codes handed to the caller in the response body that will never be honoured.
    """
    from fastapi import HTTPException

    from api import two_factor

    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "k" * 40)
    asked: list[str] = []
    monkeypatch.setattr(two_factor, "db_get", lambda _key: None)

    def _refuse(key, _value, **_kw):
        asked.append(key)
        return False

    monkeypatch.setattr("api.db_store.db_set", _refuse)
    for attr in ("_secrets_mem", "_enabled_mem", "_backup_codes_mem"):
        getattr(two_factor, attr).pop("user-1", None)

    try:
        with pytest.raises(HTTPException) as secret:
            two_factor._set_secret("user-1", "JBSWY3DPEHPK3PXP")
        assert secret.value.status_code == 503
        assert "2FA secret" in secret.value.detail
        assert "user-1" not in two_factor._secrets_mem, "the secret was kept in memory anyway"

        with pytest.raises(HTTPException) as enabled:
            two_factor._set_enabled("user-1", True)
        assert enabled.value.status_code == 503
        assert "2FA activation" in enabled.value.detail
        assert "user-1" not in two_factor._enabled_mem

        # Removal is refused too, and says what it refused: a user who is told "disabled"
        # and then challenged at the next login has no way to know the write never landed.
        with pytest.raises(HTTPException) as removed:
            two_factor._set_enabled("user-1", False)
        assert "2FA removal" in removed.value.detail

        with pytest.raises(HTTPException) as codes:
            two_factor._set_backup_codes("user-1", ["AAAA-BBBB"])
        assert "backup codes" in codes.value.detail
        assert "user-1" not in two_factor._backup_codes_mem

        # Anti-vacuity: the refusals came from the store's verdict, not from an early bail.
        assert asked == [
            two_factor._KEY_SECRET.format("user-1"),
            two_factor._KEY_ENABLED.format("user-1"),
            two_factor._KEY_ENABLED.format("user-1"),
            two_factor._KEY_BACKUP.format("user-1"),
        ]
    finally:
        for attr in ("_secrets_mem", "_enabled_mem", "_backup_codes_mem"):
            getattr(two_factor, attr).pop("user-1", None)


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
