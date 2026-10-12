# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Superadmin HTTP surface for the authorised scan runner.

Every route here — reads included — sits behind ``require_superadmin_2fa``. The
scan runner's own scope, approval and kill-switch controls decide *what may be
scanned*; this layer only decides *who may ask*, and it asks for the strongest
credential the platform issues.

Reads are gated too, because the findings list is a map of this platform's
weaknesses. Handing it to any superadmin session that has not re-proved itself
with a TOTP is handing out the answers to a penetration test.

Mounted from ``api/server.py`` alongside ``ai_operations`` rather than from the
``api.superadmin`` package ``__init__``, so that importing this package cannot
change what the superadmin bundle pulls in.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from api.auth import TokenPayload
from api.superadmin._shared import require_superadmin_2fa

from . import anomalies, approvals, checks as checks_mod, findings as findings_mod, runner, scope
from .store import ScanStore

UTC = timezone.utc

router = APIRouter(tags=["SuperAdmin"])


def get_store() -> ScanStore:
    """The process-wide store. State lives under ``state/security_scan``."""
    return ScanStore()


def _now() -> datetime:
    return datetime.now(UTC)


# ── Bodies ───────────────────────────────────────────────────────────────────


class TargetBody(BaseModel):
    host: str = Field(min_length=1, max_length=253)
    environment: str = "staging"
    owner: str = Field(default="", max_length=120)
    reason: str = Field(default="", max_length=500)


class ApprovalRequestBody(BaseModel):
    host: str = Field(min_length=1, max_length=253)
    checks: list[str] = Field(default_factory=lambda: list(checks_mod.DEFAULT_CHECKS))
    note: str = Field(default="", max_length=500)
    ttl_s: int = Field(default=approvals.DEFAULT_TTL_S, ge=60, le=approvals.MAX_TTL_S)


class ApprovalDecisionBody(BaseModel):
    note: str = Field(default="", max_length=500)


class RunBody(BaseModel):
    approval_id: str
    checks: list[str] | None = None


class KillSwitchBody(BaseModel):
    enabled: bool
    reason: str = Field(default="", max_length=500)


class FindingUpdateBody(BaseModel):
    owner: str | None = None
    severity: str | None = None
    status: str | None = None
    deadline: str | None = None


# ── Targets ──────────────────────────────────────────────────────────────────


