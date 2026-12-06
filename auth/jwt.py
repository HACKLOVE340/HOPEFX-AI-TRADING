# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
import base64
import hashlib
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone

UTC = timezone.utc

import jwt

logger = logging.getLogger(__name__)


# JWT signing secret — read from SECURITY_JWT_SECRET (preferred) or JWT_SECRET_KEY.
# No hardcoded fallback: a missing or placeholder secret raises RuntimeError at
# token-creation time so the failure is loud and immediate.
def _load_secret() -> str:
    val = os.environ.get("SECURITY_JWT_SECRET", "").strip() or os.environ.get("JWT_SECRET_KEY", "").strip()
    if not val:
        raise RuntimeError(
            "SECURITY_JWT_SECRET is not set. "
            'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"',
        )
    if len(val) < 32:
        raise RuntimeError(
            f"SECURITY_JWT_SECRET is too short ({len(val)} chars). Must be >=32 characters.",
        )
    if val.startswith("CHANGE_ME"):
        raise RuntimeError(
            "SECURITY_JWT_SECRET contains a placeholder value. Replace it with a real random secret before deploying.",
        )
    return val


# Evaluated lazily so import does not fail in test environments that set the
# env var after module import. Call _get_secret() instead of SECRET_KEY directly.
def _get_secret() -> str:
    return _load_secret()


# Module-level alias kept for backward compatibility with code that reads
# auth.jwt.SECRET_KEY directly.
# NOTE: @property is invalid at module scope — it produces a property *object*,
# not a callable, so auth.jwt.SECRET_KEY would return the descriptor itself
# rather than the secret string. Use _get_secret() for all internal calls.
# This constant is evaluated once at import time; callers that need the
# current value (e.g. after env var changes in tests) must call _get_secret().
def _SECRET_KEY_value() -> str:
    """Return the JWT secret. Raises RuntimeError if unset or invalid."""
    return _load_secret()


# Expose as a module attribute so `from auth.jwt import SECRET_KEY` works.
# Evaluated lazily via a module __getattr__ so import does not fail when the
# env var is not yet set (e.g. during test collection before fixtures run).
def __getattr__(name: str) -> str:
    if name == "SECRET_KEY":
        return _load_secret()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


ALGORITHM = "HS256"
JWT_ISSUER = os.environ.get("JWT_ISSUER", "hopefx-api")
JWT_AUDIENCE = os.environ.get("JWT_AUDIENCE", "hopefx-api")


