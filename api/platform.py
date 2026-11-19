# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Platform Quality API — Tasks 35–41

Task 35 — Session Management (Multi-Device Logout)
  GET    /api/auth/sessions          — list active sessions
  DELETE /api/auth/sessions/{id}     — served by auth/router.py, not here
  DELETE /api/auth/sessions          — revoke all sessions (logout everywhere)

Task 36 — User Admin Panel
  GET    /api/admin/users            — list all users with subscription status
  POST   /api/admin/users/{id}/ban   — ban user
  POST   /api/admin/users/{id}/unban — unban user
  POST   /api/admin/users/{id}/reset-password — trigger password reset
  GET    /api/admin/users/{id}/trades — view user's trades
  POST   /api/admin/users/{id}/impersonate — get impersonation token

Task 37 — Audit Log UI
  GET    /api/admin/audit-log        — paginated audit log with filters
  GET    /api/admin/audit-log/export — CSV export

Task 38 — Redis-backed Rate Limiting (slowapi)
  Configured at app startup in app.py — see setup_rate_limiting()

Task 39 — API Key Management
  GET    /api/settings/api-keys      — list user's API keys
  POST   /api/settings/api-keys      — create named API key
  DELETE /api/settings/api-keys/{id} — revoke API key

Task 40 — Sentry Error Tracking
  Initialized at app startup — see init_sentry()

Task 41 — Feature Flag UI
  GET    /api/admin/feature-flags    — list all flags with current state
  POST   /api/admin/feature-flags/{name}/enable
  POST   /api/admin/feature-flags/{name}/disable
  POST   /api/admin/feature-flags/{name}/override — per-user override
