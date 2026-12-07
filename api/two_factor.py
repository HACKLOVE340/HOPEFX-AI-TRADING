# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
api/two_factor.py
=================
Two-Factor Authentication (TOTP) endpoints.

Routes
------
POST /api/2fa/setup        — generate TOTP secret + QR URI (auth required)
POST /api/2fa/verify       — verify code and activate 2FA (auth required)
POST /api/2fa/disable      — disable 2FA (auth required, code required)
GET  /api/2fa/backup-codes — generate one-time backup codes (auth required)
GET  /api/2fa/status       — check whether 2FA is enabled (auth required)

All user_id values are taken from the JWT — never from the request body —
to prevent one user from modifying another's 2FA state.

Persistence: db_store (configurations table) with in-memory fallback.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import struct
import time

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.auth import TokenPayload, get_current_user
from api.db_store import db_delete, db_get, db_set_or_refuse
from auth.service import decrypt_totp_secret, encrypt_totp_secret

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/2fa", tags=["Two-Factor Auth"])

# ── In-memory fallback (used when DB unavailable) ─────────────────────────────
_secrets_mem: dict[str, str] = {}
_enabled_mem: dict[str, bool] = {}
_backup_codes_mem: dict[str, list] = {}

_KEY_SECRET = "2fa:secret:{}"  # nosec B105 - Redis key template, not a password  # pragma: allowlist secret  # noqa: S105
_KEY_ENABLED = "2fa:enabled:{}"
_KEY_BACKUP = "2fa:backup:{}"


# ── Persistence helpers ───────────────────────────────────────────────────────


def _get_secret(user_id: str) -> str | None:
    val = db_get(_KEY_SECRET.format(user_id))
    if val is not None:
        return str(val)
    stored = _secrets_mem.get(user_id)
    return decrypt_totp_secret(stored) if stored else None


def _set_secret(user_id: str, secret: str) -> None:
    """Persist the TOTP secret, or refuse to say the account has one.

    Durable write first, in-process fallback second — the order is the fix. Under the old
    order a `False` from the store left the secret only in `_secrets_mem`, enrolment
    reported success, and the second factor disappeared at the next restart: the exact
    failure the enrolment screen exists to prevent. Refusing before touching memory also
    means a refusal has nothing to roll back, which matters because there is no
    transaction spanning a key-value write and a dict.

    The memory map is still populated, and still with ciphertext: it is the read path for
    a process whose store row exists but cannot be re-read yet, not a substitute for one.
    """
    # Encrypt before either persistence path. The helper refuses to return
    # plaintext when CONFIG_ENCRYPTION_KEY is missing.
    encrypted = encrypt_totp_secret(secret)
    db_set_or_refuse(_KEY_SECRET.format(user_id), secret, what="Your 2FA secret", changed_by="2fa")
    _secrets_mem[user_id] = encrypted


def _del_secret(user_id: str) -> None:
    _secrets_mem.pop(user_id, None)
    db_delete(_KEY_SECRET.format(user_id))


def _get_enabled(user_id: str) -> bool:
    val = db_get(_KEY_ENABLED.format(user_id))
    if val is not None:
        return bool(val)
    return _enabled_mem.get(user_id, False)


def _set_enabled(user_id: str, value: bool) -> None:
    """Turn 2FA on or off for real, or refuse.

    This flag is what `POST /api/2fa/verify` reports as activation, so a discarded `False`
    means an account believes it is protected until the process recycles. Refusing is right
    in both directions: an activation that 503s is retried while the authenticator is still
    open, and a *removal* that 503s leaves the user annoyed at a second factor that still
    works — the safe half of the asymmetry, against a user told "disabled" and then blocked
    at the next login with no record of why.
    """
    db_set_or_refuse(
        _KEY_ENABLED.format(user_id),
        value,
        what="2FA activation" if value else "2FA removal",
        changed_by="2fa",
    )
    _enabled_mem[user_id] = value


def _get_backup_codes(user_id: str) -> list:
    val = db_get(_KEY_BACKUP.format(user_id))
    if isinstance(val, list):
        return val
    return _backup_codes_mem.get(user_id, [])


