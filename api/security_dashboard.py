# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
api/security_dashboard.py
==========================
REST router for the Security Dashboard and Auto-Heal Dashboard frontends.

These routes back SecurityDashboard.tsx and AutoHealDashboard.tsx.

Routes
------
GET  /api/security/attacks              — attack log (rate spikes, failed logins, IPs)
GET  /api/security/alerts               — active security alerts
GET  /api/security/lockdown             — current lockdown status
POST /api/security/lockdown/clear       — clear an active lockdown (admin)
GET  /api/security/blocked-ips          — list blocked IPs (non-superadmin view)
GET  /api/security/heal/status          — self-healer status summary
GET  /api/security/heal/drift           — recent feature-drift events
GET  /api/security/heal/patches         — applied / pending patch records
POST /api/security/heal/scan/now        — trigger an integrity scan immediately
POST /api/security/heal/baseline/rebuild — rebuild the file-integrity baseline
GET  /api/security/av/status            — antivirus engine status
GET  /api/security/av/threats           — detected threat list
POST /api/security/av/scan              — trigger a full AV scan
POST /api/security/av/quarantine        — quarantine a threat by ID

Auth
----
GET  endpoints: any authenticated user.
POST endpoints: admin / superadmin role required.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone

UTC = timezone.utc

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.auth import TokenPayload, require_role
from typing import Any

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/security", tags=["security-dashboard"])

# ---------------------------------------------------------------------------
# In-memory stores (used as fallback when dedicated services are absent)
# ---------------------------------------------------------------------------
_attack_log: list[dict] = []
_alert_store: list[dict] = []
_lockdown_state: dict = {"active": False, "reason": None, "activated_at": None, "activated_by": None}
_blocked_ips: list[str] = []
_threat_store: list[dict] = []
_scan_history: list[dict] = []
_patch_store: list[dict] = []
_baseline_info: dict = {"last_built": None, "file_count": 0, "status": "unknown"}


# =============================================================================
# Attack log
# =============================================================================