"""

import csv
import io
import logging
import os
import uuid
from datetime import datetime, timezone

UTC = timezone.utc

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from api.auth import TokenPayload, get_current_user, require_role

_require_admin_dep = require_role("admin")

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Platform"])

# ── Redis-backed stores ───────────────────────────────────────────────────────
# All mutable state is stored in Redis so it survives restarts and is shared
# across replicas. Each helper falls back to an in-process dict when Redis is
# unavailable (dev mode / unit tests) so the API surface is unchanged.
#
# Key layout:
#   platform:session:{session_id}   → JSON session dict  (TTL 30 days)
#   platform:audit_log              → Redis list of JSON audit event strings
#   platform:api_key:{key_id}       → JSON key metadata  (no TTL)
#   platform:api_key_hash:{sha256}  → key_id string      (no TTL)

import json as _json
from utils.redaction import redact_url
from typing import Any

_REDIS_SESSION_TTL = 60 * 60 * 24 * 30  # 30 days
_REDIS_AUDIT_MAX = 10_000  # cap audit log list length

# In-process fallback stores (used when Redis is unavailable)
_sessions_fallback: dict[str, dict] = {}
_audit_log_fallback: list[dict] = []
_api_keys_fallback: dict[str, dict] = {}
_api_key_hashes_fallback: dict[str, str] = {}

# Legacy aliases kept so existing code that references _sessions / _api_keys
# directly still works in the fallback path.
_sessions = _sessions_fallback
_audit_log = _audit_log_fallback
_api_keys = _api_keys_fallback
_api_key_hashes = _api_key_hashes_fallback

_users_admin: dict[str, dict] = {}  # user_id → admin view (DB-backed via subscription manager)
_flag_overrides: dict[str, dict[str, bool]] = {}  # flag_name → {user_id: bool}


def _get_sync_redis() -> Any:
    """Return a synchronous Redis client or None when unavailable."""
    try:
        # get_redis_client may be async; use sync variant if available
        from cache.redis_pool import get_sync_client

        return get_sync_client()
    except Exception:
        return None


# ── Session helpers ───────────────────────────────────────────────────────────


def _session_set(session_id: str, data: dict) -> None:
    r = _get_sync_redis()
    if r:
        try:
            r.setex(f"platform:session:{session_id}", _REDIS_SESSION_TTL, _json.dumps(data))
            return
        except Exception as _e:
            logger.debug("Redis session_set failed: %s", _e)
    _sessions_fallback[session_id] = data


def _session_get(session_id: str) -> dict | None:
    r = _get_sync_redis()
    if r:
        try:
            raw = r.get(f"platform:session:{session_id}")
            return _json.loads(raw) if raw else None
        except Exception as _e:
            logger.debug("Redis session_get failed: %s", _e)
    return _sessions_fallback.get(session_id)


def _sessions_for_user(user_id: str) -> list[dict]:
    """Return all sessions belonging to user_id."""
    r = _get_sync_redis()
    if r:
        try:
            keys = r.keys("platform:session:*")
            result = []
            for k in keys:
                raw = r.get(k)
                if raw:
                    s = _json.loads(raw)
                    if s.get("user_id") == user_id:
                        result.append(s)
            return result
        except Exception as _e:
            logger.debug("Redis sessions_for_user failed: %s", _e)
    return [s for s in _sessions_fallback.values() if s.get("user_id") == user_id]


def _session_delete(session_id: str) -> None:
    r = _get_sync_redis()
    if r:
        try:
            r.delete(f"platform:session:{session_id}")
            return
        except Exception as _e:
            logger.debug("Redis session_delete failed: %s", _e)
    _sessions_fallback.pop(session_id, None)


# ── Audit log helpers ─────────────────────────────────────────────────────────


def _audit_append(event: dict) -> None:
    r = _get_sync_redis()
    if r:
        try:
            r.lpush("platform:audit_log", _json.dumps(event))
            r.ltrim("platform:audit_log", 0, _REDIS_AUDIT_MAX - 1)
            return
        except Exception as _e:
            logger.debug("Redis audit_append failed: %s", _e)
    _audit_log_fallback.append(event)


def _audit_list(limit: int = 100, offset: int = 0) -> list[dict]:
    r = _get_sync_redis()
    if r:
        try:
            raws = r.lrange("platform:audit_log", offset, offset + limit - 1)
            return [_json.loads(x) for x in raws]
        except Exception as _e:
            logger.debug("Redis audit_list failed: %s", _e)
    return list(reversed(_audit_log_fallback))[offset : offset + limit]


# ── API key helpers ───────────────────────────────────────────────────────────


def _api_key_set(key_id: str, data: dict) -> None:
    r = _get_sync_redis()
    if r:
        try:
            r.set(f"platform:api_key:{key_id}", _json.dumps(data))
            return
        except Exception as _e:
            logger.debug("Redis api_key_set failed: %s", _e)
    _api_keys_fallback[key_id] = data


def _api_key_get(key_id: str) -> dict | None:
    r = _get_sync_redis()
    if r:
        try:
            raw = r.get(f"platform:api_key:{key_id}")
            return _json.loads(raw) if raw else None
        except Exception as _e:
            logger.debug("Redis api_key_get failed: %s", _e)
    return _api_keys_fallback.get(key_id)


def _api_keys_for_user(user_id: str) -> list[dict]:
    r = _get_sync_redis()
    if r:
        try:
            keys = r.keys("platform:api_key:*")
            result = []
            for k in keys:
                raw = r.get(k)
                if raw:
                    d = _json.loads(raw)
                    if d.get("user_id") == user_id and not d.get("revoked"):
                        result.append(d)
            return result
        except Exception as _e:
            logger.debug("Redis api_keys_for_user failed: %s", _e)
    return [k for k in _api_keys_fallback.values() if k.get("user_id") == user_id and not k.get("revoked")]


def _api_key_hash_set(key_hash: str, key_id: str) -> None:
    r = _get_sync_redis()
    if r:
        try:
            r.set(f"platform:api_key_hash:{key_hash}", key_id)
            return
        except Exception as _e:
            logger.debug("Redis api_key_hash_set failed: %s", _e)
    _api_key_hashes_fallback[key_hash] = key_id


# ── Admin role guard ──────────────────────────────────────────────────────────

# ADMIN_USER_IDS was used by the removed _require_admin() helper which checked
# a comma-separated env var instead of the JWT role claim. All admin routes now
# use require_role("admin") via _require_admin_dep, which enforces the role
# hierarchy defined in api/auth.py. ADMIN_USER_IDS is no longer consulted.


def _client_ip(request: Request) -> str:
    """Extract the real client IP from X-Forwarded-For or request.client."""
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        # X-Forwarded-For may be a comma-separated list; leftmost is the client
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return ""


def _log_audit(user_id: str, event_type: str, detail: str, ip: str = "") -> Any:
    event = {
        "event_id": str(uuid.uuid4()),
        "user_id": user_id,
        "event_type": event_type,
        "detail": detail,
        "ip_address": ip,
        "created_at": datetime.now(UTC).isoformat(),
    }
    _audit_append(event)


# ─────────────────────────────────────────────────────────────────────────────
# Task 35 — Session Management
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/api/auth/sessions")
async def list_sessions(user: TokenPayload = Depends(get_current_user)) -> Any:
    """List all active sessions for the current user."""
    user_sessions = [s for s in _sessions_for_user(user.sub) if not s.get("revoked")]
    return {"sessions": user_sessions, "total": len(user_sessions)}


# ── DELETE /api/auth/sessions/{session_id} lives in auth/router.py ─────────
# It used to be declared here too, with a different contract: this file returned
# `{"revoked": true, "session_id": …}` and a 404 for a session belonging to
# somebody else, while the live handler scopes its lookup to the token subject
# and answers an id it cannot revoke with the same idempotent 200 a nonexistent
# id gets — so the call stays idempotent and does not become an enumeration
# oracle — and raises 503 when the write fails, because "Session revoked" over a
# failed revocation is the one answer that costs an operator their account. Two
# declarations of one path meant anyone auditing this file believed the wrong
# semantics; the duplicate is gone rather than reconciled (owner ruling,
# 2026-11-18, the same call made for the shadowed kill-switch registrar).
# `tests/integration/test_money_and_access_boundaries.py` pins what the live
# route does, so if this file ever re-declares the path, a test says so.


@router.delete("/api/auth/sessions")
async def revoke_all_sessions(request: Request, user: TokenPayload = Depends(get_current_user)) -> Any:
    """Revoke all sessions for the current user (logout everywhere)."""
    count = 0
    for s in _sessions_for_user(user.sub):
        if not s.get("revoked"):
            s["revoked"] = True
            s["revoked_at"] = datetime.now(UTC).isoformat()
            _session_set(s["session_id"], s)
            count += 1
    _log_audit(user.sub, "session.revoke_all", f"All {count} sessions revoked", ip=_client_ip(request))
    return {"revoked": count}


# Helper called by auth router on login to register a session
def register_session(user_id: str, device_info: str = "", ip_address: str = "") -> str:
    session_id = str(uuid.uuid4())
    data = {
        "session_id": session_id,
        "user_id": user_id,
        "device_info": device_info or "Unknown device",
        "ip_address": ip_address,
        "created_at": datetime.now(UTC).isoformat(),
        "revoked": False,
        "revoked_at": None,
    }
    _session_set(session_id, data)
    return session_id


# ─────────────────────────────────────────────────────────────────────────────
# Task 36 — User Admin Panel
# ─────────────────────────────────────────────────────────────────────────────


def _get_users_from_subscriptions() -> dict[str, dict]:
    """
    Build a user view from the live subscription manager.

    Falls back to the in-memory _users_admin cache when the subscription
    manager has no data (e.g. fresh start with no subscribers yet).
    """
    try:
        from monetization.subscription import subscription_manager

        subs = subscription_manager.get_all_subscriptions()
        if subs:
            for sub in subs:
                uid = sub.user_id
                _users_admin[uid] = {
                    "user_id": uid,
                    "email": getattr(sub, "email", f"{uid}@unknown"),
                    "status": sub.status.value if hasattr(sub.status, "value") else str(sub.status),
                    "tier": sub.tier.value if hasattr(sub.tier, "value") else str(sub.tier),
                    "subscription_id": sub.subscription_id,
                    "created_at": sub.created_at.isoformat() if hasattr(sub, "created_at") else "",
                    "expires_at": sub.end_date.isoformat() if hasattr(sub, "end_date") and sub.end_date else None,
                }
    except Exception as exc:
        logger.debug("_get_users_from_subscriptions fallback: %s", exc)
    return _users_admin


@router.get("/api/admin/users")
async def list_users(
    page: int = 1,
    limit: int = 20,
    status_filter: str | None = Query(None, alias="status"),
    admin: TokenPayload = Depends(_require_admin_dep),
) -> Any:
    """List all users with subscription status. Admin only."""
    users = list(_get_users_from_subscriptions().values())
    if status_filter:
        users = [u for u in users if u.get("status") == status_filter]
    start = (page - 1) * limit
    return {
        "users": users[start : start + limit],
        "total": len(users),
        "page": page,
        "pages": max(1, (len(users) + limit - 1) // limit),
    }


@router.post("/api/admin/users/{user_id}/ban")
async def ban_user(user_id: str, request: Request, admin: TokenPayload = Depends(_require_admin_dep)) -> Any:
    """Ban a user. Cancels their subscription and blocks login. Admin only."""
    users = _get_users_from_subscriptions()
    if user_id not in users:
        raise HTTPException(status_code=404, detail="User not found")
    users[user_id]["status"] = "banned"
    # Cancel subscription so they lose platform access immediately
    try:
        from monetization.subscription import subscription_manager

        sub_id = users[user_id].get("subscription_id", "")
        if sub_id:
            subscription_manager.cancel_subscription(sub_id)
    except Exception as exc:
        logger.warning("ban_user.cancel_subscription failed: %s", exc)
    _log_audit(admin.sub, "user.banned", f"User {user_id} banned by admin", ip=_client_ip(request))
    return {"banned": True, "user_id": user_id}


@router.post("/api/admin/users/{user_id}/unban")
async def unban_user(user_id: str, request: Request, admin: TokenPayload = Depends(_require_admin_dep)) -> Any:
    """Unban a user. Admin only."""
    users = _get_users_from_subscriptions()
    if user_id not in users:
        raise HTTPException(status_code=404, detail="User not found")
    users[user_id]["status"] = "active"
    _log_audit(admin.sub, "user.unbanned", f"User {user_id} unbanned by admin", ip=_client_ip(request))
    return {"unbanned": True, "user_id": user_id}


@router.post("/api/admin/users/{user_id}/reset-password")
async def reset_password(user_id: str, request: Request, admin: TokenPayload = Depends(_require_admin_dep)) -> Any:
    """Trigger a password reset email for a user. Admin only."""
    # The `except` used to be the last thing between the admin and a lie: the handler logged a
    # warning and fell through to `{"reset_triggered": true}` below, so "the reset email went
    # out" and "the mailer is down" were the same response, to the person who would not try a
    # second time. An unknown recipient is still answered uniformly on purpose — that is what
    # keeps this route from being an existence oracle — but a failure to *send* is not a
    # nothing-to-learn-about case, so it refuses.
    #
    # (The template it sends is `send_risk_halt_email`, a risk-halt mail reusing its `reason`
    # field for reset wording. Left alone: retargeting an email template is a product call
    # about what users receive, not part of making the answer honest.)
    sent = False
    try:
        from notifications.email_triggers import send_risk_halt_email

        users = _get_users_from_subscriptions()
        recipient = users.get(user_id, {}).get("email", "")
        if recipient:
            send_risk_halt_email(
                reason="A password reset was requested by an administrator. "
                "If you did not request this, contact support@hopefx.io immediately.",
                drawdown_pct=0.0,
                limit_pct=0.0,
                to=recipient,
            )
            sent = True
    except Exception as exc:
        logger.error("reset_password.email_failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=503,
            detail=(
                "The reset email could not be sent, so no reset was triggered. This is not a "
                "claim that the user is unaffected — set a temporary password instead."
            ),
        ) from exc
    _log_audit(
        admin.sub,
        "user.password_reset",
        f"Password reset email {'sent' if sent else 'not sent: no address on file'} for {user_id}",
        ip=_client_ip(request),
    )
    # `reset_triggered` keeps its meaning for the unknown-user case (the request was accepted,
    # and the answer must not distinguish a missing account from an account with no address),
    # but the audit line above now says which of the two happened, because that is the record
    # an operator reads afterwards.
    return {"reset_triggered": True, "email_delivered": sent, "user_id": user_id}


@router.get("/api/admin/users/{user_id}/trades")
async def get_user_trades(
    user_id: str,
    admin: TokenPayload = Depends(_require_admin_dep),
) -> Any:
    """View a user's trade history from the database. Admin only."""
    trades: list[dict] = []
    try:
        from database.connection import get_db
        from database.models import Trade

        # Query real trades if DB is available
        db = next(get_db())
        try:
            rows = db.query(Trade).filter(Trade.user_id == user_id).order_by(Trade.created_at.desc()).limit(100).all()
            trades = [
                {
                    "trade_id": str(r.id),
                    "symbol": r.symbol,
                    "direction": r.direction,
                    "lots": float(r.quantity),
                    "pnl": float(r.pnl) if r.pnl is not None else None,
                    "opened_at": r.created_at.isoformat() if r.created_at else None,
                    "closed_at": r.closed_at.isoformat() if hasattr(r, "closed_at") and r.closed_at else None,
                }
                for r in rows
            ]
        finally:
            db.close()
    except Exception as exc:
        # Not an empty list. This handler used to log at DEBUG and return
        # `{"trades": [], "total": 0}`, which is the exact response a user with no trades
        # gets, shown to the one caller with the authority to act on it — an admin could
        # read an outage as "this account never traded" and close the case on that.
        #
        # Not a 404 either, and the shape is deliberately the one this repository already
        # uses for the distinction (`GET /api/trading/orders/{order_id}/risk-decision`,
        # `api/nucleus.py`): the answer names what it is *not* claiming, so nobody has to
        # infer the difference between "none" and "unknown" from a status code.
        logger.error("get_user_trades.db_unavailable: %s — refusing to report an empty history", exc)
        raise HTTPException(
            status_code=503,
            detail=(
                f"Trade history for {user_id} could not be read — this is not a claim that the "
                "user has no trades. Retry shortly."
            ),
        ) from exc
    return {"trades": trades, "user_id": user_id, "total": len(trades)}


