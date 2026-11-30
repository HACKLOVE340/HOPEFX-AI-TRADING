# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
AuthService — all authentication business logic.

Responsibilities:
- Password hashing (bcrypt via passlib)
- User registration with email verification token
- Login with brute-force protection (5 failures → 15-min lockout)
- JWT access token creation (short-lived, 15 min)
- Refresh token creation + DB storage (long-lived, 7 days)
- Token refresh (rotate refresh token on every use)
- Logout (revoke session row)
- Logout-all (revoke all sessions for user)
- Password reset flow
- 2FA setup + verification (pyotp TOTP)
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Final

UTC = timezone.utc

import jwt

logger = logging.getLogger(__name__)

# ── Access-token blacklist (Redis-backed, in-memory fallback) ─────────────────
# Stores jti (JWT ID) of revoked access tokens until their natural expiry.


class TokenRevocationUnavailable(RuntimeError):
    """Raised when a JWT's revocation status cannot be established safely."""


# The client-facing message for that state, in one place because five call sites
# raise it and an operator debugging a 503 should not have to guess which
# dependency is down. Fail-closed is deliberate (a token whose revocation status
# is unknown must not be accepted); a message that hides the reason is not.
AUTH_STORE_UNAVAILABLE_DETAIL = (
    "Authentication service temporarily unavailable: the token-revocation store "
    "cannot be reached, so a token's revocation status cannot be verified. "
    "Requests that cannot verify revocation are refused."
)


class _TokenBlacklist:
    """
    Thin wrapper around Redis for access-token revocation.

    Connection is attempted lazily on first use and retried at most once
    every _RETRY_INTERVAL_S seconds so a Redis restart is picked up without
    requiring an application restart. Revocation checks fail closed when the
    shared store cannot answer; process-local memory is only authoritative for
    JTIs this process already recorded.
    """

    _RETRY_INTERVAL_S: float = 30.0

    # The readiness probe is allowed to refresh a stale connection state more
    # eagerly than the request path — but not without limit, because probes run
    # every few seconds and a down Redis should not be dialled once per probe.
    _FORCE_MIN_INTERVAL_S: float = 2.0

    def __init__(self):
        self._redis = None
        self._mem: set = set()
        self._last_attempt: float = 0.0  # epoch of last connection attempt

    @staticmethod
    def _redacted(target: str) -> str:
        """*target* with any credential in it replaced, for logs and errors.

        A Redis URL may carry the password four ways, and this string reaches log lines and the
        readiness payload: `redis://:secret@host:6379/0`, the ACL user's `redis://user:secret@host`,  # pragma: allowlist secret -- placeholder examples, not credentials
        `redis://host:6379?password=secret` and `?auth=secret` (both accepted by redis-py, both
        emitted by managed providers), or the secret under a key no grammar names at all.

        The query-string forms are the ones this helper used to miss, so a deployment that pastes a
        managed connection string into `REDIS_URL` printed its credential to the application log
        while every `user:pass@` test passed. The final pass replaces any surviving occurrence of
        the configured `REDIS_PASSWORD` by value: it is the only one that can catch an unfamiliar
        parameter name, and it is exact — a substring of the secret in a host name is not a secret.
        """
        password = os.getenv("REDIS_PASSWORD")
        if password:
            target = target.replace(f":{password}@", ":***@")
        # A parameter, not userinfo: mask only the value, and only for the keys that mean
        # "credential", so `?password_policy=strict` keeps its readable value.
        target = re.sub(r"([?&](?:password|auth|token|secret)=)[^&\s]*", r"\1***", target)
        if password:
            target = target.replace(password, "***")
        if "://" in target and "@" in target.split("://", 1)[1]:
            scheme, _, rest = target.partition("://")
            creds, _, host = rest.rpartition("@")
            user = creds.split(":", 1)[0]
            target = f"{scheme}://{user}:***@{host}"
        return target

    @staticmethod
    def _connection_target() -> tuple[str, str | None]:
        """Where the revocation store is, and the URL to open it with.

        Returns ``(kind, url)``: ``("url", <url>)`` when ``REDIS_URL`` is set, or
        ``("host", None)`` when it is not.

        **Why the URL wins.** This class used to build its client from
        ``REDIS_HOST``/``REDIS_PORT``/``REDIS_PASSWORD`` alone and ignored
        ``REDIS_URL`` — the variable the rest of the platform reads (53 modules)
        and the only place a password is ever injected
        (``cache.redis_client.inject_redis_password``). On a deployment that sets
        ``REDIS_URL`` and not ``REDIS_HOST`` — a managed instance, a ``rediss://``
        TLS endpoint, a non-default database — the *authentication* path silently
        connected to ``localhost:6379``: a different Redis from every other
        component, or none at all, while the blacklist logged that it was
        connected.

        A URL that is set but unusable is an error, never a cue to try somewhere
        else: two pods must not disagree about which store holds revocations,
        because a revoked token seen by one and not the other is a token that
        still works (F-33).
        """
        raw_url = (os.getenv("REDIS_URL") or "").strip()
        if not raw_url:
            return "host", None
        # The URL may already carry a credential; if it does not, this is the one
        # implementation that adds one (and it does not raise on a schemeless URL).
        from cache.redis_client import inject_redis_password

        return "url", inject_redis_password(raw_url, os.getenv("REDIS_PASSWORD") or None)

    def _try_connect(self, force: bool = False):
        now = time.monotonic()
        if self._redis is not None:
            return  # already connected
        if force:
            if now - self._last_attempt < self._FORCE_MIN_INTERVAL_S:
                return
        elif now - self._last_attempt < self._RETRY_INTERVAL_S:
            return  # back-off: don't hammer a down Redis
        self._last_attempt = now
        # Initialised before the `try` so the failure branch can always name the
        # target it failed at: an exception raised while *resolving* the target
        # (an import error, an unreadable URL) used to leave `where` unbound and
        # turn the connect failure into an UnboundLocalError — an operator would
        # have been shown a NameError instead of "Redis is unreachable".
        where = "<no target resolved>"
        try:
            import redis as _redis_lib

            kind, url = self._connection_target()
            where = self._redacted(url) if url else "<REDIS_URL unset>"
            password = os.getenv("REDIS_PASSWORD") or None
            from redis_url import redis_url_with_password

            if kind == "url":
                if not url:
                    raise ValueError("REDIS_URL is set but empty after whitespace")
                client = _redis_lib.Redis.from_url(  # type: ignore[attr-defined]
                    redis_url_with_password(url),
                    password=None,  # already in the URL, or absent by configuration
                    socket_connect_timeout=0.5,
                    socket_timeout=1.0,  # cap ping/op time, not just TCP handshake
                    decode_responses=True,
                    retry_on_error=[],
                    retry=None,
                )
                where = self._redacted(url)
            else:
                host = os.getenv("REDIS_HOST", "localhost")
                port = int(os.getenv("REDIS_PORT", "6379"))
                client = _redis_lib.Redis(  # type: ignore[attr-defined]
                    host=host,
                    port=port,
                    password=password,
                    socket_connect_timeout=0.5,
                    socket_timeout=1.0,  # cap ping/op time, not just TCP handshake
                    decode_responses=True,
                    retry_on_error=[],
                    retry=None,
                )
                where = f"{host}:{port}"
            client.ping()
            self._redis = client
            logger.info(
                "Token blacklist: Redis connected at %s (%s)",
                where,
                "REDIS_URL" if kind == "url" else "REDIS_HOST/REDIS_PORT",
            )
        except Exception as exc:
            # Log the error detail at DEBUG — the traceback adds no actionable
            # information beyond the exception message itself.
            logger.debug("Token blacklist: Redis connect failed at %s: %s", where, exc)
            # Emit the WARNING once per retry window (i.e. only when we actually
            # attempted a connection, not when we skipped due to back-off).
            logger.warning(
                "Token blacklist: Redis unavailable — using in-memory fallback "
                "(not suitable for multi-process). Will retry in %.0fs.",
                self._RETRY_INTERVAL_S,
            )
            self._redis = None

    def revoke(self, jti: str, ttl_seconds: int) -> None:
        """Mark a token JTI as revoked for ttl_seconds.

        A shared-store write failure is not reported as success: local memory
        is retained for this process, then the caller is told that revocation
        is unavailable so it cannot claim a multi-worker logout that did not
        happen.
        """
        self._try_connect()
        if self._redis:
            try:
                self._redis.setex(f"revoked:{jti}", ttl_seconds, "1")
                return
            except Exception as exc:
                logger.error(
                    "Token revocation could not be written to the shared store (%s); "
                    "refusing to report the token as durably revoked",
                    exc,
                )
        self._mem.add(jti)
        raise TokenRevocationUnavailable("Token revocation state is unavailable; the token may still be active")

    def is_revoked(self, jti: str) -> bool:
        """Whether this JTI has been revoked.

        If Redis cannot answer, a JTI absent from process-local memory has an
        unknown revocation status. Returning ``False`` here would treat a token
        revoked by another worker as valid, so the check raises and callers
        must reject the request or surface a temporary authentication outage.
        """
        self._try_connect()
        if self._redis:
            try:
                return bool(self._redis.exists(f"revoked:{jti}"))
            except Exception as exc:
                logger.error(
                    "Could not check token revocation against the shared store (%s); "
                    "the token's revoked status is unknown, so the request is refused "
                    "rather than treated as valid",
                    exc,
                )
                if jti in self._mem:
                    return True
                raise TokenRevocationUnavailable("Token revocation state is unavailable; refusing the request") from exc
        if jti in self._mem:
            return True
        raise TokenRevocationUnavailable("Token revocation store is unavailable; refusing the request")

    def status(self) -> tuple[bool, str]:
        """Whether the shared store can answer a revocation check right now.

        Raises nothing: an unanswerable store is a *state to report*, and the
        request path is where that state becomes a refusal. Readiness calls this
        because the two must agree — while this returns ``False``, every
        authenticated request is refused (503), so a readiness probe that says
        ready is describing a platform that cannot serve anybody (F-33).
        """
        self._try_connect(force=True)
        if self._redis is None:
            return False, (
                "token revocation store unreachable — authenticated requests are "
                "refused while revocation status is unknown"
            )
        try:
            self._redis.exists(f"revoked:{uuid.uuid4().hex}")
        except Exception as exc:
            return False, f"token revocation store connected but not answering: {exc}"
        return True, "store reachable"