@router.get("/scans/targets")
async def list_targets(user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    store = get_store()
    rows = store.targets()
    return {
        "targets": rows,
        "count": len(rows),
        "deployment_allowlist": sorted(scope.deployment_allowlist()),
        "production_allowed": scope.production_allowed(),
        "note": "Empty by default; nothing can be scanned until a target is registered.",
    }


@router.post("/scans/targets", status_code=status.HTTP_201_CREATED)
async def add_target(body: TargetBody, user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    store = get_store()
    if body.environment not in scope.ENVIRONMENTS:
        raise HTTPException(status_code=400, detail=f"environment must be one of {list(scope.ENVIRONMENTS)}")
    try:
        host = scope.validate_host(body.host)
    except scope.OutOfScopeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    rows = store.targets()
    if any(scope.normalise_host(str(r.get("host", ""))) == host for r in rows):
        raise HTTPException(status_code=409, detail="Target is already registered.")
    entry = {
        "host": host,
        "environment": body.environment,
        "owner": body.owner or user.sub,
        "reason": body.reason,
        "added_by": user.sub,
        "added_at": _now().isoformat(),
    }
    rows.append(entry)
    store.set_targets(rows)
    store.audit(user.sub, "scan_target_added", {"host": host, "environment": body.environment})
    return {"ok": True, "target": entry}


@router.delete("/scans/targets/{host}")
async def remove_target(host: str, user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    store = get_store()
    try:
        normalised = scope.validate_host(host)
    except scope.OutOfScopeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    rows = store.targets()
    remaining = [r for r in rows if scope.normalise_host(str(r.get("host", ""))) != normalised]
    if len(remaining) == len(rows):
        raise HTTPException(status_code=404, detail="Target not found.")
    store.set_targets(remaining)
    store.audit(user.sub, "scan_target_removed", normalised)
    return {"ok": True, "host": normalised}


# ── Kill switch ──────────────────────────────────────────────────────────────


@router.get("/scans/kill-switch")
async def get_kill_switch(user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    store = get_store()
    return {"kill_switch": store.kill_switch(), "enabled": store.kill_switch_enabled()}


@router.post("/scans/kill-switch")
async def set_kill_switch(body: KillSwitchBody, user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    """Engage or clear the kill switch. 2FA required in both directions.

    Clearing it is gated as tightly as setting it: an attacker with a session
    should not be able to re-enable scanning after an operator stopped it.
    """
    store = get_store()
    state = store.set_kill_switch(body.enabled, user.sub, body.reason)
    store.audit(user.sub, "scan_kill_switch", {"enabled": bool(body.enabled), "reason": body.reason})
    return {"ok": True, "kill_switch": state}


# ── Approvals ────────────────────────────────────────────────────────────────


@router.get("/scans/checks")
async def list_checks(user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    return {
        "available": checks_mod.available_checks(),
        "builtin": sorted(checks_mod.BUILTIN_CHECKS),
        "external_tools_enabled": checks_mod.external_tools_enabled(),
        "external": sorted(checks_mod.EXTERNAL_PROFILES) if checks_mod.external_tools_enabled() else [],
    }


@router.get("/scans/approvals")
async def list_approvals(user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    store = get_store()
    rows = [approvals.get_approval(store, str(r.get("id"))) or r for r in store.approvals()]
    return {"approvals": rows, "pending": approvals.pending(store)}


@router.post("/scans/approvals", status_code=status.HTTP_201_CREATED)
async def request_approval(body: ApprovalRequestBody, user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    """Request a scan. This authorises nothing until a second superadmin approves."""
    store = get_store()
    try:
        host = scope.validate_host(body.host)
        scope.assert_in_scope(store, host)
    except scope.OutOfScopeError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from None
    if store.kill_switch_enabled():
        raise HTTPException(status_code=409, detail="The scan kill switch is on; no request can be made.")
    unknown = [c for c in body.checks if c not in checks_mod.available_checks()]
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown checks: {unknown}. See GET /scans/checks.")
    if not body.checks:
        raise HTTPException(status_code=400, detail="At least one check is required.")
    record = approvals.request_approval(
        store, host=host, checks=body.checks, requester=user.sub, note=body.note, ttl_s=body.ttl_s
    )
    return {"ok": True, "approval": record, "next": "A different 2FA-verified superadmin must approve this."}


@router.post("/scans/approvals/{approval_id}/approve")
async def approve(
    approval_id: str, body: ApprovalDecisionBody, user: TokenPayload = Depends(require_superadmin_2fa)
) -> dict:
    """Second-person approval. The requester cannot approve their own request."""
    store = get_store()
    if store.kill_switch_enabled():
        raise HTTPException(status_code=409, detail="The scan kill switch is on; approvals are blocked.")
    try:
        record = approvals.approve(store, approval_id, user.sub, body.note)
    except approvals.ApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"ok": True, "approval": record}


@router.post("/scans/approvals/{approval_id}/reject")
async def reject(
    approval_id: str, body: ApprovalDecisionBody, user: TokenPayload = Depends(require_superadmin_2fa)
) -> dict:
    store = get_store()
    try:
        record = approvals.reject(store, approval_id, user.sub, body.note)
    except approvals.ApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"ok": True, "approval": record}


@router.post("/scans/approvals/{approval_id}/revoke")
async def revoke(
    approval_id: str, body: ApprovalDecisionBody, user: TokenPayload = Depends(require_superadmin_2fa)
) -> dict:
    """Withdraw an unused approval and retain the reason as durable state."""
    store = get_store()
    try:
        record = approvals.revoke(store, approval_id, user.sub, body.note)
    except approvals.ApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"ok": True, "approval": record}


# ── Runs ─────────────────────────────────────────────────────────────────────


@router.post("/scans/runs", status_code=status.HTTP_201_CREATED)
async def start_run(body: RunBody, user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    """Run one approved scan. The approval is consumed before any traffic."""
    store = get_store()
    try:
        report = runner.run_scan(store, approval_id=body.approval_id, actor=user.sub, checks=body.checks)
    except scope.OutOfScopeError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from None
    except (runner.ScanRefused, approvals.ApprovalError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return {"ok": True, **report}


@router.get("/scans/runs")
async def list_runs(limit: int = Query(50, ge=1, le=200), user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    store = get_store()
    rows = store.runs()
    return {"runs": list(reversed(rows))[:limit], "count": len(rows)}


@router.get("/scans/runs/{run_id}")
async def get_run(run_id: str, user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    store = get_store()
    for row in store.runs():
        if row.get("id") == run_id:
            return {"run": row}
    raise HTTPException(status_code=404, detail="Run not found.")


@router.get("/scans/runs/{run_id}/report")
async def get_report(run_id: str, user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    """A run's findings report, with fix guidance and everything unmeasured named."""
    store = get_store()
    run = next((r for r in store.runs() if r.get("id") == run_id), None)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    rows = [f for f in store.findings() if f.get("last_run_id") == run_id or f.get("first_run_id") == run_id]
    return {
        "run": run,
        "scope": "summarisation only — this report contains no exploitation or attack steps",
        "summary": findings_mod.summarise(rows, now=_now()),
        "findings": rows,
        "unmeasured": run.get("unmeasured_checks", []),
    }


# ── Findings ─────────────────────────────────────────────────────────────────


@router.get("/scans/findings")
async def list_findings(
    host: str | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    severity: str | None = Query(None),
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict:
    store = get_store()
    rows = store.findings()
    if host:
        try:
            normalised = scope.validate_host(host)
        except scope.OutOfScopeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        rows = [r for r in rows if scope.normalise_host(str(r.get("host", ""))) == normalised]
    if severity:
        if severity not in findings_mod.SEVERITIES:
            raise HTTPException(status_code=400, detail=f"severity must be one of {list(findings_mod.SEVERITIES)}")
        rows = [r for r in rows if r.get("severity") == severity]
    if status_filter:
        if status_filter not in findings_mod.STATUSES:
            raise HTTPException(status_code=400, detail=f"status must be one of {list(findings_mod.STATUSES)}")
        rows = [r for r in rows if r.get("status") == status_filter]
    return {
        "findings": list(reversed(rows)),
        "count": len(rows),
        "overdue": sum(1 for f in rows if findings_mod.is_overdue(f, now=_now())),
    }


@router.patch("/scans/findings/{finding_id}")
async def update_finding(
    finding_id: str, body: FindingUpdateBody, user: TokenPayload = Depends(require_superadmin_2fa)
) -> dict:
    store = get_store()
    rows = store.findings()
    row = next((f for f in rows if f.get("id") == finding_id), None)
    if row is None:
        raise HTTPException(status_code=404, detail="Finding not found.")
    if body.severity is not None and body.severity not in findings_mod.SEVERITIES:
        raise HTTPException(status_code=400, detail=f"severity must be one of {list(findings_mod.SEVERITIES)}")
    if body.status is not None and body.status not in findings_mod.STATUSES:
        raise HTTPException(status_code=400, detail=f"status must be one of {list(findings_mod.STATUSES)}")
    if body.deadline is not None:
        try:
            datetime.fromisoformat(body.deadline)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="deadline must be an ISO-8601 timestamp") from None
    changes: dict[str, Any] = {}
    for field_name in ("owner", "severity", "status", "deadline"):
        value = getattr(body, field_name)
        if value is not None:
            changes[field_name] = value
            row[field_name] = value
    row["last_updated_by"] = user.sub
    row["last_updated_at"] = _now().isoformat()
    store.set_findings(rows)
    store.audit(user.sub, "scan_finding_updated", {"finding_id": finding_id, "changes": changes})
    return {"ok": True, "finding": row}


# ── Audit ────────────────────────────────────────────────────────────────────


@router.get("/scans/anomalies")
async def get_anomalies(
    symbols: str | None = Query(None, description="Comma-separated symbols to check for tick anomalies"),
    window_hours: int = Query(anomalies.DEFAULT_WINDOW_HOURS, ge=1, le=168),
    user: TokenPayload = Depends(require_superadmin_2fa),
) -> dict:
    """Defensive anomaly detection across ticks, orders and account activity.

    Read-only and side-effect free. Sections that cannot be measured are named
    in ``unmeasured_sections`` rather than returning an empty anomaly list that
    would read as "nothing is wrong".
    """
    try:
        requested = anomalies.validate_symbols(symbol.strip() for symbol in (symbols or "").split(","))[:20]
    except anomalies.SymbolRejected as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    report = anomalies.detect(requested, window_hours=window_hours)
    report["total"] = anomalies.count_anomalies(report)
    report["unmeasured_sections"] = anomalies.unmeasured_sections(report)
    return report


@router.get("/scans/audit")
async def get_audit(
    limit: int = Query(100, ge=1, le=1000), user: TokenPayload = Depends(require_superadmin_2fa)
) -> dict:
    store = get_store()
    entries = store.audit_entries()
    ok, reason = store.verify_audit_chain()
    return {
        "entries": list(reversed(entries))[:limit],
        "count": len(entries),
        "chain_verified": ok,
        "chain_detail": reason,
    }


@router.get("/scans/audit/verify")
async def verify_audit(user: TokenPayload = Depends(require_superadmin_2fa)) -> dict:
    """Recompute the audit hash chain and report whether it still holds."""
    store = get_store()
    ok, reason = store.verify_audit_chain()
    return {"verified": ok, "detail": reason}