@router.post("/api/admin/users/{user_id}/impersonate")
async def impersonate_user(
    user_id: str,
    request: Request,
    admin: TokenPayload = Depends(require_role("superadmin")),
) -> Any:
    """
    Generate a short-lived JWT impersonation token for support purposes.

    The token carries an 'impersonated_by' claim so all downstream actions
    are attributed to the admin in the audit log.
    Requires superadmin role to prevent privilege escalation (an admin
    impersonating a superadmin would gain elevated privileges).
    Token expires in 5 minutes.
    """
    _log_audit(admin.sub, "user.impersonated", f"Admin {admin.sub} impersonating {user_id}", ip=_client_ip(request))

    try:
        import time
        import uuid

        import jwt as _jwt

        from auth.jwt import _get_secret as _jwt_get_secret

        jti = str(uuid.uuid4())
        now = int(time.time())
        payload = {
            "sub": user_id,
            "type": "access",
            "impersonated_by": admin.sub,
            "jti": jti,
            "exp": now + 300,  # 5-minute impersonation window
            "iat": now,
            "scope": "impersonation",
        }
        token = _jwt.encode(payload, _jwt_get_secret(), algorithm="HS256")
        return {
            "impersonation_token": token,
            "user_id": user_id,
            "expires_in": 300,
            "note": "Token valid for 5 minutes. All actions are audit-logged with impersonated_by claim.",
        }
    except Exception as exc:
        logger.error("impersonate_user.jwt_failed: %s", exc)
        raise HTTPException(status_code=500, detail="Could not generate impersonation token") from None