_blacklist = _TokenBlacklist()


def revocation_store_status() -> tuple[bool, str]:
    """Whether the shared token-revocation store can answer right now.

    The readiness probe for the auth path: ``False`` means every authenticated
    request is being refused, whatever the rest of the health surface says.
    """
    return _blacklist.status()


def revoke_access_token(jti: str, ttl_seconds: int) -> None:
    """Blacklist an access token by its JTI claim."""
    _blacklist.revoke(jti, ttl_seconds)


def is_access_token_revoked(jti: str) -> bool:
    """Return True if the access token has been explicitly revoked."""
    return _blacklist.is_revoked(jti)


# ── Constants ────────────────────────────────────────────────────────────────
# Access-token lifetime is the single source of truth in auth/jwt.py.
# Do NOT define a local ACCESS_TOKEN_EXPIRE_MINUTES constant here — it would
# diverge from jwt.py's _get_access_token_expire_minutes() which reads the
# same env var but with a different default (15 min vs the old 60 min here).
# All callers in this module use _access_token_expire_minutes() instead.
def _access_token_expire_minutes() -> int:
    """Delegate to auth.jwt for the single source of truth on token lifetime."""
    from auth.jwt import _get_access_token_expire_minutes as _jwt_expire

    return _jwt_expire()


REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))
from sqlalchemy import func

MAX_LOGIN_ATTEMPTS = int(os.getenv("MAX_LOGIN_ATTEMPTS", "5"))
LOCKOUT_MINUTES = int(os.getenv("LOCKOUT_MINUTES", "15"))
ALGORITHM = "HS256"

# When False (default in development), new accounts are auto-verified and the
# email-verification gate is skipped at login.  Set to True in production so
# users must click the verification link before they can log in.
_REQUIRE_EMAIL_VERIFICATION: bool = os.getenv(
    "REQUIRE_EMAIL_VERIFICATION",
    "true" if os.getenv("APP_ENV", "development").lower() == "production" else "false",
).lower() in ("1", "true", "yes")


def _get_secret() -> str:
    """Return the JWT signing secret.

    Delegates to ``auth.jwt._get_secret()`` — the single source of truth for
    env-var fallback order (SECURITY_JWT_SECRET → JWT_SECRET_KEY) and
    validation (length and placeholder guard).  Previously this function only
    read SECURITY_JWT_SECRET with no fallback, diverging from auth/jwt.py.
    """
    from auth.jwt import _get_secret as _jwt_get_secret

    return _jwt_get_secret()


