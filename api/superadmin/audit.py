# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""SuperAdmin audit sub-router."""

import logging

from api.error_details import unavailable_read
import math

from fastapi import APIRouter, Depends, Query
from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from api.auth import TokenPayload

from ._shared import _iso, _log_superadmin_action, _require_superadmin

logger = logging.getLogger(__name__)

router = APIRouter()

# ── Audit ─────────────────────────────────────────────────────────────────────


@router.get("/audit")
async def get_audit_log(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=500),
    user_id: str | None = Query(None),
    event_type: str | None = Query(None),
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    try:
        from database.connection import SessionLocal
        from database.models import AuditLogEntry

        db = SessionLocal()
        try:
            q = db.query(AuditLogEntry).order_by(AuditLogEntry.created_at.desc())
            if user_id:
                q = q.filter(AuditLogEntry.user_id == user_id)
            if event_type:
                q = q.filter(AuditLogEntry.event_type.ilike(f"%{event_type}%"))
            total = q.count()
            offset = (page - 1) * limit
            rows = q.offset(offset).limit(limit).all()
            pages = max(1, math.ceil(total / limit))
            return {
                "events": [
                    {
                        "event_id": str(r.id),
                        "user_id": r.user_id,
                        "event_type": r.event_type,
                        "detail": r.detail or "",
                        "ip_address": r.ip_address or "",
                        # created_at is the canonical timestamp; fall back to
                        # timestamp for rows written before the migration.
                        "created_at": _iso(r.created_at or r.timestamp),
                        # The four below are NOT NULL on AuditLogEntry and were
                        # simply not being returned, so the Audit Trail page
                        # rendered blank Action / Resource / Status columns over
                        # rows that carried all three. `action` and `category`
                        # in particular are the entire point of an audit record:
                        # without them the page reported "15 total admin actions"
                        # and showed which user, at no time, doing nothing, to
                        # nothing. `event_type` is nullable and is kept as the
                        # fallback for `action` rather than replacing it.
                        "actor": r.actor,
                        "action": r.action or r.event_type or "",
                        "category": r.category or "",
                        "level": r.level or "",
                    }
                    for r in rows
                ],
                "total": total,
                "page": page,
                "pages": pages,
            }
        finally:
            db.close()
    except HTTPException:
        raise
    except Exception as exc:
        # An empty audit page is how an incident review concludes nothing happened. The `except
        # HTTPException: raise` above is not decoration: this route reads through helpers that
        # refuse on their own, and swallowing one of those refusals would replace a precise error
        # with a plausible blank page.
        logger.error("audit_log: unreadable: %s", exc, exc_info=True)
        raise unavailable_read("the audit log", exc, control="get_audit_log") from exc


@router.get("/audit/export")
async def export_audit_log(user: TokenPayload = Depends(_require_superadmin)) -> StreamingResponse:
    import csv
    import io

    # Pass every filter explicitly. Omitting user_id/event_type would leave them
    # as raw Query(None) marker objects (Query(None) is truthy), so get_audit_log
    # would filter the query by marker objects and the export would silently
    # return an empty CSV.
    result = await get_audit_log(page=1, limit=500, user_id=None, event_type=None, user=user)
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=[
            "event_id",
            "created_at",
            "actor",
            "user_id",
            "action",
            "event_type",
            "category",
            "level",
            "ip_address",
            "detail",
        ],
    )
    writer.writeheader()
    writer.writerows(result["events"])
    buf.seek(0)
    _log_superadmin_action(user, "export_audit")
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=audit_log.csv"},
    )
