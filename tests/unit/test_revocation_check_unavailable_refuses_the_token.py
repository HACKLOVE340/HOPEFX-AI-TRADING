# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""A token whose revocation could not be checked is refused, not accepted.

``auth.jwt.decode_access_token`` is the access-token gate for GraphQL, the
WebSocket endpoints, the router-level auth hook and several security routes.
After the signature, claims and ``type`` pass, it asks
``auth.service.is_access_token_revoked`` whether the token's ``jti`` has been
revoked (logout, "sign out everywhere", superadmin session revocation).

That call used to sit inside ``except ImportError: ...``. If ``auth.service``
could not be imported — or an ``ImportError`` escaped the check — the
revocation check was skipped and the token was returned as valid: a revoked
token was accepted precisely when the revocation machinery was broken.

The gate now raises ``jwt.InvalidTokenError`` in that case, the same exception
family every caller already maps to 401 / ``AUTH_FAILED``.
"""

from __future__ import annotations

import sys
import uuid

import jwt
import pytest

pytestmark = [pytest.mark.unit]

_SECRET = "revocation-unavailable-test-secret-0123456789abcdef"  # pragma: allowlist secret


class _FakeRedis:
    """A shared revocation store that answers: only keys it was given exist."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    def setex(self, key, _ttl, val):
        self.store[key] = val

    def exists(self, key):
        return 1 if key in self.store else 0

    def ping(self):
        return True


@pytest.fixture
def jwt_mod(monkeypatch):
    monkeypatch.setenv("SECURITY_JWT_SECRET", _SECRET)
    import auth.jwt as mod

    return mod


@pytest.fixture
def answering_store(monkeypatch):
    """Give the real ``_TokenBlacklist`` a reachable shared store."""
    from auth import service

    fake = _FakeRedis()
    monkeypatch.setattr(service._blacklist, "_redis", fake)
    monkeypatch.setattr(service._blacklist, "_try_connect", lambda *a, **k: None)
    return service, fake


def _token(jwt_mod, jti: str) -> str:
    return jwt_mod.create_access_token({"sub": "alice", "role": "starter", "jti": jti})


def test_a_valid_unrevoked_token_is_accepted(jwt_mod, answering_store):
    """Control: with the check importable and the token not revoked, it passes."""
    jti = uuid.uuid4().hex
    payload = jwt_mod.decode_access_token(_token(jwt_mod, jti))
    assert payload["sub"] == "alice"
    assert payload["jti"] == jti


def test_a_revoked_token_is_refused(jwt_mod, answering_store):
    service, fake = answering_store
    jti = uuid.uuid4().hex
    fake.store[f"revoked:{jti}"] = "1"
    assert service.is_access_token_revoked(jti) is True

    with pytest.raises(jwt.InvalidTokenError, match="revoked"):
        jwt_mod.decode_access_token(_token(jwt_mod, jti))


def test_an_unimportable_revocation_module_refuses_the_token(jwt_mod, answering_store, monkeypatch):
    """``auth.service`` cannot be imported: the token must NOT be accepted."""
    token = _token(jwt_mod, uuid.uuid4().hex)
    # Prove the token is otherwise good before breaking the import.
    assert jwt_mod.decode_access_token(token)["sub"] == "alice"

    monkeypatch.setitem(sys.modules, "auth.service", None)
    with pytest.raises(ImportError):
        import auth.service  # noqa: F401  — confirms the import really fails

    with pytest.raises(jwt.InvalidTokenError, match="revocation check unavailable"):
        jwt_mod.decode_access_token(token)


def test_an_import_error_from_inside_the_check_refuses_the_token(jwt_mod, answering_store, monkeypatch):
    """An ``ImportError`` escaping ``is_access_token_revoked`` is not a pass either."""
    service, _ = answering_store
    token = _token(jwt_mod, uuid.uuid4().hex)

    def _broken(_jti):
        raise ImportError("redis client missing")

    monkeypatch.setattr(service, "is_access_token_revoked", _broken)
    with pytest.raises(jwt.InvalidTokenError, match="revocation check unavailable"):
        jwt_mod.decode_access_token(token)


def test_the_refusal_is_the_exception_family_callers_already_catch(jwt_mod, answering_store, monkeypatch):
    """Callers catch ``jwt.PyJWTError`` / ``InvalidTokenError`` and answer 401;
    anything else would surface as a 500 instead of a refusal."""
    token = _token(jwt_mod, uuid.uuid4().hex)
    monkeypatch.setitem(sys.modules, "auth.service", None)
    with pytest.raises(jwt.PyJWTError) as excinfo:
        jwt_mod.decode_access_token(token)
    assert not isinstance(excinfo.value, ImportError)
    assert excinfo.value.__cause__ is None
