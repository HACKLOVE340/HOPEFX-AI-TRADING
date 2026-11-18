# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Auth API router — /auth/*

Endpoints:
  POST /auth/register          — create account
  POST /auth/login             — get access + refresh tokens
  POST /auth/refresh           — rotate refresh token
  POST /auth/logout            — revoke current session
  POST /auth/logout-all        — revoke all sessions (after password change)
  GET  /auth/verify-email      — verify email from link
  POST /auth/resend-verification
  POST /auth/forgot-password   — request reset link
  POST /auth/reset-password    — set new password with token
  POST /auth/2fa/setup         — generate TOTP secret + QR URI
  POST /auth/2fa/confirm       — enable 2FA after scanning QR
  POST /auth/2fa/disable       — disable 2FA
  GET  /auth/me                — current user profile
"""

import asyncio
import functools
import hmac
import importlib
import logging
import os
import re
import secrets
import time
from typing import Any, Literal
from collections import defaultdict
from datetime import datetime, timezone

UTC = timezone.utc

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field

# ── Signed token helpers (itsdangerous) ──────────────────────────────────────
# Email verification and password reset tokens are signed with
# URLSafeTimedSerializer so they carry an embedded expiry and cannot be
# forged without the server secret.  The DB still stores a SHA-256 hash of
# the raw token for revocation (one-time use), but expiry is enforced by the
# signature itself — no DB timestamp column required.

URLSafeTimedSerializer: Any
BadSignature: Any
SignatureExpired: Any
try:
    _itsdangerous = importlib.import_module("itsdangerous")
    URLSafeTimedSerializer = _itsdangerous.URLSafeTimedSerializer
    BadSignature = _itsdangerous.BadSignature
    SignatureExpired = _itsdangerous.SignatureExpired
    _ITS_AVAILABLE = True
except ImportError:  # pragma: no cover — itsdangerous is in requirements.txt
    _ITS_AVAILABLE = False
    URLSafeTimedSerializer = None
    BadSignature = Exception
    SignatureExpired = Exception


def _get_signing_secret() -> str:
    """Return the signing secret for itsdangerous serialisers.

    Uses SECURITY_JWT_SECRET (already required at startup) so no extra env
    var is needed.  A distinct salt is applied per token type so the same
    secret cannot be reused across contexts.
    """
    secret = os.getenv("SECURITY_JWT_SECRET", "")
    if not secret or len(secret) < 32:
        raise RuntimeError("SECURITY_JWT_SECRET must be set (≥32 chars) before issuing signed tokens")
    return secret


def _make_signed_token(payload: dict, salt: str, max_age_seconds: int = 86400) -> str:
    """Return a URL-safe signed token embedding *payload*.

    When itsdangerous is available (production), the token is a
    URLSafeTimedSerializer envelope with HMAC signature and expiry.

    When itsdangerous is not installed (dev/CI without the package), the
    function returns the raw ``tok`` value from the payload directly.  The
    raw token is already a ``secrets.token_urlsafe(32)`` — cryptographically
    random and validated via SHA-256 hash in the service layer — so
    verification remains secure even without the HMAC wrapper.
    """
    if not _ITS_AVAILABLE:
        logger.warning("itsdangerous not available — using raw tok as token (dev/CI only)")
        return payload.get("tok", secrets.token_urlsafe(32))
    s = URLSafeTimedSerializer(_get_signing_secret(), salt=salt)
    return s.dumps(payload)


def _verify_signed_token(
    token: str,
    salt: str,
    max_age_seconds: int,
) -> dict | None:
    """Verify and decode a signed token.  Returns the payload dict or None.

    Returns None on any error (expired, tampered, wrong salt).  Callers
    should treat None as an invalid/expired token without leaking the reason.

    When itsdangerous is unavailable, treats the token as the raw ``tok``
    value (matching the fallback in ``_make_signed_token``).
    """
    if not _ITS_AVAILABLE:
        # The fallback accepts the raw token, which is what `_make_signed_token`
        # produced — but it must still be a token, and it must still be shaped
        # like `secrets.token_urlsafe(32)`. Measured 2026-11-14: this returned
        # `{"tok": token}` for ANY input, including `''`, `'x'` and
        # `'../../etc/passwd'`, and ignored `max_age_seconds` entirely, so an
        # "expired" token verified. The DB one-time-use hash check downstream
        # still refuses a token that was never issued, so this is a weakened
        # outer layer rather than a bypass — but the docstring above calls the
        # raw token "cryptographically random", and a function that accepts
        # anything provides none of that. An empty string in particular would
        # have reached `payload.get("tok")` as falsy and been caught only by the
        # route's own guard.
        if not isinstance(token, str) or not _TOKEN_SHAPE.fullmatch(token):
            return None
        return {"tok": token}
    try:
        s = URLSafeTimedSerializer(_get_signing_secret(), salt=salt)
        return s.loads(token, max_age=max_age_seconds)
    except (SignatureExpired, BadSignature, Exception):
        return None


#: The shape of a raw token from `secrets.token_urlsafe(32)`: 43 URL-safe
#: base64 characters carrying 256 bits of randomness. Used only by the
#: itsdangerous-absent fallback, to keep "any string" from verifying.
_TOKEN_SHAPE = re.compile(r"^[A-Za-z0-9_-]{43}$")

# Salt constants — distinct per token type so tokens cannot be cross-used.
_SALT_EMAIL_VERIFY = "hopefx-email-verify-v1"
_SALT_PASSWORD_RESET = "hopefx-password-reset-v1"  # noqa: S105

# Token TTLs
_EMAIL_VERIFY_TTL = int(os.getenv("EMAIL_VERIFY_TTL_SECONDS", str(24 * 3600)))  # 24 h
_PASSWORD_RESET_TTL = int(os.getenv("PASSWORD_RESET_TTL_SECONDS", str(3600)))  # 1 h

# Fixed responses for the two unauthenticated endpoints that take an email
# address. They are constants rather than inline literals so the "same string in
# every branch" property is visible in one place and testable — the whole point
# is that no code path can accidentally return something more specific.
_ENUMERATION_SAFE_RESET_MESSAGE = "If that email is registered, a reset link has been sent."
_ENUMERATION_SAFE_VERIFY_MESSAGE = "If that email is registered and unverified, a verification link has been sent."


#: Host suffixes that are HTTPS-terminating preview/review proxies (the app is
#: embedded cross-site there, so auth cookies must be SameSite=None; Secure).
_HTTPS_PROXY_HOST_SUFFIXES: tuple[str, ...] = (".e2b.app",)


def _request_is_https(request: Request) -> bool:
    """True when the request reached us over HTTPS, directly or through a proxy."""
    fwd = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    host = (request.headers.get("host") or request.url.hostname or "").split(":")[0].lower()
    return fwd == "https" or request.url.scheme == "https" or host.endswith(_HTTPS_PROXY_HOST_SUFFIXES)


def _cookie_flags(request: Request) -> tuple[bool, Literal["lax", "strict", "none"]]:
    """Return ``(secure, samesite)`` for every auth cookie set on this request.

    An explicit ``AUTH_COOKIE_SAMESITE`` always wins. Otherwise a request that
    arrived over HTTPS (directly, via ``X-Forwarded-Proto``, or through a known
    HTTPS preview-proxy host) gets ``SameSite=None``, because the SPA may be
    embedded cross-site there and ``None`` is the only mode that survives that.
    Everywhere else gets the ``lax`` default from ``_cookie_samesite()``.

    ``Secure`` comes from ``_cookies_require_secure()``, and ``SameSite=None``
    forces it, since browsers reject ``None`` without ``Secure``.
    """
    if (os.getenv("AUTH_COOKIE_SAMESITE") or "").strip():
        samesite = _cookie_samesite()
    elif _request_is_https(request):
        samesite = "none"
    else:
        samesite = _cookie_samesite()
    return (_cookies_require_secure() or samesite == "none"), samesite


def _cookies_require_secure() -> bool:
    """Whether auth cookies get the ``Secure`` flag.

    One definition for every ``set_cookie`` in this module. There used to be
    two: ``login`` and ``get_csrf_token`` read ``APP_ENV``, while the two
    rotations inside ``refresh`` read ``ENVIRONMENT``. ``.env.example`` sets
    both — ``APP_ENV=production`` on line 15, ``ENVIRONMENT=production`` far
    down at line 1008 where it is described as controlling uvicorn reload — so
    a deployment that sets only the first (the primary one, and the one the
    other 100-odd call sites in this codebase read) got Secure cookies at login
    and then had them silently re-issued **without** Secure on every refresh.
    Token rotation mints the freshest credentials in the system; those are the
    last ones that should be allowed to travel in cleartext.

    ``APP_ENV`` wins, falling back to ``ENVIRONMENT`` — the same precedence
    ``api/admin.py`` and ``api/trading.py`` already use to reconcile the two.
    """
    env = os.getenv("APP_ENV") or os.getenv("ENVIRONMENT") or "development"
    return env.strip().lower() in ("production", "staging")


def _cookie_samesite() -> Literal["lax", "strict", "none"]:
    """The ``SameSite`` attribute for auth/CSRF cookies.

    Default ``lax`` (env-tunable via ``AUTH_COOKIE_SAMESITE``: strict|lax|none).

    The cookies were ``strict``, which silently drops them in two legitimate
    situations: the app shown embedded in another product's preview pane, and
    any cross-site redirect back into the app (email links, SSO, chat links).
    A dropped ``hopefx_refresh_token`` cookie makes the silent refresh fail,
    which the frontend reads as "session gone" and logs the user out right
    after login.

    ``lax`` is safe here: CSRF protection does not depend on SameSite — every
    state-changing request must still echo the ``hopefx_csrf`` cookie value as
    the ``X-CSRF-Token`` header (double submit), and the refresh endpoint is
    POST-only, which ``lax`` never sends cross-site. ``strict`` is available
    for deployments that want it, and ``none`` (requires HTTPS) for embedded
    cross-site use.
    """
    val = (os.getenv("AUTH_COOKIE_SAMESITE") or "lax").strip().lower()
    if val == "strict":
        return "strict"
    if val == "none":
        return "none"
    return "lax"


def _cookie_secure() -> bool:
    """Secure flag for auth cookies — forced on when SameSite=None.

    Browsers reject ``SameSite=None`` without ``Secure``, so asking for
    ``none`` must imply it.
    """
    return _cookies_require_secure() or _cookie_samesite() == "none"


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["Authentication"])
_bearer = HTTPBearer(auto_error=False)

# Dedicated thread pool for auth so login / username-lookup never queue behind
# the shared I/O executor when background market-data feeds saturate it — which
# happens when the host is offline and outbound HTTP calls hang for ~20-30s.
# Without this, login's asyncio.to_thread() can wait on a free worker and the
# frontend's 30s request timeout fires ("can't log in"). A dedicated pool keeps
# auth responsive regardless of feed load.
from concurrent.futures import ThreadPoolExecutor as _ThreadPoolExecutor

_AUTH_EXECUTOR = _ThreadPoolExecutor(max_workers=8, thread_name_prefix="hopefx-auth")


async def _auth_to_thread(_fn, /, *args, **kwargs):
    """Run a blocking auth call on the dedicated auth thread pool."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_AUTH_EXECUTOR, functools.partial(_fn, *args, **kwargs))


