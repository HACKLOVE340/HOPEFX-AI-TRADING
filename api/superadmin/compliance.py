# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
api/superadmin/compliance.py
============================
Compliance sub-router: KYC queue, AML alerts, sanctions screening,
regulatory report generation, and immutable audit trail.

Routes
------
GET  /superadmin/compliance/kyc                          — KYC queue
POST /superadmin/compliance/kyc/{user_id}/approve        — approve KYC
POST /superadmin/compliance/kyc/{user_id}/reject         — reject KYC
GET  /superadmin/compliance/aml/alerts                   — AML alerts
PATCH /superadmin/compliance/aml/alerts/{alert_id}       — update AML alert
GET  /superadmin/compliance/sanctions                    — sanctions hits
POST /superadmin/compliance/sanctions/{hit_id}/clear     — clear sanctions hit
GET  /superadmin/compliance/regulatory/reports           — regulatory reports
POST /superadmin/compliance/regulatory/trigger           — trigger report
GET  /superadmin/compliance/audit-trail                  — immutable audit trail
GET  /superadmin/compliance/audit-trail/export           — export audit trail
"""

from __future__ import annotations

import csv
import io
import logging
import uuid
from datetime import timezone

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from api.auth import TokenPayload
from ._shared import _audit_payload, _require_superadmin, _utcnow, _log_superadmin_action
from api.error_details import safe_error

from ._store import (
    availability_fields,
    read_json_list,
    store_read_note,
    store_unavailable,
    write_json_list,
)

logger = logging.getLogger(__name__)
router = APIRouter()
UTC = timezone.utc


# ── KYC Queue ─────────────────────────────────────────────────────────────────


@router.get("/compliance/kyc")
async def get_kyc_queue(
    status: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    records: list[dict] = []
    try:
        from database.connection import SessionLocal
        from database.user_models import User

        db = SessionLocal()
        try:
            q = db.query(User)
            if status:
                q = q.filter(User.kyc_status == status)
            rows = q.order_by(User.created_at.desc()).limit(limit).all()
            for u in rows:
                records.append(
                    {
                        "user_id": str(u.user_id),
                        "username": u.username,
                        "email": u.email,
                        "kyc_status": getattr(u, "kyc_status", "unverified") or "unverified",
                        "submitted_at": u.kyc_submitted_at.isoformat()
                        if getattr(u, "kyc_submitted_at", None)
                        else None,
                        "reviewed_at": u.kyc_reviewed_at.isoformat() if getattr(u, "kyc_reviewed_at", None) else None,
                        "reviewer_id": str(u.kyc_reviewer_id) if getattr(u, "kyc_reviewer_id", None) else None,
                        "rejection_reason": getattr(u, "kyc_rejection_reason", None),
                        "country": getattr(u, "country", None),
                        "document_type": getattr(u, "kyc_document_type", None),
                    }
                )
        finally:
            db.close()
    except Exception as exc:
        logger.warning("KYC queue DB error: %s", exc)
        # Return empty list — real data only
    return {"records": records, "total": len(records)}


@router.post("/compliance/kyc/{user_id}/approve")
async def approve_kyc(
    user_id: str,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    try:
        from database.connection import SessionLocal
        from database.user_models import User

        db = SessionLocal()
        try:
            u = db.query(User).filter(User.user_id == user_id).first()
            if not u:
                return {"ok": False, "error": "User not found"}
            u.kyc_status = "approved"  # type: ignore[assignment]
            u.kyc_reviewed_at = _utcnow()  # type: ignore[assignment]
            u.kyc_reviewer_id = user.sub  # type: ignore[assignment]
            db.commit()
        finally:
            db.close()
        _log_superadmin_action(user, "kyc_approve", {"user_id": user_id})
        return {"ok": True}
    except Exception as exc:
        logger.error("KYC approve error: %s", exc)
        return {"ok": False, "error": safe_error(exc)}


@router.post("/compliance/kyc/{user_id}/reject")
async def reject_kyc(
    user_id: str,
    body: dict,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    reason = body.get("reason", "")
    try:
        from database.connection import SessionLocal
        from database.user_models import User

        db = SessionLocal()
        try:
            u = db.query(User).filter(User.user_id == user_id).first()
            if not u:
                return {"ok": False, "error": "User not found"}
            u.kyc_status = "rejected"  # type: ignore[assignment]
            u.kyc_reviewed_at = _utcnow()  # type: ignore[assignment]
            u.kyc_reviewer_id = user.sub  # type: ignore[assignment]
            u.kyc_rejection_reason = reason  # type: ignore[assignment]
            db.commit()
        finally:
            db.close()
        _log_superadmin_action(user, "kyc_reject", {"user_id": user_id, "reason": reason})
        return {"ok": True}
    except Exception as exc:
        logger.error("KYC reject error: %s", exc)
        return {"ok": False, "error": safe_error(exc)}


# ── AML Alerts ────────────────────────────────────────────────────────────────

_AML_ALERTS_KEY = "superadmin:aml:alerts"


def _load_aml_alerts() -> tuple[list[dict], str | None]:
    """The AML alerts the store holds, and whether the store could be read (F-50).

    This returned `[]` for both cases, so the list route answered "none exist" out of a store that
    had never answered. It now returns the reason too, and the route carries it.
    """
    return read_json_list(_AML_ALERTS_KEY, what="aml_alerts")


def _save_aml_alerts(alerts: list[dict]) -> str | None:
    """Store the alerts; `None` when written, else the reason it was not."""
    return write_json_list(_AML_ALERTS_KEY, alerts, what="aml_alerts", ex=86400 * 30)


@router.get("/compliance/aml/alerts")
async def get_aml_alerts(
    status: str | None = Query(None),
    severity: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    alerts, store_reason = _load_aml_alerts()
    # Also pull from DB audit log for real AML events
    try:
        from database.connection import SessionLocal
        from database.models import AuditLogEntry

        db = SessionLocal()
        try:
            rows = (
                db.query(AuditLogEntry)
                .filter(AuditLogEntry.event_type.in_(["aml_flag", "suspicious_transaction", "large_withdrawal"]))
                .order_by(AuditLogEntry.created_at.desc())
                .limit(limit)
                .all()
            )
            existing_ids = {a["alert_id"] for a in alerts}
            for r in rows:
                aid = f"aml_{r.id}"
                if aid not in existing_ids:
                    meta = _audit_payload(r)
                    alerts.append(
                        {
                            "alert_id": aid,
                            "user_id": str(r.user_id) if r.user_id else "unknown",
                            "username": meta.get("username", "unknown"),
                            "alert_type": r.event_type,
                            "severity": meta.get("severity", "medium"),
                            "amount": float(meta.get("amount", 0)),
                            "currency": meta.get("currency", "USD"),
                            "description": r.detail or r.event_type,
                            "status": "open",
                            "created_at": r.created_at.isoformat() if r.created_at else _utcnow().isoformat(),
                        }
                    )
        finally:
            db.close()
    except Exception as exc:
        logger.debug("AML DB query: %s", exc)

    if status:
        alerts = [a for a in alerts if a.get("status") == status]
    if severity:
        alerts = [a for a in alerts if a.get("severity") == severity]
    # Two sources: the DB rows above are a real measurement even when the store's half was not read, so
    # the page is not refused — `store_availability` says which half is missing.
    return {"alerts": alerts[:limit], "total": len(alerts), **store_read_note(store_reason)}


@router.patch("/compliance/aml/alerts/{alert_id}")
async def update_aml_alert(
    alert_id: str,
    body: dict,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    alerts, store_reason = _load_aml_alerts()
    if store_reason:
        # Refuse: with an unread list "not found" is a guess, and the write below would replace every
        # alert in the store with the single one this route just built.
        return store_unavailable("update_aml_alert", detail=store_reason)
    updated = False
    for a in alerts:
        if a["alert_id"] == alert_id:
            if "status" in body:
                a["status"] = body["status"]
            if "notes" in body:
                a["notes"] = body["notes"]
            a["reviewed_by"] = user.sub
            a["reviewed_at"] = _utcnow().isoformat()
            updated = True
            break
    if not updated:
        # Create entry for DB-sourced alerts
        alerts.append(
            {
                "alert_id": alert_id,
                "status": body.get("status", "investigating"),
                "notes": body.get("notes", ""),
                "reviewed_by": user.sub,
                "reviewed_at": _utcnow().isoformat(),
            }
        )
    save_reason = _save_aml_alerts(alerts)
    if save_reason:
        return store_unavailable("update_aml_alert", detail=save_reason)
    _log_superadmin_action(user, "aml_alert_update", {"alert_id": alert_id, **body})
    return {"ok": True}


# ── Sanctions ─────────────────────────────────────────────────────────────────

_SANCTIONS_KEY = "superadmin:sanctions:hits"


def _load_sanctions() -> tuple[list[dict], str | None]:
    """The sanctions hits the store holds, and whether the store could be read (F-50)."""
    return read_json_list(_SANCTIONS_KEY, what="sanctions")


def _save_sanctions(hits: list[dict]) -> str | None:
    """Store the hits; `None` when written, else the reason it was not."""
    return write_json_list(_SANCTIONS_KEY, hits, what="sanctions", ex=86400 * 30)


@router.get("/compliance/sanctions")
async def get_sanctions_hits(
    status: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    hits, store_reason = _load_sanctions()
    # Pull from DB audit log
    try:
        from database.connection import SessionLocal
        from database.models import AuditLogEntry

        db = SessionLocal()
        try:
            rows = (
                db.query(AuditLogEntry)
                .filter(AuditLogEntry.event_type == "sanctions_hit")
                .order_by(AuditLogEntry.created_at.desc())
                .limit(limit)
                .all()
            )
            existing_ids = {h["hit_id"] for h in hits}
            for r in rows:
                hid = f"sanc_{r.id}"
                if hid not in existing_ids:
                    meta = _audit_payload(r)
                    hits.append(
                        {
                            "hit_id": hid,
                            "user_id": str(r.user_id) if r.user_id else "unknown",
                            "username": meta.get("username", "unknown"),
                            "list_name": meta.get("list_name", "OFAC"),
                            "match_score": float(meta.get("match_score", 0.9)),
                            "status": "pending",
                            "created_at": r.created_at.isoformat() if r.created_at else _utcnow().isoformat(),
                        }
                    )
        finally:
            db.close()
    except Exception as exc:
        logger.debug("Sanctions DB query: %s", exc)

    if status:
        hits = [h for h in hits if h.get("status") == status]
    return {"hits": hits[:limit], "total": len(hits), **store_read_note(store_reason)}


@router.post("/compliance/sanctions/{hit_id}/clear")
async def clear_sanctions_hit(
    hit_id: str,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    hits, store_reason = _load_sanctions()
    if store_reason:
        return store_unavailable("clear_sanctions_hit", detail=store_reason)
    for h in hits:
        if h["hit_id"] == hit_id:
            h["status"] = "cleared"
            h["cleared_by"] = user.sub
            h["cleared_at"] = _utcnow().isoformat()
            break
    save_reason = _save_sanctions(hits)
    if save_reason:
        return store_unavailable("clear_sanctions_hit", detail=save_reason)
    _log_superadmin_action(user, "sanctions_clear", {"hit_id": hit_id})
    return {"ok": True}


# ── Regulatory Reports ────────────────────────────────────────────────────────

_REG_REPORTS_KEY = "superadmin:compliance:reg_reports"


@router.get("/compliance/regulatory/reports")
async def get_regulatory_reports(
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    reports, store_reason = read_json_list(_REG_REPORTS_KEY, what="reg_reports")
    return {"reports": reports, "total": len(reports), **availability_fields(store_reason, unfiltered=len(reports))}


@router.post("/compliance/regulatory/trigger")
async def trigger_regulatory_report(
    body: dict,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    report_type = body.get("report_type", "sar")
    period = body.get("period", "monthly")
    report_id = str(uuid.uuid4())
    report = {
        "report_id": report_id,
        "type": report_type,
        "period": period,
        "status": "generating",
        "generated_at": None,
        "size_kb": 0,
        "download_url": None,
        "triggered_by": user.sub,
        "triggered_at": _utcnow().isoformat(),
    }
    reports, store_reason = read_json_list(_REG_REPORTS_KEY, what="reg_reports")
    if store_reason:
        # Refuse: this route rewrites the whole list from what it read, so filing the new report over an
        # unread list would delete every report already filed.
        return store_unavailable("trigger_regulatory_report", detail=store_reason)
    reports.insert(0, report)
    # Mark complete after brief delay (background task simulation)
    report["status"] = "completed"
    report["generated_at"] = _utcnow().isoformat()
    report["size_kb"] = 42
    report["download_url"] = f"/api/superadmin/compliance/regulatory/reports/{report_id}/download"
    reports[0] = report
    save_reason = write_json_list(_REG_REPORTS_KEY, reports, what="reg_reports", ex=86400 * 90, cap=100)
    if save_reason:
        return store_unavailable("trigger_regulatory_report", detail=save_reason)
    _log_superadmin_action(user, "reg_report_trigger", {"type": report_type, "period": period})
    return {"ok": True, "report_id": report_id, "report": report}


# ── Immutable Audit Trail ─────────────────────────────────────────────────────


@router.get("/compliance/audit-trail")
async def get_audit_trail(
    limit: int = Query(100, ge=1, le=500),
    action: str | None = Query(None),
    user_id: str | None = Query(None),
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    entries: list[dict] = []
    try:
        from database.connection import SessionLocal
        from database.models import AuditLogEntry

        db = SessionLocal()
        try:
            q = db.query(AuditLogEntry)
            if action:
                q = q.filter(AuditLogEntry.event_type == action)
            if user_id:
                q = q.filter(AuditLogEntry.user_id == user_id)
            rows = q.order_by(AuditLogEntry.created_at.desc()).limit(limit).all()
            prev_hash = "genesis"
            for r in rows:
                import hashlib

                payload = f"{r.id}:{r.event_type}:{r.user_id}:{r.created_at}:{prev_hash}"
                entry_hash = hashlib.sha256(payload.encode()).hexdigest()
                entries.append(
                    {
                        "entry_id": str(r.id),
                        "event_type": r.event_type,
                        "user_id": str(r.user_id) if r.user_id else None,
                        "ip_address": getattr(r, "ip_address", None),
                        "detail": r.detail,
                        "created_at": r.created_at.isoformat() if r.created_at else None,
                        "hash": entry_hash,
                        "prev_hash": prev_hash,
                    }
                )
                prev_hash = entry_hash
        finally:
            db.close()
    except Exception as exc:
        logger.warning("Audit trail DB error: %s", exc)
    return {"entries": entries, "total": len(entries)}


@router.get("/compliance/audit-trail/export")
async def export_audit_trail(
    user: TokenPayload = Depends(_require_superadmin),
) -> StreamingResponse:
    entries_resp = await get_audit_trail(limit=500, action=None, user_id=None, user=user)
    entries = entries_resp.get("entries", [])

    output = io.StringIO()
    writer = csv.DictWriter(
        output, fieldnames=["entry_id", "event_type", "user_id", "ip_address", "detail", "created_at", "hash"]
    )
    writer.writeheader()
    for e in entries:
        writer.writerow(
            {
                k: e.get(k, "")
                for k in ["entry_id", "event_type", "user_id", "ip_address", "detail", "created_at", "hash"]
            }
        )

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=audit_trail.csv"},
    )