# ─────────────────────────────────────────────────────────────────────────────
# Task 37 — Audit Log UI
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/api/admin/audit-log")
async def get_audit_log(
    page: int = 1,
    limit: int = 50,
    user_id: str | None = Query(None, max_length=255),
    event_type: str | None = Query(None, max_length=100),
    admin: TokenPayload = Depends(_require_admin_dep),
) -> Any:
    """Return paginated audit log with optional filters. Admin only."""
    # Fetch enough events to support filtering; cap at audit log max
    all_events = _audit_list(limit=_REDIS_AUDIT_MAX, offset=0)
    if user_id:
        all_events = [e for e in all_events if e["user_id"] == user_id]
    if event_type:
        all_events = [e for e in all_events if event_type in e["event_type"]]
    start = (page - 1) * limit
    return {
        "events": all_events[start : start + limit],
        "total": len(all_events),
        "page": page,
        "pages": max(1, (len(all_events) + limit - 1) // limit),
    }


@router.get("/api/admin/audit-log/export")
async def export_audit_log(admin: TokenPayload = Depends(_require_admin_dep)) -> Any:
    """Export full audit log as CSV. Admin only."""
    output = io.StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=[
            "event_id",
            "user_id",
            "event_type",
            "detail",
            "ip_address",
            "created_at",
        ],
    )
    writer.writeheader()
    for event in _audit_list(limit=_REDIS_AUDIT_MAX, offset=0):
        writer.writerow(event)
    output.seek(0)
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode()),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=audit_log.csv"},
    )