# Module-level service reference — injected from app.py startup
_auth_service = None

# ── Per-IP rate limiter ───────────────────────────────────────────────────────
# Sliding-window counter: max N requests per window_seconds per IP.
# Uses Redis when available, falls back to in-memory (single-process only).


def _parse_int_env(name: str, default: int) -> int:
    """Parse an integer env var, raising a clear error if the value is not a plain integer.

    Values like '1h' or '60s' are rejected — these variables expect a bare number.
    """
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(
            f"Environment variable {name}={raw!r} must be a plain integer "
            f"(e.g. {default}), not a duration string. "
            f"Check your .env file or shell environment."
        ) from exc


_AUTH_RATE_LIMIT = _parse_int_env("AUTH_RATE_LIMIT_REQUESTS", 10)  # max attempts (module-level default)
_AUTH_RATE_WINDOW = _parse_int_env("AUTH_RATE_LIMIT_WINDOW_SECONDS", 60)  # seconds


def _get_rate_limit() -> int:
    """Read AUTH_RATE_LIMIT_REQUESTS at call time so tests can override it via
    os.environ after this module has already been imported."""
    try:
        return int(os.getenv("AUTH_RATE_LIMIT_REQUESTS", str(_AUTH_RATE_LIMIT)))
    except (ValueError, TypeError):
        return _AUTH_RATE_LIMIT