def _hash_token(raw: str) -> str:
    """SHA-256 hash of a raw token for safe DB storage."""
    return hashlib.sha256(raw.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


# ── TOTP secret encryption at rest ────────────────────────────────────────
# Delegates to core/totp_secret_codec.py, the single codec for TOTP secrets.
# Writes use the KeyManager vault when the root key is persistent; reads accept
# the legacy CONFIG_ENCRYPTION_KEY Fernet format until the migration has run.


def encrypt_totp_secret(plain: str) -> str:
    """Encrypt a TOTP secret for database storage (refuses plaintext)."""
    from core.totp_secret_codec import encrypt_totp_secret as _encrypt

    return _encrypt(plain)


def decrypt_totp_secret(stored: str) -> str:
    """Decrypt a stored TOTP secret, refusing plaintext or invalid ciphertext."""
    from core.totp_secret_codec import decrypt_totp_secret as _decrypt

    return _decrypt(stored)


# ── Password hashing ─────────────────────────────────────────────────────────
# Delegate to auth.jwt which uses bcrypt (BLAKE2b pre-hash, cost 12).
# BLAKE2b normalises the input to ≤72 bytes before bcrypt to avoid bcrypt's
# silent 72-byte truncation for long passwords.
# A single implementation ensures the hash written at registration is always
# the same scheme verified at login — previously this module used pbkdf2_sha256
# while auth.jwt used bcrypt, causing "hash could not be identified" on login.
from auth.jwt import hash_password as hash_password
from auth.jwt import verify_password as verify_password

# ── Login timing: an unknown email must cost what a known one costs ─────────
#
# `login` returned as soon as the SELECT missed, so a registered address paid
# bcrypt at cost factor 12 and an unregistered one paid a failed lookup.
# Measured before this existed, twelve attempts each with a fresh user so the
# lockout never short-circuited bcrypt: 309.04 ms against 1.20 ms — a 257x gap
# (F144). Both branches already returned the same message, so the response gave
# nothing away and the clock gave away the whole customer list, with no
# credentials needed and no lockout counter to trip.
#
# The remedy is to do the same work either way: verify the supplied password
# against a fixed hash nobody can authenticate with.
# A hash input, never a credential: nothing authenticates against its digest.
_DUMMY_PASSWORD: Final[str] = "hopefx-timing-equalisation-placeholder"  # noqa: S105
_dummy_hash: str | None = None
_dummy_hash_lock = threading.Lock()


def _absorb_unknown_user_timing(password: str) -> None:
    """Spend a password verification on an email that does not exist.

    Computed on first use rather than at import: bcrypt at cost 12 is ~300 ms,
    and paying that in every process that merely imports this module — every
    test collection included — is a cost with no security value.

    The result is deliberately discarded. Nothing can authenticate against this
    hash, and the caller has already decided to refuse.
    """
    global _dummy_hash
    if _dummy_hash is None:
        with _dummy_hash_lock:
            if _dummy_hash is None:
                _dummy_hash = hash_password(_DUMMY_PASSWORD)
    try:
        verify_password(password, _dummy_hash)
    except Exception as exc:
        # Never let the equaliser change the outcome of a refusal it exists to
        # disguise. Logged at ERROR rather than swallowed: if this stops running
        # the side channel is back and nothing else would say so.
        logger.error("auth: timing equalisation failed: %s", exc)


# ── TOTP (2FA) ───────────────────────────────────────────────────────────────
try:
    import pyotp as _pyotp

    def generate_totp_secret() -> str:
        return _pyotp.random_base32()

    def get_totp_uri(secret: str, email: str) -> str:
        # `name` became keyword-only in pyotp 2.10, and the declared range
        # (`pyotp>=2.9.0,<3.0.0`) installs 2.12 — so the positional form raised
        # `TypeError: TOTP.provisioning_uri() takes 1 positional argument but 2
        # positional arguments (and 1 keyword-only argument) were given` on every
        # 2FA enrolment. Keyword form works on both sides of that line, which is why
        # the fix is here rather than a pin change.
        return _pyotp.totp.TOTP(secret).provisioning_uri(name=email, issuer_name="HOPEFX")

    def verify_totp(secret: str, code: str, *, user_id: str | None = None) -> bool:
        """Verify a TOTP code, refusing rather than raising on a broken secret.

        With ``user_id``, the accepted time step is claimed in ``auth.totp_replay``
        and a second use of that step by the same user is refused (TRB-10). Every
        ``AuthService`` call site passes it; without it the step is not recorded.

        Measured 2026-11-14: `pyotp.TOTP(secret)` raises for a secret that is not
        decodable base32 — `Error: Non-base32 digit found` for `'   '` or
        `'!!!!'`, `ValueError: Secrets must be at least 80 bits` for `''` — and
        `AuthService.login` calls this with no try/except around it. A corrupt or
        truncated `totp_secret` column therefore escaped `login()` as an
        exception: a 500 carrying a library error message, instead of a refusal
        and an audit row. It also meant the failure was neither counted against
        the lockout nor recorded as `invalid_2fa`.

        A secret that cannot be decoded cannot verify anything, so the honest
        answer is False — the same answer a wrong code gets. The distinction
        that matters is between "this code is wrong" and "this account's 2FA is
        broken", and both are refusals; logging at warning level preserves the
        second without turning it into a crash.
        """
        try:
            totp = _pyotp.TOTP(secret)
            if user_id is None:
                return bool(totp.verify(code, valid_window=1))
            import hmac as _hmac

            from auth.totp_replay import claim as _claim_step

            now_step = int(time.time()) // int(totp.interval)
            for offset in (0, -1, 1):
                step = now_step + offset
                if _hmac.compare_digest(str(totp.generate_otp(step)), str(code)):
                    return _claim_step(user_id, step, now_step)
            return False
        except Exception as exc:  # pyotp raises Error/ValueError/TypeError here
            logger.warning(
                "auth: TOTP secret unusable (%s) — refusing the code rather than raising: %s",
                type(exc).__name__,
                exc,
            )
            return False

except ImportError:

    def generate_totp_secret() -> str:
        return secrets.token_hex(20)

    def get_totp_uri(secret: str, email: str) -> str:
        return f"otpauth://totp/HOPEFX:{email}?secret={secret}&issuer=HOPEFX"

    def verify_totp(secret: str, code: str, *, user_id: str | None = None) -> bool:
        logger.warning("pyotp not installed — 2FA verification always fails")
        return False


# ── Refresh-rotation grace window ─────────────────────────────────────────────
# Rotation revokes the presented token and issues a new one — correct, and also
# the mechanism that logs a client out when two of its own callers race: the
# deduplicated REST refresher and the WebSocket handshake cannot see each
# other's in-flight request (F-46). Each rotation therefore remembers the pair
# it just issued for a short window; a replay of the *just-rotated* token inside
# that window gets the same pair back instead of a refusal.
#
# It deliberately does not weaken revocation: a token revoked without being
# rotated has no entry (logged in → logout → replay is still refused), the
# entries are per-process and time-boxed, and every path that revokes a user's
# sessions purges their entries first.

_ROTATION_GRACE_DEFAULT_SECONDS: Final[float] = 30.0


def _rotation_grace_seconds() -> float:
    """
    How long a just-rotated refresh token may be re-presented, read per call.

    Read at call time (not import time) so an operator or a test can change
    the window without reloading the module: ``REFRESH_ROTATION_GRACE_SECONDS=0``
    (or a negative value) disables the window and restores strict single-use
    rotation, where a second presentation of an already-rotated token is
    refused outright.
    """
    raw = os.getenv("REFRESH_ROTATION_GRACE_SECONDS")
    if raw is None:
        return _ROTATION_GRACE_DEFAULT_SECONDS
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        logger.warning(
            "REFRESH_ROTATION_GRACE_SECONDS=%r is not a number; using %s seconds",
            raw,
            _ROTATION_GRACE_DEFAULT_SECONDS,
        )
        return _ROTATION_GRACE_DEFAULT_SECONDS


_ROTATION_GRACE_MAX_ENTRIES: Final[int] = 2048
_rotation_grace: dict[str, tuple[float, str, dict]] = {}
_rotation_grace_lock = threading.Lock()


def _rotation_grace_put(token_hash: str, user_id: str, tokens: dict) -> None:
    """Remember the pair issued for a rotated token, for the grace window."""
    window = _rotation_grace_seconds()
    if window <= 0:
        return  # window disabled — strict single-use rotation
    now = time.monotonic()
    with _rotation_grace_lock:
        for stale in [k for k, (expires, _u, _t) in _rotation_grace.items() if expires <= now]:
            _rotation_grace.pop(stale, None)
        while len(_rotation_grace) >= _ROTATION_GRACE_MAX_ENTRIES:
            oldest = min(_rotation_grace.items(), key=lambda kv: kv[1][0])[0]
            _rotation_grace.pop(oldest, None)
        _rotation_grace[token_hash] = (now + window, user_id, tokens)


def _rotation_grace_get(token_hash: str) -> dict | None:
    """The pair issued for a just-rotated token, or None if the window has passed."""
    if _rotation_grace_seconds() <= 0:
        return None
    with _rotation_grace_lock:
        entry = _rotation_grace.get(token_hash)
        if entry is None:
            return None
        expires_at, _user_id, tokens = entry
        if expires_at <= time.monotonic():
            _rotation_grace.pop(token_hash, None)
            return None
        return dict(tokens)  # copy — callers must not mutate the cached pair


def _rotation_grace_purge(user_id: str) -> int:
    """Forget every pair issued to a user whose sessions were just revoked."""
    with _rotation_grace_lock:
        victims = [k for k, (_e, uid, _t) in _rotation_grace.items() if uid == user_id]
        for victim in victims:
            _rotation_grace.pop(victim, None)
    return len(victims)


class AuthService:
    """
    Stateless auth service. Requires a SQLAlchemy session_factory.
    All methods open their own short-lived sessions.

    Threading model
    ---------------
    All public methods are synchronous (blocking SQLAlchemy calls).
    Callers in async contexts **must** wrap calls with ``asyncio.to_thread()``:

        result = await asyncio.to_thread(service.register, email, username, password)

    ``auth/router.py`` already applies this pattern for all 16 call-sites.

    Migration path
    --------------
    Future work: migrate to async SQLAlchemy (``AsyncSession``) so the DB calls
    are native coroutines. Track in issue #async-auth-service.
    """

    def __init__(self, session_factory):
        self._sf = session_factory

    # ── Registration ─────────────────────────────────────────────────────────

    def register(
        self,
        email: str,
        username: str,
        password: str,
        role: str = "trader",
    ) -> tuple[bool, str, str | None]:
        """
        Create a new user account.

        Returns (success, message, email_verify_token).
        The caller is responsible for sending the verification email.
        """
        from database.user_models import User, UserStatus

        email = email.lower().strip()
        username = username.strip()

        if len(password) < 8:
            return False, "Password must be at least 8 characters", None

        with self._sf() as session:
            if session.query(User).filter_by(email=email).first():
                return False, "Email already registered", None
            if session.query(User).filter_by(username=username).first():
                return False, "Username already taken", None

            # When email verification is disabled (dev/test), auto-verify the
            # account so users can log in immediately after registration.
            auto_verify = not _REQUIRE_EMAIL_VERIFICATION
            verify_token = secrets.token_urlsafe(32)
            user = User(
                id=str(uuid.uuid4()),
                email=email,
                username=username,
                hashed_password=hash_password(password),
                role=role,
                status=UserStatus.ACTIVE.value if auto_verify else UserStatus.PENDING_VERIFICATION.value,
                is_email_verified=auto_verify,
                email_verify_token=None if auto_verify else _hash_token(verify_token),
                email_verify_expires=None if auto_verify else _now() + timedelta(hours=24),
            )
            session.add(user)
            session.commit()
            logger.info("User registered: %s (auto_verified=%s)", email, auto_verify)
            if auto_verify:
                return (True, "Registration successful.", None)
            return (
                True,
                "Registration successful. Check your email to verify.",
                verify_token,
            )

    # ── Email verification ────────────────────────────────────────────────────

    def verify_email(self, token: str) -> tuple[bool, str]:
        from database.user_models import User, UserStatus

        token_hash = _hash_token(token)
        with self._sf() as session:
            user = session.query(User).filter_by(email_verify_token=token_hash).first()
            if not user:
                return False, "Invalid or expired verification token"
            if user.email_verify_expires and _now() > user.email_verify_expires.replace(
                tzinfo=UTC,
            ):
                return False, "Verification token expired. Request a new one."
            user.is_email_verified = True
            user.status = UserStatus.ACTIVE.value
            user.email_verify_token = None
            user.email_verify_expires = None
            session.commit()
            logger.info("Email verified: %s", user.email)
            return True, "Email verified successfully"

    def resend_verification(self, email: str) -> tuple[bool, str, str | None]:
        from database.user_models import User

        with self._sf() as session:
            user = session.query(User).filter_by(email=email.lower().strip()).first()
            if not user:
                return False, "Email not found", None
            if user.is_email_verified:
                return False, "Email already verified", None
            token = secrets.token_urlsafe(32)
            user.email_verify_token = _hash_token(token)
            user.email_verify_expires = _now() + timedelta(hours=24)
            session.commit()
            return True, "Verification email resent", token

    # ── Login ─────────────────────────────────────────────────────────────────

    def login(
        self,
        email: str,
        password: str,
        ip_address: str = "unknown",
        device_info: str = "",
        totp_code: str | None = None,
    ) -> tuple[bool, str, dict | None]:
        """
        Authenticate user. Returns (success, message, token_dict).

        token_dict = {
            "access_token": str,
            "refresh_token": str,
            "token_type": "bearer",  # nosec B105 - OAuth2 token_type value, not a credential
            "expires_in": int (seconds),
            "user": {id, email, username, role}
        }
        """
        from database.user_models import LoginAttempt, User, UserStatus

        email = email.lower().strip()

        with self._sf() as session:
            user = session.query(User).filter_by(email=email).first()

            # Record attempt regardless of outcome
            def _record(success: bool, reason: str = ""):
                session.add(
                    LoginAttempt(
                        user_id=user.id if user else None,
                        email=email,
                        ip_address=ip_address,
                        success=success,
                        failure_reason=reason if not success else None,
                    ),
                )
                session.commit()
                # Prometheus metric
                try:
                    from core.metrics import AUTH_ATTEMPTS

                    if success:
                        AUTH_ATTEMPTS.labels(outcome="success").inc()
                    elif reason == "account_locked":
                        AUTH_ATTEMPTS.labels(outcome="locked").inc()
                    else:
                        AUTH_ATTEMPTS.labels(outcome="failure").inc()
                except Exception as _exc:
                    logger.debug("Suppressed exception: %s", _exc)

            if not user:
                # Same work as the branch below, so the clock says no more than
                # the message does (F144).
                _absorb_unknown_user_timing(password)
                _record(False, "user_not_found")
                return False, "Invalid credentials", None

            # Brute-force lockout — Redis counter-based (fast path, cross-pod)
            # with DB fallback when Redis is unavailable.
            #
            # Redis key layout:
            #   hopefx:auth:lockout:{user_id}   — SET when account is locked (TTL=LOCKOUT_MINUTES*60)
            #   hopefx:auth:failures:{user_id}  — INCR counter of recent failures (same TTL)
            #
            # Every failed attempt increments the failures counter in Redis so
            # all pods see the same count without a DB round-trip. When the
            # counter reaches MAX_LOGIN_ATTEMPTS the lockout key is set.
            _LOCKOUT_KEY = f"hopefx:auth:lockout:{user.id}"
            _FAILURES_KEY = f"hopefx:auth:failures:{user.id}"
            _LOCKOUT_TTL_SECS = LOCKOUT_MINUTES * 60
            _redis_locked = False
            # _rc is only set when a live, ping-verified Redis connection exists.
            # from_url() is lazy — it does not connect until the first command,
            # so we must call ping() to confirm reachability before trusting _rc.
            _rc = None
            try:
                # F-33: an unconfigured deployment is not a reason to dial loopback for
                # the lockout check — the handler below already falls back to the DB, and
                # the warning it logs now says why. Lockout counting is the one place where
                # talking to the wrong server silently weakens a security control.
                from cache.redis_client import redis_url_for_clients
                from redis_url import redis_url_with_password

                _lockout_url = redis_url_for_clients()
                if not _lockout_url:
                    raise RuntimeError("REDIS_URL is not configured")
                from redis.client import Redis

                _rc_candidate = Redis.from_url(
                    redis_url_with_password(_lockout_url),
                    decode_responses=True,
                    socket_connect_timeout=0.5,
                    socket_timeout=1,
                )
                _rc_candidate.ping()  # raises if Redis is unreachable
                _rc = _rc_candidate
                _redis_locked = bool(_rc.exists(_LOCKOUT_KEY))
            except Exception as _redis_exc:
                logger.warning(
                    "auth: Redis unavailable for lockout check (user=%s) — falling back to DB: %s",
                    user.id,
                    _redis_exc,
                )
                _rc = None  # ensure _rc is None so mirror guards below are correct

            if _redis_locked:
                _record(False, "account_locked")
                return (
                    False,
                    f"Account locked. Too many failed attempts. Try again in {LOCKOUT_MINUTES} minutes.",
                    None,
                )

            # DB fallback: count recent failures within the lockout window
            cutoff = _now() - timedelta(minutes=LOCKOUT_MINUTES)
            # A refusal *while already locked* is not a credential failure, and counting
            # it as one made the lockout self-perpetuating: every retry (or an attacker's
            # one request every window) wrote another "failure" row and pushed the window
            # forward, so a victim could be kept out indefinitely and the account could
            # never unlock on its own. Observed live 2026-10-14: a cleared lockout was
            # re-set by the next request, whose only "failure" was the lockout itself.
            # The rows are still written (they are the audit trail); they are just not
            # evidence of a wrong password.
            recent_failures = (
                session.query(LoginAttempt)
                .filter(
                    LoginAttempt.user_id == user.id,
                    # SQLAlchemy comparison, not a Python boolean test
                    LoginAttempt.success.is_(False),
                    LoginAttempt.attempted_at >= cutoff,
                    func.coalesce(LoginAttempt.failure_reason, "") != "account_locked",
                )
                .count()
            )
            if recent_failures >= MAX_LOGIN_ATTEMPTS:
                # Mirror lockout to Redis so other pods see it immediately.
                if _rc is not None:
                    try:
                        _rc.setex(_LOCKOUT_KEY, _LOCKOUT_TTL_SECS, "1")
                        # Reset the failures counter — lockout key is now authoritative.
                        _rc.delete(_FAILURES_KEY)
                        logger.info(
                            "auth: lockout mirrored to Redis for user=%s (TTL=%ds)",
                            user.id,
                            _LOCKOUT_TTL_SECS,
                        )
                    except Exception as _mirror_exc:
                        logger.warning(
                            "auth: failed to mirror lockout to Redis for user=%s: %s",
                            user.id,
                            _mirror_exc,
                        )
                _record(False, "account_locked")
                return (
                    False,
                    f"Account locked. Too many failed attempts. Try again in {LOCKOUT_MINUTES} minutes.",
                    None,
                )

            if not verify_password(password, user.hashed_password):
                # Mirror this failure to Redis so all pods have an up-to-date count.
                if _rc is not None:
                    try:
                        pipe = _rc.pipeline()
                        pipe.incr(_FAILURES_KEY)
                        # Set/refresh TTL on the failures counter so it expires
                        # after the lockout window even if no further attempts occur.
                        pipe.expire(_FAILURES_KEY, _LOCKOUT_TTL_SECS)
                        pipe_results = pipe.execute()
                        new_count = pipe_results[0] if pipe_results else 0
                        logger.info(
                            "auth: failure mirrored to Redis for user=%s (count=%d/%d)",
                            user.id,
                            new_count,
                            MAX_LOGIN_ATTEMPTS,
                        )
                        # If the counter just reached the threshold, set the lockout key.
                        if new_count >= MAX_LOGIN_ATTEMPTS:
                            _rc.setex(_LOCKOUT_KEY, _LOCKOUT_TTL_SECS, "1")
                            _rc.delete(_FAILURES_KEY)
                            logger.warning(
                                "auth: Redis lockout key set for user=%s after %d failures",
                                user.id,
                                new_count,
                            )
                    except Exception as _mirror_exc:
                        logger.warning(
                            "auth: failed to mirror failure count to Redis for user=%s: %s",
                            user.id,
                            _mirror_exc,
                        )
                _record(False, "wrong_password")
                return False, "Invalid credentials", None

            if _REQUIRE_EMAIL_VERIFICATION and not user.is_email_verified:
                _record(False, "email_not_verified")
                return False, "Please verify your email before logging in.", None

            if user.status != UserStatus.ACTIVE.value:
                _record(False, f"status_{user.status}")
                return False, f"Account is {user.status}. Contact support.", None

            # 2FA check
            _totp_verified = False
            if user.totp_enabled:
                if not totp_code:
                    return False, "2FA code required", None
                try:
                    plain_secret = decrypt_totp_secret(user.totp_secret)
                except Exception as _secret_exc:
                    # A secret that cannot be decrypted is not a wrong code; it
                    # is an account whose 2FA cannot be evaluated. Refuse, record
                    # it, and do not leak the codec's error to the client.
                    logger.error(
                        "auth: cannot decrypt TOTP secret for user=%s (%s) — refusing login",
                        user.id,
                        type(_secret_exc).__name__,
                    )
                    _record(False, "totp_secret_unreadable")
                    return False, "Two-factor authentication is unavailable for this account. Contact support.", None
                if not verify_totp(plain_secret, totp_code, user_id=user.id):
                    _record(False, "invalid_2fa")
                    return False, "Invalid 2FA code", None
                _totp_verified = True
            else:
                # 2026-11-18: this branch used to set `_totp_verified = True`, reasoned that
                # an account with no factor has nothing to verify, and noted that this is
                # what keeps superadmin nuclear endpoints reachable for a single operator.
                # Both halves were load-bearing and they were tangled: the claim is read by
                # `require_superadmin_2fa` and `api/ml_ops.py` as *"this token was issued
                # after a TOTP check"* (owner decision D5), so granting it to an account that
                # never enrolled TOTP made a password-only login nuclear-capable — and no
                # consumer could tell the difference. The claim now means exactly one thing.
                #
                # "This account has no second factor configured" is still a fact worth
                # carrying, so it is its own claim below (`second_factor_required`), and the
                # gates that needed the old behaviour get it honestly: see
                # `api.auth.factor_policy_satisfied` for the trader-level authority ladder and
                # `api.superadmin._shared` for the development-only escape hatch.
                _totp_verified = False

            # Issue tokens
            access_token = self._create_access_token(user, two_factor_verified=_totp_verified)
            raw_refresh, _ = self._create_refresh_session(
                user,
                ip_address,
                device_info,
                session,
                # The session records what this login proved, because the
                # access token that carries the claim is replaced on every
                # rotation and the claim has to outlive it (F-86).
                two_factor_verified=_totp_verified,
            )

            # Update last login
            user.last_login_at = _now()
            user.last_login_ip = ip_address
            _record(True)

            # Clear Redis lockout and failures keys on successful login.
            # _rc is already ping-verified from the lockout check above.
            # If it was None (Redis was down at login time), attempt a fresh
            # verified connection so a recovered Redis gets cleaned up.
            try:
                _clear_rc = _rc
                if _clear_rc is None:
                    from cache.redis_client import redis_url_for_clients
                    from redis_url import redis_url_with_password

                    _clear_url = redis_url_for_clients()
                    if not _clear_url:
                        raise RuntimeError("REDIS_URL is not configured")
                    from redis.client import Redis

                    _clear_rc = Redis.from_url(
                        redis_url_with_password(_clear_url),
                        decode_responses=True,
                        socket_connect_timeout=0.5,
                        socket_timeout=1,
                    )
                    _clear_rc.ping()  # validate before use
                _clear_rc.delete(
                    f"hopefx:auth:lockout:{user.id}",
                    f"hopefx:auth:failures:{user.id}",
                )
                logger.info("auth: Redis lockout/failures keys cleared for user=%s", user.id)
            except Exception as _clear_exc:
                logger.warning(
                    "auth: could not clear Redis lockout keys for user=%s (non-fatal): %s",
                    user.id,
                    _clear_exc,
                )

            return (
                True,
                "Login successful",
                {
                    "access_token": access_token,
                    "refresh_token": raw_refresh,
                    "token_type": "bearer",  # nosec B105 - OAuth2 token_type value, not a credential
                    "expires_in": _access_token_expire_minutes() * 60,
                    "user": {
                        "id": user.id,
                        "email": user.email,
                        "username": user.username,
                        "role": user.role,
                        "plan": getattr(user, "plan", "free"),
                        "kyc_status": user.kyc_status,
                        "totp_enabled": user.totp_enabled,
                        "is_email_verified": getattr(user, "is_email_verified", False),
                    },
                },
            )

    # ── Token refresh ─────────────────────────────────────────────────────────

    def refresh(
        self,
        raw_refresh_token: str,
        ip_address: str = "unknown",
        old_access_token: str | None = None,
    ) -> tuple[bool, str, dict | None]:
        """
        Rotate refresh token. Old refresh session is revoked, new pair issued.

        ``old_access_token`` — the caller's current access token (from the
        Authorization header).  When supplied, it is immediately blacklisted so
        it cannot be reused after the rotation.  Without this, a stolen access
        token would remain valid for its full TTL even after the owner refreshed.
        """
        from database.user_models import User, UserSession

        token_hash = _hash_token(raw_refresh_token)
        with self._sf() as session:
            sess_row = (
                session.query(UserSession)
                .filter_by(refresh_token_hash=token_hash, is_revoked=False)
                .with_for_update()
                .first()
            )
            if not sess_row:
                replayed = _rotation_grace_get(token_hash)
                if replayed is not None:
                    return (
                        True,
                        "Refresh token already rotated; replaying the same pair",
                        replayed,
                    )
                return False, "Invalid or expired refresh token", None
            _expires = sess_row.expires_at if sess_row.expires_at.tzinfo else sess_row.expires_at.replace(tzinfo=UTC)
            if _now() > _expires:
                sess_row.is_revoked = True
                session.commit()
                return False, "Refresh token expired. Please log in again.", None

            user = session.query(User).filter_by(id=sess_row.user_id).first()
            if not user or user.status != "active":
                return False, "User account inactive", None

            # Revoke old session, recording its last activity time.
            now = _now()
            sess_row.is_revoked = True
            sess_row.revoked_at = now
            sess_row.last_active_at = now
            # Read before the session closes: the row is detached afterwards and
            # the grace entry needs the owner to be purgeable on logout.
            sess_row_user_id = sess_row.user_id

            # Issue new pair.
            #
            # `two_factor_verified` comes from the *session*, not from the
            # account's current settings (F-86). A rotation continues the
            # authentication event that opened the session, so a login that
            # proved a TOTP code keeps its claim for as long as that session
            # lives; a session that never proved one never gains it. The inner
            # `user.totp_enabled` guard demotes a rotation whose account has
            # since turned the second factor off — the evidence must outlive the
            # token, not the factor.
            session_two_factor = bool(sess_row.two_factor_verified) and bool(user.totp_enabled)
            access_token = self._create_access_token(user, two_factor_verified=session_two_factor)
            raw_new, _ = self._create_refresh_session(
                user,
                ip_address,
                sess_row.device_info or "",
                session,
                two_factor_verified=session_two_factor,
            )
            session.commit()

        # Blacklist the old access token *after* the DB transaction commits so
        # the new session is durable before we invalidate the old credential.
        # This is the same pattern used by logout().
        if old_access_token:
            try:
                payload = jwt.decode(
                    old_access_token,
                    _get_secret(),
                    algorithms=[ALGORITHM],
                    options={"verify_aud": False},
                )
                jti = payload.get("jti")
                exp = payload.get("exp", 0)
                if jti:
                    ttl = max(0, exp - int(_now().timestamp()))
                    revoke_access_token(jti, ttl + 60)  # +60s buffer
            except TokenRevocationUnavailable:
                raise
            except Exception as _exc:
                # Expired or invalid — already unusable, no need to blacklist.
                logger.debug("refresh: old access token not blacklisted: %s", _exc)

        new_tokens = {
            "access_token": access_token,
            "refresh_token": raw_new,
            "token_type": "bearer",  # nosec B105 - OAuth2 token_type value, not a credential
            "expires_in": _access_token_expire_minutes() * 60,
        }
        # Record the pair against the token we just consumed, so a replay of that
        # token inside the window is answered idempotently instead of refused.
        _rotation_grace_put(token_hash, sess_row_user_id, new_tokens)
        return True, "Token refreshed", new_tokens

    # ── Logout ────────────────────────────────────────────────────────────────

    def logout(
        self,
        raw_refresh_token: str | None,
        access_token: str | None = None,
    ) -> tuple[bool, str]:
        from database.user_models import UserSession

        # Revoke refresh session in DB (only when a refresh token was supplied)
        if raw_refresh_token:
            token_hash = _hash_token(raw_refresh_token)
            with self._sf() as session:
                sess_row = session.query(UserSession).filter_by(refresh_token_hash=token_hash).first()
                if sess_row:
                    sess_row.is_revoked = True
                    sess_row.revoked_at = _now()
                    _logged_out_user = sess_row.user_id
                    session.commit()
            # A logout must not be undone by a racing replay: drop the pair this
            # token rotated into, and any other pair this user holds.
            _rotation_grace.pop(token_hash, None)
            if _logged_out_user:
                _rotation_grace_purge(_logged_out_user)

        # Blacklist the access token immediately so it can't be reused
        if access_token:
            try:
                payload = jwt.decode(
                    access_token,
                    _get_secret(),
                    algorithms=[ALGORITHM],
                    options={"verify_aud": False},
                )
                jti = payload.get("jti")
                exp = payload.get("exp", 0)
                if jti:
                    ttl = max(0, exp - int(_now().timestamp()))
                    revoke_access_token(jti, ttl + 60)  # +60s buffer
            except TokenRevocationUnavailable:
                raise
            except Exception as _exc:
                logger.debug("Suppressed exception: %s", _exc)  # expired or invalid — no need to blacklist

        return True, "Logged out successfully"

    def logout_all(self, user_id: str) -> tuple[bool, str]:
        """Revoke all active sessions for a user (e.g. after password change)."""
        from database.user_models import UserSession

        with self._sf() as session:
            session.query(UserSession).filter_by(
                user_id=user_id,
                is_revoked=False,
            ).update({"is_revoked": True, "revoked_at": _now()})
            session.commit()
        _rotation_grace_purge(user_id)
        return True, "All sessions revoked"

    # ── Password reset ────────────────────────────────────────────────────────

    def request_password_reset(self, email: str) -> tuple[bool, str, str | None]:
        from database.user_models import User

        with self._sf() as session:
            user = session.query(User).filter_by(email=email.lower().strip()).first()
            if not user:
                # Don't reveal whether email exists
                return (
                    True,
                    "If that email is registered, a reset link has been sent.",
                    None,
                )
            token = secrets.token_urlsafe(32)
            user.password_reset_token = _hash_token(token)
            user.password_reset_expires = _now() + timedelta(hours=1)
            session.commit()
            return True, "Password reset email sent", token

    def reset_password(self, token: str, new_password: str) -> tuple[bool, str]:
        from database.user_models import User

        if len(new_password) < 8:
            return False, "Password must be at least 8 characters"

        token_hash = _hash_token(token)
        with self._sf() as session:
            user = session.query(User).filter_by(password_reset_token=token_hash).first()
            if not user:
                return False, "Invalid or expired reset token"
            _reset_expires = user.password_reset_expires
            if _reset_expires and not _reset_expires.tzinfo:
                _reset_expires = _reset_expires.replace(tzinfo=UTC)
            if _reset_expires and _now() > _reset_expires:
                return False, "Reset token expired. Request a new one."
            user.hashed_password = hash_password(new_password)
            user.password_reset_token = None
            user.password_reset_expires = None
            session.commit()
            # Revoke all sessions after password change
            self.logout_all(user.id)
            logger.info("Password reset for user: %s", user.email)
            return True, "Password reset successfully. Please log in."

    # ── 2FA ──────────────────────────────────────────────────────────────────

    def setup_2fa(self, user_id: str) -> tuple[bool, str, str | None]:
        """Generate TOTP secret (encrypted at rest). User must confirm before enabling."""
        from database.user_models import User

        with self._sf() as session:
            user = session.query(User).filter_by(id=user_id).first()
            if not user:
                return False, "User not found", None
            secret = generate_totp_secret()
            try:
                user.totp_secret = encrypt_totp_secret(secret)
            except RuntimeError:
                logger.error("2FA setup refused because TOTP encryption is unavailable")
                return False, "2FA setup unavailable: encryption is not configured", None
            user.totp_enabled = False  # not active until confirmed
            session.commit()
            uri = get_totp_uri(secret, user.email)
            return True, uri, secret

    def confirm_2fa(self, user_id: str, code: str) -> tuple[bool, str]:
        from database.user_models import User

        with self._sf() as session:
            user = session.query(User).filter_by(id=user_id).first()
            if not user or not user.totp_secret:
                return False, "2FA not set up"
            plain_secret = decrypt_totp_secret(user.totp_secret)
            if not verify_totp(plain_secret, code, user_id=user.id):
                return False, "Invalid code"
            user.totp_enabled = True
            session.commit()
            return True, "2FA enabled successfully"

    def verify_totp_for_user(self, user_id: str, code: str) -> tuple[bool, str]:
        """Verify one TOTP code against the account's own enrolled secret.

        Written for the step-up authorization path, which must re-prove the
        account's second factor at the moment of a high-risk action. It is here,
        on the service that already owns secret decryption and the verifier, so
        the login flow and the step-up flow cannot drift apart — a second TOTP
        implementation would be a second thing to get wrong. Read-only: unlike
        :meth:`confirm_2fa` it never enables or changes anything.
        """
        from database.user_models import User

        if not code:
            return False, "no code presented"
        with self._sf() as session:
            user = session.query(User).filter_by(id=user_id).first()
            if user is None:
                return False, "no account holds that id"
            if not getattr(user, "totp_enabled", False) or not user.totp_secret:
                return False, "this account has no active TOTP secret, so it cannot prove a second factor"
            plain_secret = decrypt_totp_secret(user.totp_secret)
            if not verify_totp(plain_secret, code, user_id=user.id):
                return False, "Invalid code"
        return True, "the TOTP code verified against this account's own secret"

    def disable_2fa(self, user_id: str, code: str) -> tuple[bool, str]:
        from database.user_models import User

        with self._sf() as session:
            user = session.query(User).filter_by(id=user_id).first()
            if not user or not user.totp_enabled:
                return False, "2FA not enabled"
            plain_secret = decrypt_totp_secret(user.totp_secret)
            if not verify_totp(plain_secret, code, user_id=user.id):
                return False, "Invalid code"
            user.totp_enabled = False
            user.totp_secret = None
            session.commit()
            return True, "2FA disabled"

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _create_access_token(self, user, two_factor_verified: bool = False) -> str:
        # `second_factor_required` is deliberately separate from `two_factor_verified`.
        # Collapsing them is what made "no factor configured" indistinguishable from "factor
        # proved", and a consumer cannot be stricter than a token that does not distinguish.
        from auth.jwt import JWT_AUDIENCE, JWT_ISSUER

        now = _now()
        payload = {
            "sub": user.id,
            "email": user.email,
            "username": user.username,
            "role": user.role,
            "jti": secrets.token_hex(16),  # unique token ID for blacklisting
            "iat": int(now.timestamp()),
            "exp": int(
                (now + timedelta(minutes=_access_token_expire_minutes())).timestamp(),
            ),
            "type": "access",
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
            "two_factor_verified": two_factor_verified,
            "second_factor_required": bool(getattr(user, "totp_enabled", False)),
        }
        return jwt.encode(payload, _get_secret(), algorithm=ALGORITHM)

    def _create_refresh_session(
        self,
        user,
        ip_address: str,
        device_info: str,
        session,
        *,
        two_factor_verified: bool = False,
    ) -> tuple[str, object]:
        """Open a refresh session, recording whether this login proved a second factor.

        The default is `False` so that every caller that has not thought about
        the question writes a session that cannot claim a factor it never
        proved — the fail-closed direction for the superadmin guard, which reads
        the claim that rotations derive from this column (F-86).
        """
        from database.user_models import UserSession

        now = _now()
        raw_token = secrets.token_urlsafe(48)
        sess_row = UserSession(
            id=str(uuid.uuid4()),
            user_id=user.id,
            refresh_token_hash=_hash_token(raw_token),
            device_info=device_info[:255] if device_info else None,
            ip_address=ip_address,
            expires_at=now + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
            last_active_at=now,
            two_factor_verified=bool(two_factor_verified),
        )
        session.add(sess_row)
        return raw_token, sess_row

    def get_user_by_id(self, user_id: str):
        from database.user_models import User

        with self._sf() as session:
            user = session.query(User).filter_by(id=user_id).first()
            if user is not None:
                # Expunge so the object can be accessed after the session closes
                # without triggering DetachedInstanceError on column attributes.
                session.expunge(user)
            return user

    def get_user_by_email(self, email: str):
        from database.user_models import User

        with self._sf() as session:
            user = session.query(User).filter_by(email=email.lower().strip()).first()
            if user is not None:
                session.expunge(user)
            return user

    def get_user_by_username(self, username: str):
        from database.user_models import User

        with self._sf() as session:
            user = session.query(User).filter_by(username=username.strip()).first()
            if user is not None:
                session.expunge(user)
            return user