def _set_backup_codes(user_id: str, codes: list) -> None:
    """Replace the backup-code set durably, refusing if the write did not land.

    Two hazards meet on one line. On generation the route hands the caller codes in the
    response body: if the store refused, those codes are believed and never honoured, and
    the recovery path is gone precisely when it is needed. On consumption the list written
    here is the *remaining* set, so a discarded `False` leaves a spent code live in the
    store and reusable after a restart — in a flow whose single-use property is the only
    reason it is trusted as a second factor at all.
    """
    db_set_or_refuse(_KEY_BACKUP.format(user_id), codes, what="Your backup codes", changed_by="2fa")
    _backup_codes_mem[user_id] = codes


def _del_backup_codes(user_id: str) -> None:
    _backup_codes_mem.pop(user_id, None)
    db_delete(_KEY_BACKUP.format(user_id))


# ── TOTP helpers (RFC 6238, SHA-1, 30 s, 6 digits) ───────────────────────────


def _base32_secret() -> str:
    raw = secrets.token_bytes(20)
    return base64.b32encode(raw).decode().rstrip("=")


def _totp(secret_b32: str, t: int | None = None) -> str:
    if t is None:
        t = int(time.time()) // 30
    key = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8))
    msg = struct.pack(">Q", t)
    # nosec B324 — SHA-1 is mandated by RFC 6238 (TOTP) and RFC 4226 (HOTP).
    # All TOTP authenticator apps (Google Authenticator, Authy, etc.) require
    # HMAC-SHA1 for interoperability.  This is not a password hash.
    h = hmac.new(key, msg, hashlib.sha1).digest()  # nosec B324
    offset = h[-1] & 0x0F
    code = struct.unpack(">I", h[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code % 1_000_000).zfill(6)


def _verify_totp(secret_b32: str, code: str, window: int = 1, *, user_id: str | None = None) -> bool:
    """Accept codes within ±window time steps to handle clock skew.

    With ``user_id``, the matched step is claimed in ``auth.totp_replay``, so the
    same user cannot use it twice (TRB-10). Both route call sites pass it.
    """
    t = int(time.time()) // 30
    for i in range(-window, window + 1):
        if hmac.compare_digest(_totp(secret_b32, t + i), str(code)):
            if user_id is None:
                return True
            from auth.totp_replay import claim

            return claim(user_id, t + i, t)
    return False


def _verify_backup_code(user_id: str, code: str) -> bool:
    """Consume a backup code (one-time use). Returns True if valid."""
    codes = _get_backup_codes(user_id)
    code_upper = code.upper()
    if code_upper in codes:
        codes.remove(code_upper)
        _set_backup_codes(user_id, codes)
        return True
    return False


def _otpauth_uri(secret: str, user_id: str, issuer: str = "HOPEFX") -> str:
    return f"otpauth://totp/{issuer}:{user_id}?secret={secret}&issuer={issuer}&algorithm=SHA1&digits=6&period=30"


# ── Models ────────────────────────────────────────────────────────────────────


class SetupResponse(BaseModel):
    """Everything the client needs to render the enrolment QR *locally*.

    There is deliberately no ``qr_url`` field. This response used to carry
    ``https://api.qrserver.com/v1/create-qr-code/?...&data=<otpauth uri>``, and
    the otpauth URI **is** the TOTP shared secret — handing it to a third-party
    image service, together with the user identifier, defeats the second factor
    for anyone able to read those request logs. (It was not even URL-encoded, so
    the secret sat in the query string verbatim.)

    ``api/mobile.py`` uses the same service for the app-store QR codes and that
    remains fine: those encode public URLs with nothing confidential in them.

    Clients must encode ``otpauth_uri`` themselves. The web UI does this with
    the ``qrcode`` package on a canvas — see ``frontend/src/components/QRCode.tsx``.
    """

    secret: str
    otpauth_uri: str


class VerifyRequest(BaseModel):
    code: str = Field(
        ...,
        min_length=6,
        max_length=8,
        description="6-digit TOTP code or 8-character backup code",
    )


class VerifyResponse(BaseModel):
    success: bool
    message: str


class StatusResponse(BaseModel):
    user_id: str
    enabled: bool
    backup_codes_remaining: int


class BackupCodesResponse(BaseModel):
    codes: list[str]
    warning: str


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.post("/setup", response_model=SetupResponse)
async def setup_2fa(
    user: TokenPayload = Depends(get_current_user),
) -> SetupResponse:
    """
    Generate a TOTP secret and QR code URI for the authenticated user.

    Scan the QR code with an authenticator app (Google Authenticator, Authy, etc.)
    then call POST /api/2fa/verify with the first code to activate 2FA.
    The secret is stored but 2FA is not active until verified.
    """
    secret = _base32_secret()
    try:
        _set_secret(user.sub, secret)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="2FA setup is unavailable until encryption is configured",
        ) from exc
    _set_enabled(user.sub, False)

    uri = _otpauth_uri(secret, user.sub)

    logger.info("2FA setup initiated for user %s", user.sub)
    return SetupResponse(secret=secret, otpauth_uri=uri)