def _get_rate_window() -> int:
    """Read AUTH_RATE_LIMIT_WINDOW_SECONDS at call time."""
    try:
        return int(os.getenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", str(_AUTH_RATE_WINDOW)))
    except (ValueError, TypeError):
        return _AUTH_RATE_WINDOW


# Trusted reverse-proxy IPs — only these may set X-Forwarded-For.
# Comma-separated list; defaults to loopback only.
_TRUSTED_PROXIES: frozenset[str] = frozenset(
    ip.strip() for ip in os.getenv("TRUSTED_PROXY_IPS", "127.0.0.1,::1").split(",") if ip.strip()
)

# In-memory fallback: {ip: [timestamp, ...]}
_ip_windows: dict = defaultdict(list)


def _get_client_ip(request: Request) -> str:
    """Return the real client IP, honouring X-Forwarded-For only from trusted proxies."""
    direct_ip = request.client.host if request.client else "unknown"
    if direct_ip in _TRUSTED_PROXIES:
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return direct_ip


# Module-level Redis client for rate limiting.
# Probed once at import time; set to None if Redis is unreachable so every
# subsequent call skips the TCP round-trip and uses the in-memory fallback.
_rl_redis = None
_rl_redis_probed = False


def _get_rl_redis():
    """Return a live Redis client for rate limiting, or None if unavailable."""
    global _rl_redis, _rl_redis_probed
    if _rl_redis_probed:
        return _rl_redis
    _rl_redis_probed = True
    try:
        import redis as _redis

        r = _redis.Redis(
            host=os.getenv("REDIS_HOST", "localhost"),
            port=int(os.getenv("REDIS_PORT", "6379")),
            password=os.getenv("REDIS_PASSWORD") or None,
            socket_connect_timeout=0.3,
            socket_timeout=0.3,
            decode_responses=True,
            retry_on_error=[],
            retry=None,
        )
        r.ping()  # single probe — if this fails Redis is down
        _rl_redis = r
        logger.info("Auth rate limiter: using Redis backend")
    except Exception as _exc:
        logger.info("Auth rate limiter: Redis unavailable (%s), using in-memory fallback", _exc)
        _rl_redis = None
    return _rl_redis


def _check_ip_rate_limit(ip: str, kind: str = "login") -> None:
    """Raise HTTP 429 if the IP has exceeded the rate limit for *kind*.

    ``kind`` separates the buckets: ``login`` guards credential guessing
    (tight), ``refresh`` guards token rotation (loose). Sharing one bucket
    meant a refresh storm — normal when an access token expires and every
    poller 401s at once — counted against the LOGIN limit, so the user was
    locked out of logging in at all. Rotations are not credential guesses
    and get their own, much higher limit (REFRESH_RATE_LIMIT_REQUESTS).

    Limits are read dynamically from the environment at call time so that
    test modules can override via os.environ even after this module has
    already been imported.

    Uses a module-level Redis client (probed once at startup) to avoid
    per-request TCP connection overhead when Redis is unavailable.
    """
    limit = int(os.getenv("REFRESH_RATE_LIMIT_REQUESTS", "120")) if kind == "refresh" else _get_rate_limit()
    window = _get_rate_window()

    # Try Redis (reuses existing connection — no per-call TCP overhead)
    r = _get_rl_redis()
    if r is not None:
        try:
            key = f"auth_rl:{kind}:{ip}"
            pipe = r.pipeline()
            now = time.time()
            pipe.zremrangebyscore(key, 0, now - window)
            pipe.zadd(key, {str(now): now})
            pipe.zcard(key)
            pipe.expire(key, window + 1)
            results = pipe.execute()
            count = results[2]
            if count > limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Too many {kind} attempts. Try again in {window}s.",
                    headers={"Retry-After": str(window)},
                )
            return
        except HTTPException:
            raise
        except Exception as _exc:
            logger.debug("Redis rate limit check failed, falling back to in-memory: %s", _exc)
            # Mark Redis as unavailable so next call skips it immediately
            global _rl_redis, _rl_redis_probed
            _rl_redis = None
            _rl_redis_probed = False  # allow re-probe on next startup

    # In-memory fallback (single-process only, sufficient for dev/single-node)
    now = time.time()
    cutoff = now - window
    bucket = _ip_windows[(kind, ip)]
    timestamps = [t for t in bucket if t > cutoff]
    timestamps.append(now)
    _ip_windows[(kind, ip)] = timestamps
    if len(timestamps) > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many {kind} attempts. Try again in {window}s.",
            headers={"Retry-After": str(window)},
        )


def set_auth_service(service):
    """Install the auth service, returning the one it displaced.

    Returning the previous value lets a caller restore it without reaching into
    module globals — which is what test fixtures need. Three test files
    installed a mock here and never put the real service back; one of those
    mocks approves every login, so it silently disabled authentication for the
    remainder of the process. See docs/HARDENING_BACKLOG.md S6-05.
    """
    global _auth_service
    previous = _auth_service
    _auth_service = service
    return previous


def reset_auth_service() -> None:
    """Drop any injected auth service, restoring lazy resolution.

    Counterpart to :func:`set_auth_service`, mirroring
    :func:`reset_rate_limit_state`. Call this in test teardown.
    """
    global _auth_service
    _auth_service = None


def reset_rate_limit_state() -> None:
    """Clear the in-memory rate-limit window and reset the Redis probe.
    Call this in test teardown to prevent cross-module state leakage."""
    global _rl_redis, _rl_redis_probed
    _ip_windows.clear()
    _rl_redis = None
    _rl_redis_probed = False


async def _login_rate_limit_dep(request: Request) -> None:
    """FastAPI Depends() wrapper for login IP rate limiting.

    Wired directly onto the /login route decorator so the limit is enforced
    before the handler body runs and appears in OpenAPI docs.
    """
    _check_ip_rate_limit(_get_client_ip(request))


def get_auth_service():
    """The registered auth service, or ``None`` if none is installed yet.

    :func:`_svc` raises for a request path, which is right for a route. Callers
    that need to *skip* when auth is not up — the step-up second-factor check,
    which must report "unavailable" rather than raise — need a non-raising
    accessor, and reaching into the module global from outside is how this
    becomes three copies of the same private access.
    """
    return _auth_service


def _svc():
    if _auth_service is None:
        raise HTTPException(status_code=503, detail="Auth service not initialised") from None
    return _auth_service


def _client_ip(request: Request) -> str:
    """Alias for _get_client_ip — used in endpoint handlers."""
    return _get_client_ip(request)


# ── Request / Response models ─────────────────────────────────────────────────