# NOTE: GET/POST /api/settings/api-keys and DELETE /api/settings/api-keys/{key_id}
# are handled by api/settings_new_endpoints.py, which is registered before this
# router. These handlers were dead code (silently dropped by the dedup guard).
# Canonical implementations live in settings_new_endpoints.py.


# ─────────────────────────────────────────────────────────────────────────────
# Task 41 — Feature Flag UI
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/api/admin/feature-flags")
async def list_feature_flags(admin: TokenPayload = Depends(_require_admin_dep)) -> Any:
    """Return all feature flags with their current state and metadata. Admin only."""
    from config.feature_flags import flags as _flags

    registry = _flags.registry()
    result = []
    for name, info in registry.items():
        result.append(
            {
                "name": name,
                "enabled": info.get("enabled", False),
                "status": info.get("status", "unknown"),
                "description": info.get("description", ""),
                "env_var": info.get("env_var", ""),
                "overrides": _flag_overrides.get(name, {}),
            },
        )
    return {"flags": result, "total": len(result)}


@router.post("/api/admin/feature-flags/{flag_name}/enable")
async def enable_flag(flag_name: str, request: Request, admin: TokenPayload = Depends(_require_admin_dep)) -> Any:
    """Enable a feature flag at runtime (sets env var for this process). Admin only."""
    from config.feature_flags import flags as _flags

    registry = _flags.registry()
    if flag_name not in registry:
        raise HTTPException(status_code=404, detail=f"Flag '{flag_name}' not found")
    env_var = registry[flag_name].get("env_var", flag_name)
    os.environ[env_var] = "true"
    _log_audit(admin.sub, "feature_flag.enabled", f"Flag {flag_name} enabled", ip=_client_ip(request))
    return {"flag": flag_name, "enabled": True}