@router.post("/verify", response_model=VerifyResponse)
async def verify_2fa(
    req: VerifyRequest,
    user: TokenPayload = Depends(get_current_user),
) -> VerifyResponse:
    """
    Verify a TOTP code and activate 2FA for the authenticated user.

    Also accepts an 8-character backup code (consumed on use).
    """
    secret = _get_secret(user.sub)
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="2FA not set up. Call POST /api/2fa/setup first.",
        )

    # Backup code path (8 hex chars)
    if len(req.code) == 8 and _verify_backup_code(user.sub, req.code):
        logger.info("2FA verified via backup code for user %s", user.sub)
        return VerifyResponse(success=True, message="Verified via backup code.")

    # TOTP path
    if _verify_totp(secret, req.code, user_id=user.sub):
        _set_enabled(user.sub, True)
        logger.info("2FA activated for user %s", user.sub)
        return VerifyResponse(success=True, message="2FA activated successfully.")

    return VerifyResponse(success=False, message="Invalid code. Please try again.")


@router.post("/disable", response_model=VerifyResponse)
async def disable_2fa(
    req: VerifyRequest,
    user: TokenPayload = Depends(get_current_user),
) -> VerifyResponse:
    """
    Disable 2FA after verifying the current TOTP code or a backup code.
    Clears the stored secret and all backup codes.
    """
    if not _get_enabled(user.sub):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="2FA is not enabled for this account.",
        )

    secret = _get_secret(user.sub)
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="2FA state inconsistent — no secret found.",
        )

    valid = (len(req.code) == 8 and _verify_backup_code(user.sub, req.code)) or (
        _verify_totp(secret, req.code, user_id=user.sub)
    )

    if valid:
        _set_enabled(user.sub, False)
        _del_secret(user.sub)
        _del_backup_codes(user.sub)
        logger.info("2FA disabled for user %s", user.sub)
        return VerifyResponse(success=True, message="2FA disabled.")

    return VerifyResponse(success=False, message="Invalid code.")


@router.get("/backup-codes", response_model=BackupCodesResponse)
async def get_backup_codes(
    user: TokenPayload = Depends(get_current_user),
) -> BackupCodesResponse:
    """
    Generate 8 one-time backup codes for account recovery.

    Replaces any previously generated codes. Each code can only be used once.
    """
    if not _get_enabled(user.sub):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="2FA must be enabled before generating backup codes.",
        )

    codes = [secrets.token_hex(4).upper() for _ in range(8)]
    _set_backup_codes(user.sub, codes)
    logger.info("Backup codes regenerated for user %s", user.sub)
    return BackupCodesResponse(
        codes=codes,
        warning="Store these codes securely. Each can only be used once.",
    )


@router.post("/backup-codes/regenerate", response_model=BackupCodesResponse)
async def regenerate_backup_codes(
    user: TokenPayload = Depends(get_current_user),
) -> BackupCodesResponse:
    """Regenerate 8 one-time backup codes, replacing any existing ones."""
    if not _get_enabled(user.sub):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="2FA must be enabled before regenerating backup codes.",
        )
    codes = [secrets.token_hex(4).upper() for _ in range(8)]
    _set_backup_codes(user.sub, codes)
    logger.info("Backup codes regenerated for user %s", user.sub)
    return BackupCodesResponse(
        codes=codes,
        warning="Store these codes securely. Each can only be used once.",
    )


@router.get("/status", response_model=StatusResponse)
async def get_2fa_status(
    user: TokenPayload = Depends(get_current_user),
) -> StatusResponse:
    """Return whether 2FA is enabled and how many backup codes remain."""
    return StatusResponse(
        user_id=user.sub,
        enabled=_get_enabled(user.sub),
        backup_codes_remaining=len(_get_backup_codes(user.sub)),
    )