class RegisterRequest(BaseModel):
    email: EmailStr
    username: str = Field(..., min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_-]+$")
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    """Accept either ``email`` or ``username`` — one of the two is required."""

    email: str | None = Field(None, description="User email address")
    username: str | None = Field(None, description="Username (alternative to email)")
    password: str = Field(..., min_length=1)
    totp_code: str | None = Field(None, min_length=6, max_length=8)

    @property
    def resolved_email(self) -> str | None:
        """Return whichever identifier was supplied, normalised to lowercase."""
        val = self.email or self.username
        return val.strip().lower() if val else None


class RefreshRequest(BaseModel):
    # Optional in the body — the token may also be sent via the
    # hopefx_refresh_token cookie (set on login for cookie-only clients).
    refresh_token: str | None = None


class LogoutRequest(BaseModel):
    # refresh_token is optional — the frontend may not have it available in all
    # code paths (e.g. SSO flows, cookie-only sessions).  When omitted only the
    # access token is blacklisted; the refresh token will expire naturally.
    refresh_token: str | None = None
    access_token: str | None = None  # if provided, immediately blacklisted


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(..., min_length=8, max_length=128)


class TOTPConfirmRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=8)


class TOTPDisableRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=8)


# ── Dependency: current user from access token ────────────────────────────────


def _get_current_user_id(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    """Extract and validate the caller's user ID from the access token.

    Token resolution order:
      1. Authorization: Bearer <token> header  (API clients, SPA fetch)
      2. X-Access-Token header                 (SPA fallback — some preview
         proxies strip the standard Authorization header while forwarding
         custom headers untouched)
      3. hopefx_access_token cookie            (browser navigation, /me page load)

    Raises 401 if none is present or the token is invalid/expired.
    """
    token: str | None = None
    if credentials is not None:
        token = credentials.credentials
    if not token:
        _hdr = request.headers.get("x-access-token")
        if isinstance(_hdr, str) and _hdr.strip():
            token = _hdr
    if not token:
        token = request.cookies.get("hopefx_access_token")

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        import jwt

        from auth.service import (
            AUTH_STORE_UNAVAILABLE_DETAIL,
            TokenRevocationUnavailable,
            _get_secret,
            is_access_token_revoked,
        )

        secret = _get_secret()  # raises RuntimeError if unset or too short
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            options={"require": ["sub", "exp"], "verify_aud": False},
        )
        if payload.get("type") != "access":
            raise ValueError("Not an access token")
        # Check JTI blacklist — tokens revoked via logout or token rotation
        # must be rejected even if the signature and expiry are still valid.
        jti = payload.get("jti")
        if jti and is_access_token_revoked(jti):
            raise ValueError("Token has been revoked")
        return payload["sub"]
    except TokenRevocationUnavailable as exc:
        logger.error("Token revocation status unavailable; rejecting request: %s", exc)
        raise HTTPException(
            status_code=503,
            detail=AUTH_STORE_UNAVAILABLE_DETAIL,
        ) from exc
    except RuntimeError as exc:
        # Misconfigured secret — do not mask as 401
        logger.critical("JWT secret misconfiguration in auth router: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="Authentication service misconfigured",
        ) from exc
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=401,
            detail="Token expired",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    except (jwt.InvalidTokenError, ValueError):
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.post("/register", status_code=201)
async def register(body: RegisterRequest, request: Request):
    """Create a new user account and send a signed email verification link."""
    _check_ip_rate_limit(_get_client_ip(request))
    ok, msg, raw_verify_token = await asyncio.to_thread(
        functools.partial(
            _svc().register,
            email=body.email,
            username=body.username,
            password=body.password,
            # Public self-service signup must be least-privilege. Never inherit
            # the service default ("trader"), which grants trade-execution.
            role="user",
        )
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg) from None

    if raw_verify_token:
        # Wrap the raw opaque token in a signed envelope so the link is
        # self-expiring and tamper-evident without a DB timestamp lookup.
        signed_verify_token = _make_signed_token(
            {"tok": raw_verify_token, "email": body.email},
            salt=_SALT_EMAIL_VERIFY,
            max_age_seconds=_EMAIL_VERIFY_TTL,
        )
        try:
            from core.email_service import send_verification_email

            send_verification_email(body.email, body.username, signed_verify_token)
        except Exception as _e:
            logger.warning("Verification email failed: %s", _e)
    else:
        signed_verify_token = None

    # Auto-assign FREE tier so paper trading works immediately after signup.
    try:
        from monetization.subscription import SubscriptionTier, subscription_manager

        new_user = await asyncio.to_thread(_svc().get_user_by_email, body.email)
        user_uuid = new_user.id if new_user else None
        if user_uuid:
            existing = subscription_manager.get_user_subscription(user_uuid)
            if not existing:
                subscription_manager.create_subscription(user_uuid, SubscriptionTier.FREE)
                logger.info("FREE tier assigned to new user %s (id=%s)", body.username, user_uuid)
        else:
            logger.warning("Could not resolve UUID for new user %s — free tier skipped", body.username)
    except Exception as _tier_err:
        logger.debug("Free tier assignment skipped: %s", _tier_err)

    response = {"message": msg}
    # Expose signed token only in APP_ENV=test so CI can verify without SMTP.
    if signed_verify_token and os.getenv("APP_ENV", "").lower() == "test":
        response["_dev_verify_token"] = signed_verify_token
    return response


@router.get("/verify-email")
async def verify_email(token: str):
    """Verify email address from a signed link token.

    The token is a URLSafeTimedSerializer envelope.  Signature and expiry
    are validated before any DB lookup so forged or expired tokens are
    rejected without a database round-trip.  The inner raw token is then
    passed to the service for one-time-use hash validation.
    """
    # 1. Verify outer signature and expiry — fast, no DB hit
    payload = _verify_signed_token(token, _SALT_EMAIL_VERIFY, _EMAIL_VERIFY_TTL)
    if payload is None:
        raise HTTPException(status_code=400, detail="Invalid or expired verification link") from None

    # 2. Extract the raw opaque token stored in the DB as a SHA-256 hash
    raw_token = payload.get("tok") if isinstance(payload, dict) else None
    if not raw_token:
        raise HTTPException(status_code=400, detail="Malformed verification token") from None

    # 3. Service validates one-time-use hash and marks the account verified
    ok, msg = await asyncio.to_thread(_svc().verify_email, raw_token)
    if not ok:
        raise HTTPException(status_code=400, detail=msg) from None
    return {"message": msg}