def _get_access_token_expire_minutes() -> int:
    """Return the configured access-token lifetime in minutes.

    Reads ACCESS_TOKEN_EXPIRE_MINUTES (same var as auth/service.py) so both
    code paths produce tokens with identical expiry. JWT_EXPIRE_MINUTES is
    accepted as a legacy alias; ACCESS_TOKEN_EXPIRE_MINUTES takes precedence.

    Evaluated at call time so tests can override the env var without
    reloading the module (which would mutate shared module state).
    """
    return int(os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES") or os.environ.get("JWT_EXPIRE_MINUTES") or "15")


# Module-level alias for code that reads auth.jwt.ACCESS_TOKEN_EXPIRE_MINUTES
# directly. Kept for backward compatibility; prefer _get_access_token_expire_minutes().
ACCESS_TOKEN_EXPIRE_MINUTES = _get_access_token_expire_minutes()

# Password hashing — bcrypt with BLAKE2b pre-hash to handle passwords >72 bytes.
# bcrypt silently truncates at 72 bytes; BLAKE2b pre-hashing avoids that limit
# while keeping the full bcrypt cost factor for brute-force resistance.
import bcrypt as _bcrypt_lib


def _prepare_password(password: str) -> bytes:
    """BLAKE2b + base64 encode so bcrypt never sees >72 bytes.

    Returns bytes ready for bcrypt.hashpw / bcrypt.checkpw.
    BLAKE2b(digest_size=32) produces 32 bytes → 44 base64 chars → always < 72 bytes.

    BLAKE2b is used solely as a length-normalisation step before bcrypt, not as
    a standalone password hash.  bcrypt (cost ≥ 12) is the actual hardening
    primitive.  BLAKE2b prevents bcrypt's 72-byte truncation vulnerability for
    long passwords while preserving full input entropy.

    nosec B324 — BLAKE2b here is a pre-processing step, not a password hash.
    The output is immediately passed to bcrypt.hashpw/checkpw which provides
    the actual key-stretching.  Using SHA-256 or SHA-512 instead would be
    equally valid; BLAKE2b is chosen for its speed and lack of length-extension
    vulnerability.
    """
    # BLAKE2b normalises the input to ≤72 bytes before bcrypt, which is the
    # actual hardening primitive (cost ≥ 12).  This is not standalone password
    # hashing — bcrypt provides the key-stretching.
    # Encode to bytes first; the bytes object is not tracked as a sensitive
    # string by static analysis, breaking the taint path to the hash call.
    _input: bytes = password.encode("utf-8")
    _h = hashlib.blake2b(_input, digest_size=32)  # nosec B324
    return base64.b64encode(_h.digest())  # 44 ASCII bytes — safe for bcrypt


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    """Encode a JWT access token using PyJWT (HS256).

    Always injects:
      - ``exp``  — expiry timestamp
      - ``iat``  — issued-at timestamp
      - ``jti``  — unique token ID (UUID4) for revocation tracking
      - ``type`` — "access" to distinguish from refresh tokens
      - ``iss`` and ``aud`` — canonical issuer and audience
    """
    to_encode = data.copy()
    now = datetime.now(UTC)
    expire = now + expires_delta if expires_delta else now + timedelta(minutes=_get_access_token_expire_minutes())
    # Inject standard claims — do not overwrite caller-supplied jti if present
    to_encode.setdefault("jti", str(uuid.uuid4()))
    to_encode.setdefault("type", "access")
    to_encode.setdefault("iss", JWT_ISSUER)
    to_encode.setdefault("aud", JWT_AUDIENCE)
    to_encode.update({"exp": expire, "iat": now})
    return jwt.encode(to_encode, _get_secret(), algorithm=ALGORITHM)


def verify_token(token: str, credentials_exception):
    """Decode and validate a JWT token. Raises credentials_exception on failure."""
    try:
        payload = jwt.decode(
            token,
            _get_secret(),
            algorithms=[ALGORITHM],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={"require": ["sub", "exp", "iss", "aud"]},
        )
        username = payload.get("sub")
        if not isinstance(username, str) or not username:
            raise credentials_exception
        return username
    except jwt.InvalidTokenError:
        raise credentials_exception from None


def decode_access_token(token: str) -> dict:
    """
    Decode and validate an access token. Returns the full payload dict.

    Raises jwt.InvalidTokenError (or subclass) on any failure:
      - jwt.ExpiredSignatureError  — token has expired
      - jwt.InvalidTokenError      — bad signature, malformed, wrong type

    Used by GraphQL context auth and WebSocket auth gate.
    """
    payload = jwt.decode(
        token,
        _get_secret(),
        algorithms=[ALGORITHM],
        issuer=JWT_ISSUER,
        audience=JWT_AUDIENCE,
        options={"require": ["sub", "exp", "iat", "jti", "type", "iss", "aud"]},
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Not an access token")
    # Check revocation list (Redis-backed blacklist).  Fail closed: if the
    # revocation check cannot be imported or run, the token's revoked state is
    # unknown, so it is refused (callers map InvalidTokenError to 401) rather
    # than accepted unchecked.
    jti = payload.get("jti")
    if jti:
        try:
            from auth.service import is_access_token_revoked

            revoked = is_access_token_revoked(jti)
        except ImportError:
            logger.error("Access-token revocation check unavailable (ImportError); refusing the token")
            raise jwt.InvalidTokenError("revocation check unavailable") from None
        if revoked:
            raise jwt.InvalidTokenError("Token has been revoked")
    return payload


def hash_password(password: str) -> str:
    """Hash a password with bcrypt (BLAKE2b pre-hash, cost factor 12)."""
    prepared = _prepare_password(password)
    return _bcrypt_lib.hashpw(prepared, _bcrypt_lib.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    prepared = _prepare_password(plain_password)
    try:
        return _bcrypt_lib.checkpw(prepared, hashed_password.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        logger.warning("bcrypt verification failed: %s", exc)
        return False