@router.post("/api/admin/feature-flags/{flag_name}/disable")
async def disable_flag(flag_name: str, request: Request, admin: TokenPayload = Depends(_require_admin_dep)) -> Any:
    """Disable a feature flag at runtime. Admin only."""
    from config.feature_flags import flags as _flags

    registry = _flags.registry()
    if flag_name not in registry:
        raise HTTPException(status_code=404, detail=f"Flag '{flag_name}' not found")
    env_var = registry[flag_name].get("env_var", flag_name)
    os.environ[env_var] = "false"
    _log_audit(admin.sub, "feature_flag.disabled", f"Flag {flag_name} disabled", ip=_client_ip(request))
    return {"flag": flag_name, "enabled": False}


class FlagOverrideBody(BaseModel):
    user_id: str
    enabled: bool


@router.post("/api/admin/feature-flags/{flag_name}/override")
async def override_flag_for_user(
    flag_name: str,
    body: FlagOverrideBody,
    request: Request,
    admin: TokenPayload = Depends(_require_admin_dep),
) -> Any:
    """Set a per-user feature flag override (e.g. give beta users early access). Admin only."""
    from config.feature_flags import flags as _flags

    if flag_name not in _flags.registry():
        raise HTTPException(status_code=404, detail=f"Flag '{flag_name}' not found")
    _flag_overrides.setdefault(flag_name, {})[body.user_id] = body.enabled
    _log_audit(
        admin.sub,
        "feature_flag.override",
        f"Flag {flag_name} overridden to {body.enabled} for user {body.user_id}",
        ip=_client_ip(request),
    )
    return {"flag": flag_name, "user_id": body.user_id, "enabled": body.enabled}


# ─────────────────────────────────────────────────────────────────────────────
# Task 38 — Rate Limiting setup helper (called from app.py)
# Task 40 — Sentry init helper (called from app.py)
# ─────────────────────────────────────────────────────────────────────────────