@router.post("/resend-verification")
async def resend_verification(body: ForgotPasswordRequest, request: Request):
    """Re-send the email-verification link.

    Answers uniformly whether or not the address exists. Previously an unknown
    address got 400 "Email not found" while a known one got 200 — so this
    endpoint enumerated the user table for anyone who could call it, even though
    its sibling /forgot-password was written specifically to avoid that
    (pre-launch finding Q-02).

    "Email already verified" is also folded into the uniform response: it is a
    different message, and knowing an address is registered *and* verified is
    strictly more than the caller should learn from an unauthenticated endpoint.
    """
    _check_ip_rate_limit(_get_client_ip(request))
    ok, msg, raw_verify_token = await asyncio.to_thread(_svc().resend_verification, body.email)
    if not ok:
        # Log the real reason server-side; tell the caller nothing that
        # distinguishes a known address from an unknown one.
        logger.info("resend-verification declined: %s", msg)
        return {"message": _ENUMERATION_SAFE_VERIFY_MESSAGE}
    if raw_verify_token:
        signed_verify_token = _make_signed_token(
            {"tok": raw_verify_token, "email": body.email},
            salt=_SALT_EMAIL_VERIFY,
            max_age_seconds=_EMAIL_VERIFY_TTL,
        )
        try:
            from core.email_service import send_verification_email

            user = await asyncio.to_thread(_svc().get_user_by_email, body.email)
            username = user.username if user else body.email
            send_verification_email(body.email, username, signed_verify_token)
        except Exception as _e:
            logger.warning("Resend verification email failed: %s", _e)
    return {"message": _ENUMERATION_SAFE_VERIFY_MESSAGE}


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    _rl: None = Depends(_login_rate_limit_dep),
):
    """Authenticate and receive access + refresh tokens.

    Accepts either ``email`` or ``username`` in the request body.
    When a username is supplied it is resolved to an email before
    the credential check so the auth service always works with emails.

    On success, sets an HttpOnly ``hopefx_access_token`` cookie and an
    HttpOnly ``hopefx_refresh_token`` cookie (scoped to /api/auth/refresh).
    The SPA reads the new access token from the JSON response body and keeps
    it in Zustand memory only — never in localStorage.
    """
    if not body.email and not body.username:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Either 'email' or 'username' is required.",
        )

    # Rate limit enforced via Depends(_login_rate_limit_dep) on the route decorator.
    ip = _client_ip(request)
    device = request.headers.get("User-Agent", "")

    identifier = body.resolved_email  # normalised email or username
    if identifier is None:
        raise HTTPException(status_code=422, detail="Either 'email' or 'username' is required.")

    # If the identifier is not an email address, resolve username → email.
    resolved_email = identifier
    if identifier and "@" not in identifier:
        try:
            user_obj = await _auth_to_thread(_svc().get_user_by_username, identifier)
            if user_obj and isinstance(user_obj.email, str) and user_obj.email:
                resolved_email = user_obj.email
            else:
                # Unknown username — return generic 401 (no user enumeration)
                raise HTTPException(status_code=401, detail="Invalid credentials") from None
        except HTTPException:
            raise
        except Exception as _exc:
            logger.debug("Username lookup failed: %s", _exc)
            raise HTTPException(status_code=401, detail="Invalid credentials") from _exc

    try:
        ok, msg, tokens = await _auth_to_thread(
            _svc().login,
            email=resolved_email,
            password=body.password,
            ip_address=ip,
            device_info=device,
            totp_code=body.totp_code,
        )
    except Exception as _login_exc:
        logger.error("Login service error for %s: %s", resolved_email, _login_exc, exc_info=True)
        # This handler is deliberately broad — login can fail for many reasons
        # and none of them should be an unhandled 500. Only one of them is the
        # revocation store, and saying so is the difference between an operator
        # checking Redis and an operator guessing (F-33).
        from auth.service import AUTH_STORE_UNAVAILABLE_DETAIL, TokenRevocationUnavailable

        _detail = (
            AUTH_STORE_UNAVAILABLE_DETAIL
            if isinstance(_login_exc, TokenRevocationUnavailable)
            else "Authentication service temporarily unavailable"
        )
        raise HTTPException(status_code=503, detail=_detail) from _login_exc

    if not ok:
        raise HTTPException(status_code=401, detail=msg)

    # Guard: service should always return a token dict on success, but be
    # defensive so a None tokens dict doesn't cause an AttributeError below.
    if not tokens or not isinstance(tokens, dict):
        logger.error("Login service returned ok=True but tokens=%r for %s", tokens, resolved_email)
        raise HTTPException(status_code=500, detail="Authentication service error")

    # Fire-and-forget login alert (non-blocking)
    try:
        from core.email_service import send_login_alert

        user = tokens.get("user", {})
        username = user.get("username") if isinstance(user, dict) else None
        alert_name = username if isinstance(username, str) and username else resolved_email
        send_login_alert(resolved_email, alert_name, ip, device[:80])
    except Exception as _exc:
        logger.debug("Suppressed exception: %s", _exc)

    # Set access token as a cookie so browser navigation to protected pages
    # (e.g. /superadmin) works without JS injecting the Authorization header.
    # Not HttpOnly — the React SPA reads it to populate the auth store on
    # page refresh. Secure flag is set in production/staging only.
    access_token = tokens.get("access_token", "")
    refresh_token_val = tokens.get("refresh_token", "")
    _secure, _samesite = _cookie_flags(request)

    if access_token:
        # Cookie max_age must match the JWT TTL exactly — use the canonical
        # function so both always read the same env var with the same default.
        from auth.jwt import _get_access_token_expire_minutes as _jwt_expire_min

        _max_age = _jwt_expire_min() * 60
        response.set_cookie(
            key="hopefx_access_token",
            value=access_token,
            max_age=_max_age,
            httponly=True,
            samesite=_samesite,
            secure=_secure,
            path="/",
        )

    if refresh_token_val:
        # Refresh token cookie — HttpOnly so JS cannot read it (XSS protection).
        # Used by the /refresh endpoint as a fallback when the body is empty.
        _refresh_max_age = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "30")) * 86400
        response.set_cookie(
            key="hopefx_refresh_token",
            value=refresh_token_val,
            max_age=_refresh_max_age,
            httponly=True,
            samesite=_samesite,
            secure=_secure,
            path="/api/auth/refresh",  # Scope to refresh endpoint only
        )

    return tokens