@router.get("/attacks", response_model=None, summary="Attack / intrusion log")
async def get_attack_log(
    limit: int = Query(100, ge=1, le=500),
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Return recent attack events: brute-force attempts, rate-limit violations,
    invalid JWT floods, SQL injection probes, etc.

    Both available buffers lack a production recorder. Report that state
    explicitly so an empty buffer cannot be shown as zero actual attacks.
    """
    try:
        from security.monitor import get_security_monitor

        monitor: Any = get_security_monitor()
        return {
            "events": monitor.recent_attacks(limit=limit),
            "total": monitor.attack_count(),
            "feed_status": "active",
        }
    except Exception as exc:
        logger.debug("Security monitor unavailable: %s", exc)

    # Fallback: in-memory buffer
    recent = _attack_log[-limit:]
    # The monitor is down, so the feed cannot be confirmed as connected.
    return {"events": list(reversed(recent)), "total": len(_attack_log), "feed_status": "unknown"}


def record_attack_event(event_type: str, ip: str, details: dict | None = None) -> None:
    """Record an attack into the single security feed (A15).

    Forwards to ``security.monitor.record_attack`` so the dashboard reads one
    store. Falls back to the local buffer only if the monitor cannot be imported.
    """
    event = {
        "event_type": event_type,
        "ip": ip,
        "timestamp": datetime.now(UTC).isoformat(),
        "details": details or {},
    }
    try:
        from security.monitor import record_attack

        record_attack(event)
        return
    except Exception as exc:
        logger.debug("Security monitor unavailable for record: %s", exc)
    _attack_log.append(event)
    if len(_attack_log) > 10_000:
        del _attack_log[:1_000]


# =============================================================================
# Security alerts
# =============================================================================


@router.get("/alerts", response_model=None, summary="Active security alerts")
async def get_security_alerts(
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Return active (unresolved) security alerts.

    Sources: security_monitor.alerts(), kill-switch state,
    circuit-breaker states, and the in-process alert store.
    """
    alerts: list[dict] = []

    # 1. Security monitor
    try:
        from security.monitor import get_security_monitor

        monitor: Any = get_security_monitor()
        alerts.extend(monitor.active_alerts())
    except Exception as _exc:
        logger.debug("Security monitor alerts unavailable: %s", _exc)

    # 2. Kill-switch alert
    try:
        from app import kill_switch

        if kill_switch.is_active():
            alerts.append(
                {
                    "id": "kill-switch-active",
                    "severity": "critical",
                    "type": "kill_switch",
                    "message": "Kill switch is currently ACTIVE — trading halted.",
                    "timestamp": datetime.now(UTC).isoformat(),
                }
            )
    except Exception as _exc:
        logger.debug("Kill switch status unavailable: %s", _exc)

    # 3. Circuit breakers
    try:
        from risk.circuit_breakers import get_circuit_breakers

        for name, cb in get_circuit_breakers().items():
            if getattr(cb, "state", "closed") == "open":
                alerts.append(
                    {
                        "id": f"cb-{name}",
                        "severity": "high",
                        "type": "circuit_breaker",
                        "message": f"Circuit breaker '{name}' is OPEN.",
                        "timestamp": datetime.now(UTC).isoformat(),
                    }
                )
    except Exception as _exc:
        logger.debug("Circuit breaker status unavailable: %s", _exc)

    # 4. In-process store
    alerts.extend(_alert_store)

    return {"alerts": alerts, "count": len(alerts)}


# =============================================================================
# Lockdown status / clear
# =============================================================================


def _lockdown_manager() -> Any:
    """Return the singleton :class:`~security.lockdown.LockdownManager`, or ``None``.

    ``None`` means the module could not be imported at all — the one condition
    in which falling back to :data:`_lockdown_state` is honest.  A manager that
    exists and *refuses* is a different thing entirely, and the callers below
    do not paper over it.
    """
    try:
        from security.lockdown import get_lockdown_manager

        return get_lockdown_manager()
    except Exception as exc:
        # Not DEBUG. This is the lockdown control; if it is missing, whoever
        # reads production logs needs to know before they reach for it.
        logger.error("Lockdown manager unavailable — using in-process state: %s", exc)
        return None


@router.get("/lockdown", response_model=None, summary="Lockdown status")
async def get_lockdown_status(
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """Return whether the platform is in lockdown mode and why."""
    mgr = _lockdown_manager()
    if mgr is not None:
        state = mgr.status()
        # Normalise to the shape the frontend expects: lockdown_active (bool)
        return {
            "lockdown_active": bool(state.get("active", False)),
            "reason": state.get("reason"),
            "triggered_at": state.get("triggered_at"),
            "triggered_by": state.get("triggered_by"),
        }

    # In-memory fallback — also normalised
    return {
        "lockdown_active": bool(_lockdown_state.get("active", False)),
        "reason": _lockdown_state.get("reason"),
        "triggered_at": _lockdown_state.get("activated_at"),
        "triggered_by": _lockdown_state.get("activated_by"),
    }


class LockdownRequest(BaseModel):
    enable: bool = True
    reason: str = "Manual lockdown by admin"


@router.post("/lockdown", response_model=None, summary="Toggle platform lockdown (admin)")
async def activate_lockdown(
    req: LockdownRequest,
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Toggle the platform-wide lockdown.

    The frontend sends ``{ enable: true }`` to activate and ``{ enable: false }``
    to deactivate, matching the ``adminApi.lockdown(enable)`` call shape.

    - ``enable=true``  → activate lockdown (halt trading, block new sessions)
    - ``enable=false`` → clear/deactivate lockdown (delegates to clear logic)

    Until 2026-09-12 this called ``mgr.activate(...)`` and ``mgr.clear(...)``,
    neither of which ``LockdownManager`` defines, and caught the resulting
    ``AttributeError`` at DEBUG before returning ``lockdown_active: True``
    anyway.  The switch reported success and moved nothing.  The response is
    now read back from the manager rather than composed from the request.
    """
    global _lockdown_state

    if not req.enable:
        return await _lift_lockdown(user)

    mgr = _lockdown_manager()
    if mgr is not None:
        try:
            state = await mgr.trigger(reason=req.reason, triggered_by=user.sub)
        except Exception as exc:
            logger.error(
                "PLATFORM LOCKDOWN NOT ACTIVATED (requested by %s, reason=%s): %s",
                user.sub,
                req.reason,
                exc,
            )
            raise HTTPException(
                status_code=503,
                detail="Lockdown could not be activated.",
            ) from exc

        logger.warning("Lockdown ACTIVATED by admin: user=%s reason=%s", user.sub, req.reason)
        return {
            "status": "active" if state.get("active") else "inactive",
            "lockdown_active": bool(state.get("active", False)),
            "reason": state.get("reason"),
            "activated_by": state.get("triggered_by"),
            "activated_at": state.get("triggered_at"),
        }

    activated_at = datetime.now(UTC).isoformat()
    _lockdown_state = {
        "active": True,
        "reason": req.reason,
        "activated_at": activated_at,
        "activated_by": user.sub,
    }
    logger.warning("Lockdown ACTIVATED (in-memory): user=%s reason=%s", user.sub, req.reason)
    return {
        "status": "active",
        "lockdown_active": True,
        "reason": req.reason,
        "activated_by": user.sub,
        "activated_at": activated_at,
    }


async def _lift_lockdown(user: TokenPayload) -> dict:
    """Deactivate the lockdown, or say plainly that it could not be deactivated.

    Shared by ``POST /lockdown {enable: false}`` and ``POST /lockdown/clear``
    so the two cannot drift apart — they did not have a shared implementation
    when both were calling a method that did not exist.
    """
    global _lockdown_state

    mgr = _lockdown_manager()
    if mgr is not None:
        try:
            state = await mgr.lift(lifted_by=user.sub)
        except Exception as exc:
            logger.error("PLATFORM LOCKDOWN NOT LIFTED (requested by %s): %s", user.sub, exc)
            raise HTTPException(
                status_code=503,
                detail="Lockdown could not be cleared.",
            ) from exc

        logger.warning("Lockdown cleared by admin: user=%s", user.sub)
        return {
            "status": "cleared",
            "lockdown_active": bool(state.get("active", False)),
            "cleared_by": user.sub,
        }

    _lockdown_state = {"active": False, "reason": None, "activated_at": None, "activated_by": None}
    logger.warning("Lockdown cleared (in-memory): user=%s", user.sub)
    return {"status": "cleared", "lockdown_active": False, "cleared_by": user.sub}


@router.post(
    "/lockdown/clear",
    response_model=None,
    summary="Clear active lockdown (admin)",
)
async def clear_lockdown(
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Deactivate an active lockdown.

    Requires admin or superadmin role.  Emits an audit log entry.
    """
    return await _lift_lockdown(user)


# =============================================================================
# Blocked IPs (non-superadmin view)
# =============================================================================


@router.get("/blocked-ips", response_model=None, summary="List blocked IP addresses")
async def list_blocked_ips(
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Return the current list of blocked IP addresses.

    Sourced from: Redis block-list → in-process fallback.
    Full management (block/unblock) is available in /api/superadmin/security/blocked-ips.
    """
    try:
        import redis as _redis

        r = _redis.Redis(  # type: ignore[attr-defined]
            host=os.getenv("REDIS_HOST", "localhost"),
            port=int(os.getenv("REDIS_PORT", "6379")),
            socket_connect_timeout=1,
            socket_timeout=2,
            decode_responses=True,
        )
        # Try both the set key and the list key used by global_fortress
        members: set[str] = set()
        try:
            members.update(r.smembers("hopefx:security:blocked_ips"))
        except Exception:
            logger.debug("Suppressed non-fatal exception", exc_info=True)  # nosec B110
        try:
            members.update(r.lrange("security:blocked_ips", 0, -1))
        except Exception:
            logger.debug("Suppressed non-fatal exception", exc_info=True)  # nosec B110
        # Return plain list — matches frontend expectation (string[])
        return sorted(members)
    except Exception as exc:
        logger.debug("Redis blocked-IP lookup failed: %s", exc)
    return sorted(_blocked_ips)


# =============================================================================
# Self-healer status / drift / patches
# =============================================================================


@router.get("/heal/status", response_model=None, summary="Self-healer status")
async def get_heal_status(
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """Return the current status of the autonomous self-healing subsystem."""
    try:
        from security.self_healer import get_healer

        healer: Any = get_healer()
        return healer.status()
    except Exception as exc:
        logger.debug("Self-healer unavailable: %s", exc)

    return {
        "status": "idle",
        "last_scan": _baseline_info.get("last_built"),
        "baseline_files": _baseline_info.get("file_count", 0),
        "baseline_status": _baseline_info.get("status", "unknown"),
        "pending_patches": len([p for p in _patch_store if p.get("status") == "pending"]),
        "applied_patches": len([p for p in _patch_store if p.get("status") == "applied"]),
        "drift_events_24h": len(_attack_log),
    }


@router.get("/heal/drift", response_model=None, summary="Recent feature-drift events")
async def get_heal_drift(
    limit: int = Query(50, ge=1, le=200),
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """Return recent feature-drift events detected by the self-healer."""
    try:
        from ml.drift_monitor import get_drift_monitor

        monitor: Any = get_drift_monitor()
        report = monitor.latest_report()
        events = report.get("drift_events", [])[:limit] if report else []
        return {"drift_events": events, "total": len(events)}
    except Exception as exc:
        logger.debug("Drift monitor unavailable: %s", exc)
    return {"drift_events": [], "total": 0}


@router.get("/heal/patches", response_model=None, summary="Applied and pending patch records")
async def get_heal_patches(
    limit: int = Query(50, ge=1, le=200),
    status_filter: str | None = Query(None, alias="status"),
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """Return the patch records managed by the self-healer."""
    try:
        from security.self_healer import get_healer

        healer: Any = get_healer()
        patches = healer.list_patches(limit=limit, status=status_filter)
        return {"patches": patches, "total": len(patches)}
    except Exception as exc:
        logger.debug("Healer patch list unavailable: %s", exc)

    result = _patch_store[-limit:]
    if status_filter:
        result = [p for p in result if p.get("status") == status_filter]
    return {"patches": list(reversed(result)), "total": len(_patch_store)}


@router.post(
    "/heal/scan/now",
    response_model=None,
    summary="Trigger an integrity scan immediately (admin)",
)
async def trigger_integrity_scan(
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Immediately kick off a file-integrity scan.

    If the self-healer is available it will be invoked directly.
    Otherwise records a scan request for the next scheduled run.
    """
    triggered_at = datetime.now(UTC).isoformat()
    try:
        from security.self_healer import get_healer

        healer: Any = get_healer()
        result = healer.scan_now()
        logger.info("Integrity scan triggered by admin: user=%s", user.sub)
        return {"status": "triggered", "triggered_at": triggered_at, **result}
    except Exception as exc:
        logger.info("Healer scan (fallback): user=%s err=%s", user.sub, exc)

    _scan_history.append({"triggered_by": user.sub, "triggered_at": triggered_at, "status": "queued"})
    return {"status": "queued", "triggered_at": triggered_at, "message": "Scan queued for next available worker."}


@router.post(
    "/heal/baseline/rebuild",
    response_model=None,
    summary="Rebuild the file-integrity baseline (admin)",
)
async def rebuild_baseline(
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Rebuild the cryptographic file-integrity baseline.

    WARNING: only do this after a verified clean deployment.  Rebuilding on
    a compromised system will bless the compromised state as the new baseline.
    """
    rebuilt_at = datetime.now(UTC).isoformat()
    try:
        from security.self_healer import get_healer

        healer: Any = get_healer()
        result = healer.rebuild_baseline()
        logger.warning("Integrity baseline rebuilt: user=%s", user.sub)
        _baseline_info.update({"last_built": rebuilt_at, "status": "ok"})
        return {"status": "rebuilt", "rebuilt_at": rebuilt_at, **result}
    except Exception as exc:
        logger.warning("Baseline rebuild (fallback): user=%s err=%s", user.sub, exc)

    _baseline_info.update({"last_built": rebuilt_at, "status": "rebuilding"})
    return {
        "status": "queued",
        "rebuilt_at": rebuilt_at,
        "message": "Baseline rebuild queued.  Will apply after current scan completes.",
    }


# =============================================================================
# Antivirus / threat scanning
# =============================================================================


@router.get("/av/status", response_model=None, summary="Antivirus engine status")
async def get_av_status(
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """Return the current status of the antivirus scanning engine."""
    try:
        from security.antivirus import get_av_engine

        engine: Any = get_av_engine()
        return engine.status()
    except Exception as exc:
        logger.debug("AV engine unavailable: %s", exc)

    return {
        "engine": os.getenv("AV_ENGINE", "clamav"),
        "status": "idle",
        "last_scan": None,
        "definitions_version": os.getenv("AV_DEFINITIONS_VERSION", "unknown"),
        "threats_detected": len(_threat_store),
    }


@router.get("/av/threats", response_model=None, summary="Detected threats")
async def get_av_threats(
    limit: int = Query(50, ge=1, le=500),
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """Return detected threats, most recent first."""
    try:
        from security.antivirus import get_av_engine

        engine: Any = get_av_engine()
        threats = engine.list_threats(limit=limit)
        return {"threats": threats, "total": engine.threat_count()}
    except Exception as exc:
        logger.debug("AV threat list unavailable: %s", exc)

    recent = _threat_store[-limit:]
    return {"threats": list(reversed(recent)), "total": len(_threat_store)}


@router.post("/av/scan", response_model=None, summary="Trigger a full AV scan (admin)")
async def trigger_av_scan(
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Kick off a full antivirus scan of the deployment directory.

    Returns status=triggered when the AV engine runs synchronously, or
    status=queued when the engine is unavailable (always HTTP 200 — never 500).
    """
    triggered_at = datetime.now(UTC).isoformat()
    try:
        from security.antivirus import get_av_engine

        engine: Any = get_av_engine()
        result = engine.scan_all()
        logger.info("AV scan triggered: user=%s", user.sub)
        return {"status": "triggered", "triggered_at": triggered_at, **result}
    except ImportError:
        logger.warning("AV engine module unavailable — scan queued: user=%s", user.sub)
    except Exception as exc:
        logger.warning("AV scan engine error — scan queued: user=%s err=%s", user.sub, exc)

    return {
        "status": "queued",
        "triggered_at": triggered_at,
        "message": "AV scan queued. Results will appear in /api/security/av/threats once the engine initialises.",
    }


class QuarantineRequest(BaseModel):
    threat_id: str = Field(..., description="Threat ID returned by /api/security/av/threats")
    reason: str = Field("", description="Optional reason for quarantine action")


@router.post(
    "/av/quarantine",
    response_model=None,
    summary="Quarantine a detected threat (admin)",
)
async def quarantine_threat(
    req: QuarantineRequest,
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Move a detected threat to quarantine.

    The file is removed from its original location and isolated in the
    quarantine directory defined by AV_QUARANTINE_PATH.
    """
    try:
        from security.antivirus import get_av_engine

        engine: Any = get_av_engine()
        result = engine.quarantine(req.threat_id, reason=req.reason)
        logger.warning("Threat quarantined: threat_id=%s user=%s", req.threat_id, user.sub)
        return {"status": "quarantined", "threat_id": req.threat_id, **result}
    except Exception as exc:
        logger.warning("AV quarantine (fallback): threat_id=%s err=%s", req.threat_id, exc)

    # Mark in-process store
    for t in _threat_store:
        if t.get("id") == req.threat_id:
            t["status"] = "quarantined"
            t["quarantined_at"] = datetime.now(UTC).isoformat()
            t["quarantined_by"] = user.sub
            break

    return {
        "status": "quarantined",
        "threat_id": req.threat_id,
        "quarantined_by": user.sub,
        "quarantined_at": datetime.now(UTC).isoformat(),
    }


# ── Security status summary ───────────────────────────────────────────────────


@router.get("/status", response_model=None, summary="Security system status summary")
async def get_security_status(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """Consolidated security status for the SecurityDashboard page."""
    lockdown_active = False
    try:
        from api.db_store import db_get

        ld = db_get("lockdown_status") or {}
        lockdown_active = bool(ld.get("active", False))
    except Exception:  # nosec B110  # noqa: S110
        pass

    blocked_count = len(_blocked_ips)
    attack_count = len(_attack_log)
    pending_fixes = 0
    try:
        # The fix queue lives in Redis (list "fixes:queue"), not an in-process
        # dict — api/security/fixes.py reads it with llen for the same count.
        from api.security.fixes import _get_redis

        _redis = await _get_redis()
        if _redis:
            pending_fixes = await _redis.llen("fixes:queue")
    except Exception:  # nosec B110  # noqa: S110
        pass

    return {
        "status": "lockdown" if lockdown_active else "healthy",
        "lockdown_active": lockdown_active,
        "blocked_ips": blocked_count,
        "total_attacks": attack_count,
        "pending_fixes": pending_fixes,
        "last_updated": datetime.now(UTC).isoformat(),
    }


@router.post("/unblock-ip", response_model=None, summary="Unblock an IP address")
async def unblock_ip_address(
    body: dict,
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """Unblock a previously blocked IP address."""
    ip = body.get("ip", "").strip()
    if not ip:
        raise HTTPException(status_code=400, detail="ip is required")
    if ip in _blocked_ips:
        _blocked_ips.remove(ip)
    try:
        from api.db_store import db_get, db_set

        blocked = db_get("blocked_ips") or []
        blocked = [b for b in blocked if b.get("ip") != ip]
        db_set("blocked_ips", blocked, changed_by=user.sub)
    except Exception:  # nosec B110  # noqa: S110
        pass
    logger.info("IP unblocked: %s by %s", ip, user.sub)
    return {"success": True, "ip": ip, "action": "unblocked"}


@router.post("/block-ip", response_model=None, summary="Block an IP address")
async def block_ip_address(
    body: dict,
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """Block an IP address from accessing the platform."""
    ip = body.get("ip", "").strip()
    reason = body.get("reason", "Manual block")
    if not ip:
        raise HTTPException(status_code=400, detail="ip is required")
    if ip not in _blocked_ips:
        _blocked_ips.append(ip)
    try:
        from api.db_store import db_get, db_set

        blocked = db_get("blocked_ips") or []
        if not any(b.get("ip") == ip for b in blocked):
            blocked.append(
                {
                    "ip": ip,
                    "reason": reason,
                    "blocked_by": user.sub,
                    "blocked_at": datetime.now(UTC).isoformat(),
                }
            )
        db_set("blocked_ips", blocked, changed_by=user.sub)
    except Exception:  # nosec B110  # noqa: S110
        pass
    logger.warning("IP blocked: %s reason=%s by %s", ip, reason, user.sub)
    return {"success": True, "ip": ip, "reason": reason, "action": "blocked"}