def install_state_unavailable_handler(app: Any) -> Any:
    """Answer 503, not 500, when the shared platform store will not take a write.

    `SafePlatformState` raises `StateUnavailableError` from its transactional
    commit. Every endpoint that persists would otherwise surface that as a
    generic server error, which reads as a bug in the endpoint rather than an
    outage in the store behind it.

    Registered once on the app so all of them are covered, rather than a
    try/except repeated at each of the twenty write sites. Nothing is
    swallowed: the request still fails, and it still fails closed.
    """
    from fastapi.responses import JSONResponse

    from api.state_store import StateUnavailableError

    async def _handler(_request: Any, exc: Exception) -> Any:
        logger.error("Shared platform state write failed: %s", exc)
        return JSONResponse(
            status_code=503,
            content={"detail": ("Shared platform state is unavailable. The change was not recorded. Retry later.")},
            headers={"Retry-After": "1"},
        )

    app.add_exception_handler(StateUnavailableError, _handler)
    return app


def setup_rate_limiting(app: Any) -> Any:
    """Attach Redis-backed slowapi rate limiter to the FastAPI app.

    Falls back to an in-memory backend when Redis is unavailable (single-process
    only — not suitable for multi-worker deployments).

    ``slowapi`` is a declared dependency in requirements.txt.  An ImportError
    means the environment is broken (incomplete install), not that the feature
    is optional.  We raise loudly in production so the misconfiguration is
    caught immediately at startup rather than silently running unprotected.
    In development we log a critical warning and continue so local work is not
    blocked by a missing package, but the log message is unmissable.
    """
    try:
        from slowapi import Limiter, _rate_limit_exceeded_handler
        from slowapi.errors import RateLimitExceeded
        from slowapi.util import get_remote_address
    except ImportError as exc:
        is_prod = os.getenv("APP_ENV", "development").lower() == "production"
        msg = (
            "slowapi is not installed but is required for rate limiting. "
            "Fix: pip install 'slowapi>=0.1.9'  (it is listed in requirements.txt). "
            f"Original error: {exc}"
        )
        if is_prod:
            # Fail-loud in production — an unprotected API is a security risk.
            raise RuntimeError(msg) from exc
        # Development: log at CRITICAL so it is impossible to miss, but do not
        # crash so engineers can still run the server without a full install.
        logger.critical(
            "RATE LIMITING DISABLED — %s  All endpoints are unprotected against brute-force and DoS attacks.",
            msg,
        )
        return None

    redis_url = f"redis://{os.getenv('REDIS_HOST', 'localhost')}:{os.getenv('REDIS_PORT', '6379')}"
    try:
        limiter = Limiter(key_func=get_remote_address, storage_uri=redis_url)
        logger.info("Rate limiter: Redis backend at %s", redact_url(redis_url))
    except Exception:  # nosec B110 — Redis is optional; in-memory is the fallback
        limiter = Limiter(key_func=get_remote_address)
        logger.warning(
            "Rate limiter: Redis unavailable — using in-memory backend. "
            "This is NOT suitable for multi-worker deployments (limits are per-process).",
        )

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    logger.info("slowapi rate limiting configured")
    return limiter


def init_sentry() -> Any:
    """
    Initialise Sentry SDK with full performance monitoring.

    Delegates to monitoring/sentry_config.py which configures:
    - Error tracking + stack traces
    - Performance monitoring (traces_sample_rate, profiles_sample_rate)
    - FastAPI, SQLAlchemy, Redis, aiohttp integrations
    - Custom before_send hook (PII scrubbing, health-check noise filtering)
    - Global tags: service, environment, release, model_version, oanda_region
    - ML fallback alert via capture_ml_fallback_event()

    Environment variables: SENTRY_DSN, SENTRY_TRACES_SAMPLE_RATE,
    SENTRY_PROFILES_SAMPLE_RATE, SENTRY_ENVIRONMENT, SENTRY_RELEASE, APP_ENV
    """
    try:
        from monitoring.sentry_config import init_sentry as _init

        _init()
    except Exception as exc:
        logger.warning("Sentry init failed (non-fatal): %s", exc)