@router.post("/refresh")
async def refresh(body: RefreshRequest, request: Request, response: Response):
    """Rotate refresh token. Returns new access + refresh token pair.

    The refresh token is read from the request body (``refresh_token`` field)
    or, as a fallback, from the ``hopefx_refresh_token`` cookie so that
    cookie-only clients (e.g. server-side rendering) work without JS.

    The current access token (Authorization header or hopefx_access_token
    cookie) is blacklisted immediately after rotation so it cannot be reused
    even within its remaining TTL.
    """
    # Token rotations are NOT credential guesses — they get their own (much
    # higher) rate bucket so a refresh storm can never lock the user out of
    # the login endpoint.
    _check_ip_rate_limit(_get_client_ip(request), kind="refresh")
    # Resolve token: body → cookie → 401
    body_token = body.refresh_token or None
    cookie_token = request.cookies.get("hopefx_refresh_token") or None
    refresh_token = body_token or cookie_token
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="refresh_token is required (body or cookie)",
        )
    # Extract the old access token so service.refresh() can blacklist it.
    # Try Authorization header first, then the access-token cookie.
    old_access_token: str | None = None
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        old_access_token = auth_header[7:].strip() or None
    if not old_access_token:
        old_access_token = request.cookies.get("hopefx_access_token") or None

    try:
        ok, msg, tokens = await asyncio.to_thread(
            functools.partial(
                _svc().refresh,
                refresh_token,
                ip_address=_client_ip(request),
                old_access_token=old_access_token,
            )
        )
    except Exception as exc:
        from auth.service import AUTH_STORE_UNAVAILABLE_DETAIL, TokenRevocationUnavailable

        if isinstance(exc, TokenRevocationUnavailable):
            raise HTTPException(
                status_code=503,
                detail=AUTH_STORE_UNAVAILABLE_DETAIL,
            ) from exc
        raise
    if not ok and body_token and cookie_token and cookie_token != body_token:
        # Healing retry: a stale body token (the page rotated in another tab, or
        # the WebSocket handshake rotated while a REST call held the old one)
        # must not end a session whose refresh cookie is still valid. Only this
        # direction is allowed — a rejected *cookie* never makes a body token
        # acceptable, and a token revoked without being rotated is refused here
        # exactly as it was before.
        try:
            healed_ok, healed_msg, healed_tokens = await asyncio.to_thread(
                functools.partial(
                    _svc().refresh,
                    cookie_token,
                    ip_address=_client_ip(request),
                    old_access_token=old_access_token,
                )
            )
        except Exception as exc:
            from auth.service import AUTH_STORE_UNAVAILABLE_DETAIL, TokenRevocationUnavailable

            if isinstance(exc, TokenRevocationUnavailable):
                raise HTTPException(
                    status_code=503,
                    detail=AUTH_STORE_UNAVAILABLE_DETAIL,
                ) from exc
            raise
        if healed_ok:
            logger.info(
                "refresh: the body token was refused (%s) but this request's refresh cookie was valid — session healed",
                msg,
            )
            ok, msg, tokens = healed_ok, healed_msg, healed_tokens
    if not ok:
        raise HTTPException(status_code=401, detail=msg) from None
    # Rotate the access token cookie to match the new token TTL exactly.
    new_access = tokens.get("access_token", "")
    if new_access:
        _secure, _samesite = _cookie_flags(request)
        from auth.jwt import _get_access_token_expire_minutes as _jwt_expire_min

        _max_age = _jwt_expire_min() * 60
        response.set_cookie(
            key="hopefx_access_token",
            value=new_access,
            max_age=_max_age,
            httponly=True,
            samesite=_samesite,
            secure=_secure,
            path="/",
        )
    # Rotate the refresh token cookie as well so the new token is persisted.
    new_refresh = tokens.get("refresh_token", "")
    if new_refresh:
        _secure, _samesite = _cookie_flags(request)
        _refresh_max_age = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "30")) * 86400
        response.set_cookie(
            key="hopefx_refresh_token",
            value=new_refresh,
            max_age=_refresh_max_age,
            httponly=True,
            samesite=_samesite,
            secure=_secure,
            path="/api/auth/refresh",
        )
    return tokens


@router.post("/logout")
async def logout(
    body: LogoutRequest,
    request: Request,
    response: Response,
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
):
    """Revoke the current session and blacklist the access token."""
    access_token = body.access_token or (credentials.credentials if credentials else None)
    try:
        await asyncio.to_thread(functools.partial(_svc().logout, body.refresh_token, access_token=access_token))
    except Exception as exc:
        from auth.service import TokenRevocationUnavailable

        if isinstance(exc, TokenRevocationUnavailable):
            raise HTTPException(
                status_code=503,
                detail="Logout could not be completed; the access token may still be active",
            ) from exc
        raise
    # Clear both auth cookies set on login, with the SameSite they were set with
    _, _samesite = _cookie_flags(request)
    response.delete_cookie(key="hopefx_access_token", path="/", samesite=_samesite)
    response.delete_cookie(key="hopefx_refresh_token", path="/api/auth/refresh", samesite=_samesite)
    return {"message": "Logged out successfully"}


@router.post("/logout-all")
async def logout_all(user_id: str = Depends(_get_current_user_id)):
    """Revoke all active sessions for the current user."""
    await asyncio.to_thread(_svc().logout_all, user_id)
    return {"message": "All sessions revoked"}


# ── Session management ────────────────────────────────────────────────────────


@router.get("/sessions")
async def list_sessions(user_id: str = Depends(_get_current_user_id)):
    """Return all active (non-revoked, non-expired) sessions for the current user."""
    sessions: list[dict] = []
    try:
        from database.connection import SessionLocal
        from database.user_models import UserSession

        db = SessionLocal()
        try:
            now = datetime.now(UTC)
            rows = (
                db.query(UserSession)
                .filter(
                    UserSession.user_id == user_id,
                    UserSession.is_revoked == False,
                    UserSession.expires_at > now,
                )
                .order_by(UserSession.created_at.desc())
                .all()
            )
            sessions = [
                {
                    "session_id": s.id,
                    "ip_address": s.ip_address,
                    "device_info": s.device_info,
                    "created_at": s.created_at.isoformat() if s.created_at else None,
                    "expires_at": s.expires_at.isoformat() if s.expires_at else None,
                    "revoked_at": s.revoked_at.isoformat() if s.revoked_at else None,
                    "is_revoked": s.is_revoked,
                }
                for s in rows
            ]
        finally:
            db.close()
    except Exception as exc:
        # An empty list is not a neutral answer here — it is the answer that
        # means "you have no sessions". Returning it when the query failed
        # tells someone auditing their account that nobody else is logged in,
        # which is the one conclusion this endpoint must never manufacture.
        # Failing closed is the honest response: the caller learns the list is
        # unknown, not that it is empty.
        logger.error("list_sessions failed for user %s: %s", user_id, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Sessions could not be listed; the session list is unknown, not empty",
        ) from exc
    return {"sessions": sessions}


