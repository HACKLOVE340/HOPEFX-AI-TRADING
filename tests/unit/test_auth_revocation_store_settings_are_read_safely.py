# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Two small auth settings readers whose failure modes matter.

* `_TokenBlacklist._redacted` is what reaches log lines and readiness messages
  for the revocation store's Redis URL. A password in that URL -- the env
  password or an ACL user's inline one -- must never survive it.
* `_rotation_grace_seconds` sets how long a just-rotated refresh token may be
  re-presented. Zero or negative disables the window (strict single use); a
  value that is not a number must fall back to the documented default and say
  so, never raise in the refresh path and never become an unbounded window.
"""

from __future__ import annotations

import pytest

from auth.service import _ROTATION_GRACE_DEFAULT_SECONDS, _rotation_grace_seconds, _TokenBlacklist

pytestmark = pytest.mark.unit


class TestTheRedisTargetIsRedacted:
    def test_the_env_password_is_masked(self, monkeypatch) -> None:
        monkeypatch.setenv("REDIS_PASSWORD", "s3cr3t-pass")  # pragma: allowlist secret
        out = _TokenBlacklist._redacted("redis://:s3cr3t-pass@cache:6379/0")  # pragma: allowlist secret
        assert "s3cr3t-pass" not in out
        assert out.endswith("@cache:6379/0")

    def test_an_inline_acl_credential_is_masked_without_the_env_password(self, monkeypatch) -> None:
        monkeypatch.delenv("REDIS_PASSWORD", raising=False)
        out = _TokenBlacklist._redacted("rediss://svc:inline-pw@redis.internal:6380/2")  # pragma: allowlist secret
        assert "inline-pw" not in out
        assert out == "rediss://svc:***@redis.internal:6380/2"

    def test_a_url_without_credentials_is_unchanged(self, monkeypatch) -> None:
        monkeypatch.delenv("REDIS_PASSWORD", raising=False)
        assert _TokenBlacklist._redacted("redis://cache:6379/0") == "redis://cache:6379/0"


class TestTheRotationGraceWindow:
    def test_unset_is_the_documented_default(self, monkeypatch) -> None:
        monkeypatch.delenv("REFRESH_ROTATION_GRACE_SECONDS", raising=False)
        assert _rotation_grace_seconds() == _ROTATION_GRACE_DEFAULT_SECONDS

    @pytest.mark.parametrize(("raw", "expected"), [("0", 0.0), ("-5", 0.0), ("12.5", 12.5)])
    def test_a_number_is_used_and_never_negative(self, monkeypatch, raw, expected) -> None:
        monkeypatch.setenv("REFRESH_ROTATION_GRACE_SECONDS", raw)
        assert _rotation_grace_seconds() == expected

    def test_a_non_number_falls_back_to_the_default_and_says_so(self, monkeypatch, caplog) -> None:
        monkeypatch.setenv("REFRESH_ROTATION_GRACE_SECONDS", "forever")
        with caplog.at_level("WARNING", logger="auth.service"):
            assert _rotation_grace_seconds() == _ROTATION_GRACE_DEFAULT_SECONDS
        assert "is not a number" in caplog.text