@router.delete("/sessions/{session_id}")
async def revoke_session(session_id: str, user_id: str = Depends(_get_current_user_id)):
    """Revoke a specific session by ID. Only the owning user can revoke their own sessions."""
    try:
        from database.connection import SessionLocal
        from database.user_models import UserSession

        db = SessionLocal()
        try:
            s = db.query(UserSession).filter_by(id=session_id, user_id=user_id).first()
            if s is None:
                # Nothing to revoke, or it belongs to somebody else. Returning
                # success is deliberate: it keeps the call idempotent and tells
                # the caller nothing about whether the id exists. This is
                # *not* the same as a write that failed, which is handled
                # below.
                return {"message": "Session revoked"}
            s.is_revoked = True
            s.revoked_at = datetime.now(UTC)
            db.commit()
        finally:
            db.close()
    except Exception as exc:
        # "Session revoked" over a failed write is a lie that costs something.
        # Revocation is the control you reach for when you believe a session is
        # compromised; telling the caller it succeeded when the write never
        # landed leaves the session live *and* stops them from trying again.
        # A 503 is the only honest answer — and it is a 503 rather than a 500
        # because the caller losing access to a database is an availability
        # problem, so retrying is reasonable.
        logger.error("revoke_session failed for user %s: %s", user_id, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session revocation failed; the session may still be active",
        ) from exc
    return {"message": "Session revoked"}


@router.delete("/sessions")
async def revoke_all_sessions(user_id: str = Depends(_get_current_user_id)):
    """Revoke all sessions for the current user (alias for logout-all)."""
    await asyncio.to_thread(_svc().logout_all, user_id)
    return {"message": "All sessions revoked"}


@router.post("/forgot-password")
async def forgot_password(body: ForgotPasswordRequest, request: Request):
    """Request a password reset link.

    Always returns 200 to prevent email enumeration.  The reset link
    carries a signed token (URLSafeTimedSerializer) so expiry is enforced
    by the signature — no DB timestamp lookup required on redemption.
    """
    _check_ip_rate_limit(_get_client_ip(request))
    # Minting, hashing, signing and sending all live in auth/password_reset.py
    # so the admin-triggered reset cannot drift onto a different expiry, salt or
    # hashing choice. A send failure stays non-fatal here: this response must
    # look identical whether or not the address is registered.
    try:
        from auth.password_reset import send_password_reset_for_email

        signed_reset_token = await asyncio.to_thread(send_password_reset_for_email, body.email)
    except Exception as _e:
        logger.warning("Password reset email failed: %s", _e)
        signed_reset_token = None

    # Return one fixed string rather than `msg`. The status code was already
    # always 200 and the docstring above already claimed enumeration was
    # prevented, but the *body* still distinguished the two cases:
    # request_password_reset() returns "Password reset email sent" for a known
    # address and "If that email is registered, a reset link has been sent." for
    # an unknown one. Two different strings is all an attacker needs, so the
    # uniform status code bought nothing (pre-launch finding Q-02).
    response = {"message": _ENUMERATION_SAFE_RESET_MESSAGE}
    if signed_reset_token and os.getenv("APP_ENV", "").lower() == "test":
        response["_dev_reset_token"] = signed_reset_token
    return response


@router.post("/reset-password")
async def reset_password(body: ResetPasswordRequest, request: Request):
    """Set a new password using a signed reset token.

    The outer signed envelope is verified first (signature + expiry).
    The inner raw token is then passed to the service for one-time-use
    hash validation and the actual password update.
    """
    _check_ip_rate_limit(_get_client_ip(request))

    # 1. Verify outer signature and expiry
    payload = _verify_signed_token(body.token, _SALT_PASSWORD_RESET, _PASSWORD_RESET_TTL)
    if payload is None:
        raise HTTPException(status_code=400, detail="Invalid or expired reset link") from None

    # 2. Extract raw token for DB one-time-use check
    raw_token = payload.get("tok") if isinstance(payload, dict) else None
    if not raw_token:
        raise HTTPException(status_code=400, detail="Malformed reset token") from None

    # 3. Service validates hash, updates password, revokes all sessions
    ok, msg = await asyncio.to_thread(functools.partial(_svc().reset_password, raw_token, body.new_password))
    if not ok:
        raise HTTPException(status_code=400, detail=msg) from None
    return {"message": msg}


@router.post("/2fa/setup")
async def setup_2fa(user_id: str = Depends(_get_current_user_id)):
    """Generate TOTP secret and QR code URI. Call /2fa/confirm to activate."""
    ok, uri_or_msg, secret = await asyncio.to_thread(_svc().setup_2fa, user_id)
    if not ok:
        raise HTTPException(status_code=400, detail=uri_or_msg) from None
    return {
        "provisioning_uri": uri_or_msg,
        "secret": secret,
        "message": "Scan the QR code then call /auth/2fa/confirm with a valid code",
    }


@router.post("/2fa/confirm")
async def confirm_2fa(
    body: TOTPConfirmRequest,
    user_id: str = Depends(_get_current_user_id),
):
    """Confirm 2FA setup with a valid TOTP code to activate it."""
    ok, msg = await asyncio.to_thread(_svc().confirm_2fa, user_id, body.code)
    if not ok:
        raise HTTPException(status_code=400, detail=msg) from None
    return {"message": msg}


@router.post("/2fa/disable")
async def disable_2fa(
    body: TOTPDisableRequest,
    user_id: str = Depends(_get_current_user_id),
):
    """Disable 2FA. Requires a valid TOTP code to confirm."""
    ok, msg = await asyncio.to_thread(_svc().disable_2fa, user_id, body.code)
    if not ok:
        raise HTTPException(status_code=400, detail=msg) from None
    return {"message": msg}


@router.get("/me")
async def get_me(user_id: str = Depends(_get_current_user_id)):
    """Return current user profile."""
    user = await asyncio.to_thread(_svc().get_user_by_id, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found") from None
    return {
        "id": user.id,
        "email": user.email,
        "username": user.username,
        "role": user.role,
        "status": user.status,
        "is_email_verified": user.is_email_verified,
        "kyc_status": user.kyc_status,
        "totp_enabled": user.totp_enabled,
        "plan": getattr(user, "plan", "free"),
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


# ── CSRF double-submit cookie ─────────────────────────────────────────────────
# Pattern: server issues a random token as a cookie (SameSite from _cookie_flags) and
# returns it in the JSON body.  The SPA reads the body value and echoes it
# back in the X-CSRF-Token request header on every state-changing call.
# The middleware (core/middleware.py) calls validate_csrf_token() to compare
# the header value against the cookie using a constant-time HMAC comparison
# so timing attacks cannot distinguish a wrong token from a missing one.
#
# Why HMAC comparison instead of == ?
#   Plain string equality short-circuits on the first differing byte, leaking
#   timing information.  hmac.compare_digest() always runs in constant time.

_CSRF_COOKIE_NAME = "hopefx_csrf"
_CSRF_HEADER_NAME = "X-CSRF-Token"
_CSRF_TOKEN_BYTES = 32
_CSRF_COOKIE_MAX_AGE = 3600  # 1 hour

# Paths that are exempt from CSRF validation (GET/HEAD/OPTIONS are always
# exempt; these are POST paths that must work without a prior cookie fetch,
# e.g. OAuth callbacks and webhook receivers). Exact paths are kept separate
# from true nested prefixes so ``/api/auth/login-evil`` cannot inherit login's
# exemption by sharing only its textual prefix.
_CSRF_EXEMPT_PATHS: frozenset[str] = frozenset(
    {
        "/api/auth/login",
        "/api/auth/register",
        "/api/auth/refresh",
        "/api/auth/forgot-password",
        "/api/auth/reset-password",
        "/api/auth/verify-email",
        "/api/billing/webhook",
        "/api/payments/webhook",
        "/api/health",
        "/api/auth/csrf-token",
    }
)
_CSRF_EXEMPT_PREFIXES: tuple[str, ...] = (
    "/api/billing/webhook/",
    "/api/payments/webhook/",
    "/api/webhooks/",  # Inbound webhooks (TradingView etc.) — HMAC-authenticated
)

_CSRF_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def validate_csrf_token(request: Request) -> bool:
    """Return True if the request passes CSRF validation.

    Exempt conditions (always pass):
    - Safe HTTP methods (GET, HEAD, OPTIONS)
    - Paths in _CSRF_EXEMPT_PREFIXES
    - CSRF cookie not yet issued (first-visit grace — cookie absent)

    Validation: constant-time HMAC comparison of the X-CSRF-Token header
    value against the hopefx_csrf cookie value.
    """
    if request.method in _CSRF_SAFE_METHODS:
        return True

    path = request.url.path
    if path in _CSRF_EXEMPT_PATHS:
        return True
    for prefix in _CSRF_EXEMPT_PREFIXES:
        if path.startswith(prefix):
            return True

    cookie_val = request.cookies.get(_CSRF_COOKIE_NAME)
    if not cookie_val:
        # Cookie not yet issued — first-visit grace period.
        # The client must call GET /api/auth/csrf-token before submitting forms.
        return False

    header_val = request.headers.get(_CSRF_HEADER_NAME, "")
    if not header_val:
        return False

    # Constant-time comparison — prevents timing oracle attacks
    return hmac.compare_digest(
        cookie_val.encode("utf-8"),
        header_val.encode("utf-8"),
    )


@router.get("/csrf-token")
async def get_csrf_token(request: Request, response: Response) -> dict:
    """Issue a CSRF token.

    Sets a ``hopefx_csrf`` cookie (SameSite and Secure from ``_cookie_flags``,
    the same helper as every auth cookie) and returns the token in the JSON
    body.  The SPA must include this value as the ``X-CSRF-Token`` header on all
    state-changing requests (POST, PUT, PATCH, DELETE).

    Call once on page load before submitting any form.
    """
    token = secrets.token_hex(_CSRF_TOKEN_BYTES)
    secure, samesite = _cookie_flags(request)
    response.set_cookie(
        key=_CSRF_COOKIE_NAME,
        value=token,
        max_age=_CSRF_COOKIE_MAX_AGE,
        httponly=False,  # JS must read it to set the header
        samesite=samesite,
        secure=secure,
        path="/",
    )
    return {"csrf_token": token}


class _FreeTierBody(BaseModel):
    """Body for POST /activate-free-tier.

    `user_id` is deliberately absent. It used to be client-supplied on a route
    with no authentication at all, and this endpoint both creates
    subscriptions and attributes affiliate referrals — so any anonymous caller
    could grant a subscription to any user id, or farm commission against one.
    The account now comes from the access token.

    A client that still sends `user_id` is not rejected: pydantic ignores
    unknown fields, and refusing them would break a stale mobile build at
    signup. It is simply never read, and
    `test_a_body_supplied_user_id_is_ignored` holds that line.
    """

    ref_code: str | None = None


@router.post("/activate-free-tier", status_code=status.HTTP_201_CREATED)
async def activate_free_tier(
    body: _FreeTierBody,
    user_id: str = Depends(_get_current_user_id),
):
    """
    Assign the new-user Starter trial immediately after registration.

    The account comes from the access token. This route is exempt from CSRF
    (see `_CSRF_EXEMPT_PREFIXES` in core/middleware.py) because it can run
    before the session cookie is set, but CSRF exemption is not authentication
    exemption: registration issues a token, `Register.tsx` logs in and stores
    it, and this endpoint reads it back.

    Shares `api.billing.grant_free_trial` with the billing alias so the two
    URLs cannot grant different products.
    """
    from api.billing import grant_free_trial

    try:
        return await grant_free_trial(user_id, body.ref_code)
    except Exception as exc:
        # There used to be a fallback here: create a FREE subscription
        # directly, and if *that* failed too, return "Free tier activated."
        # anyway. Reporting success when nothing was granted is the wrong
        # answer for the same reason it is wrong everywhere else — the caller
        # believes the account is provisioned, so nothing retries and the
        # problem surfaces later as a missing subscription with no cause.
        #
        # The fallback was also the code path that actually ran: the
        # delegation above it called a FastAPI handler by hand, so `user` was
        # never resolved from `Depends` and `user.sub` raised on every
        # request. Removing it removes the divergence too.
        logger.error("activate_free_tier failed for user %s: %s", user_id, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Free tier activation failed; no subscription was created",
        ) from exc
