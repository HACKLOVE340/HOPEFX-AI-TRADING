# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
api/security/fixes.py
=====================
Standalone REST router for the LLM auto-heal fix queue.

This router is separate from security/global_fortress.py so it can be
mounted independently, tested in isolation, and versioned without
touching the brain's core loop.

Routes
------
GET  /api/security/fixes              — pending fix queue
GET  /api/security/fixes/approved     — approved fixes with PR metadata
GET  /api/security/fixes/declined     — declined fixes
POST /api/security/fixes/approve      — approve a fix → triggers GitHub PR
POST /api/security/fixes/decline      — decline a fix
POST /api/security/fixes/scan         — push a vulnerability to the scan queue
GET  /api/security/fixes/stats        — queue statistics

Auth
----
All write endpoints require admin or superadmin role.
Read endpoints require any authenticated user.

Wiring
------
Register in core/router_registry.py::

    from api.security.fixes import router as fixes_router
    app.include_router(fixes_router)
"""

import json
import logging
from datetime import datetime, timezone

UTC = timezone.utc
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from ai.policy.roles import quorum
from api.auth import require_role

from api.auth import TokenPayload

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/security/fixes",
    tags=["security-fixes"],
    dependencies=[Depends(require_role("admin"))],
)


# ── Auth helpers ──────────────────────────────────────────────────────────────


def _require_auth(request: Request) -> dict[str, Any]:
    """Require any authenticated user."""
    try:
        from auth.jwt_handler import verify_token as decode_token

        token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if not token:
            raise HTTPException(status_code=401, detail="Missing token")
        _creds_exc = HTTPException(status_code=401, detail="Invalid token")
        return decode_token(token, _creds_exc)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Security auth token decode failed: %s", exc)
        raise HTTPException(status_code=401, detail="Invalid or expired token") from None


def _require_admin(request: Request) -> dict[str, Any]:
    """Require admin or superadmin role."""
    payload = _require_auth(request)
    if payload.get("role") not in ("admin", "superadmin"):
        raise HTTPException(status_code=403, detail="Admin role required")
    return payload


# ── Redis helper ──────────────────────────────────────────────────────────────


async def _get_redis() -> Any | None:
    try:
        from cache.redis_client import get_redis

        return await get_redis()
    except Exception as exc:
        logger.debug("fixes router: Redis unavailable: %s", exc)
        return None


# ── Request/response models ───────────────────────────────────────────────────


class ApproveFixRequest(BaseModel):
    endpoint: str = Field(..., description="API endpoint path or target file of the fix to approve")
    proposal_id: str | None = Field(
        default=None,
        description="Exact proposal id. Required when more than one pending proposal targets the same endpoint/file.",
    )
    # Retained for backward-compatible clients only. Identity is derived from
    # the authenticated token and this field is never trusted for attribution.
    approved_by: str = Field(default="dashboard", description="Deprecated; approver identity comes from authentication")


class DeclineFixRequest(BaseModel):
    endpoint: str = Field(..., description="API endpoint path of the fix to decline")
    # Retained for backward-compatible clients only; never used as identity.
    declined_by: str = Field(default="dashboard", description="Deprecated; decliner identity comes from authentication")
    reason: str | None = Field(default=None, description="Optional decline reason")


class ScanEntryRequest(BaseModel):
    endpoint: str = Field(..., description="API endpoint path with the vulnerability")
    code: str = Field(..., description="Vulnerable code snippet")
    severity: str = Field(default="medium", description="high | medium | low")
    rule: str = Field(default="manual", description="Scanner rule ID or 'manual'")


# ── Routes ────────────────────────────────────────────────────────────────────


@router.get("")
async def get_pending_fixes(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
) -> list[dict[str, Any]]:
    """Return pending fix queue (most recent first)."""
    _require_auth(request)
    redis = await _get_redis()
    if not redis:
        return []
    raw = await redis.lrange("fixes:queue", 0, limit - 1)
    records = []
    for r in raw:
        try:
            records.append(json.loads(r))
        except json.JSONDecodeError:
            continue
    return records


@router.get("/approved")
async def get_approved_fixes(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
) -> list[dict[str, Any]]:
    """Return recently approved fixes with PR metadata."""
    _require_auth(request)
    redis = await _get_redis()
    if not redis:
        return []
    raw = await redis.lrange("fixes:approved", -limit, -1)
    records = []
    for r in raw:
        try:
            records.append(json.loads(r))
        except json.JSONDecodeError:
            continue
    return list(reversed(records))


@router.get("/declined")
async def get_declined_fixes(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
) -> list[dict[str, Any]]:
    """Return recently declined fixes."""
    _require_auth(request)
    redis = await _get_redis()
    if not redis:
        return []
    raw = await redis.lrange("fixes:declined", -limit, -1)
    records = []
    for r in raw:
        try:
            records.append(json.loads(r))
        except json.JSONDecodeError:
            continue
    return list(reversed(records))


@router.get("/stats")
async def get_fix_stats(request: Request) -> dict[str, Any]:
    """Return fix queue statistics."""
    _require_auth(request)
    redis = await _get_redis()
    if not redis:
        return {"error": "Redis unavailable"}

    pending_count = await redis.llen("fixes:queue")
    approved_count = await redis.llen("fixes:approved")
    declined_count = await redis.llen("fixes:declined")
    scan_queue_count = await redis.llen("scan:vuln_queue")

    # Count approved fixes that have a PR
    approved_raw = await redis.lrange("fixes:approved", -200, -1)
    pr_created = 0
    pr_errors = 0
    for r in approved_raw:
        try:
            rec = json.loads(r)
            if rec.get("pr_url"):
                pr_created += 1
            elif rec.get("pr_status") == "error":
                pr_errors += 1
        except json.JSONDecodeError:
            continue

    return {
        "pending": pending_count,
        "approved": approved_count,
        "declined": declined_count,
        "scan_queue_depth": scan_queue_count,
        "prs_created": pr_created,
        "pr_errors": pr_errors,
    }


@router.post("/approve")
async def approve_fix(
    body: ApproveFixRequest,
    request: Request,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict[str, Any]:
    """
    Approve an LLM-generated fix and trigger the GitHub PR pipeline.

    Finds the matching pending record in fixes:queue, calls
    GitHubPRPublisher.publish(), and archives the result in fixes:approved.
    """
    payload = _require_admin(request)
    approver = str(payload.get("sub") or "").strip()
    if not approver:
        raise HTTPException(status_code=401, detail="Authenticated subject is required")
    approved_by = approver
    approver_role = payload.get("role", "")
    endpoint = body.endpoint

    redis = await _get_redis()

    # Find matching pending record. File-targeted AI proposals can produce
    # several findings for the same file in one cycle, so endpoint-only matching
    # is ambiguous and must not silently approve whichever Redis returns first.
    matches: list[tuple[dict[str, Any], str]] = []
    if redis:
        raw_list = await redis.lrange("fixes:queue", 0, 199)
        for raw in raw_list:
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if rec.get("status") != "pending":
                continue
            if body.proposal_id:
                if rec.get("id") == body.proposal_id:
                    matches.append((rec, raw))
            elif rec.get("endpoint") == endpoint:
                matches.append((rec, raw))

    if not matches:
        raise HTTPException(
            status_code=404,
            detail=f"No pending fix found for endpoint '{endpoint}'",
        )
    if not body.proposal_id and len(matches) > 1:
        raise HTTPException(
            status_code=409,
            detail=(
                f"{len(matches)} pending fixes target '{endpoint}'. "
                "Select the exact proposal_id so the wrong patch cannot be approved."
            ),
        )

    fix_record, raw_match = matches[0]

    # ── Approval quorum ───────────────────────────────────────────────────────
    #
    # This endpoint required a single `admin`, and it is the gate an AI-authored
    # code patch actually passes on its way to a pull request. `ai/policy/roles.py`
    # already declared that a repair needs two distinct approvers, at least one a
    # superadmin -- and `api/safe_agent_platform.py:decide_approval` enforced
    # exactly that on a DIFFERENT queue. One admin could approve AI-written code
    # here on their own while the rule sat one module away.
    #
    # The rule now lives in one place and both callers use it.
    approvals: list[dict[str, Any]] = list(fix_record.get("approvals") or [])
    already_approved = any(a.get("approver") == approver for a in approvals)
    if not already_approved:
        approvals.append(
            {
                "approver": approver,
                "approver_role": approver_role,
                "decision": "approve",
                "at": datetime.now(UTC).isoformat(),
            }
        )
        fix_record["approvals"] = approvals

    kind = fix_record.get("kind") or ("repair" if fix_record.get("origin") == "ai" else "manual")
    verdict = quorum(approvals, kind=kind)
    if already_approved and not verdict.met:
        raise HTTPException(
            status_code=409,
            detail="This approver has already decided on the fix; a quorum needs distinct people",
        )
    if not verdict.met:
        # Put the record back with the approval recorded on it. Removing it here
        # and re-adding it on the second approval would lose it if this process
        # died in between.
        if redis and raw_match is not None:
            await redis.lrem("fixes:queue", 1, raw_match)
            await redis.rpush("fixes:queue", json.dumps(fix_record))
        logger.info(
            "fixes router: approval recorded for %s by %s (%s) -- %s",
            endpoint,
            approver,
            approver_role or "unknown role",
            verdict.reason,
        )
        return {
            "status": "awaiting_approval",
            "endpoint": endpoint,
            "reason": verdict.reason,
            "distinct_approvers": verdict.distinct_approvers,
            "required": verdict.required,
            "needs_superadmin": verdict.needs_superadmin,
            "approvals": approvals,
        }

    # Trigger GitHub PR pipeline. Keep the proposal pending until a PR
    # actually exists: quorum approval and delivery are two different facts.
    pr_result: dict[str, Any] = {"status": "error", "error": "PR publisher did not run"}
    try:
        from security.github_pr_publisher import get_pr_publisher

        ai_full_file = fix_record.get("origin") == "ai" and bool(fix_record.get("file"))
        pr_result = await get_pr_publisher().publish(
            endpoint=endpoint,
            original_code=fix_record.get("original", ""),
            fix_code=fix_record.get("fix", ""),
            approved_by=approved_by,
            fix_ts=fix_record.get("ts") or fix_record.get("proposed_at"),
            target_file=fix_record.get("file") if ai_full_file else None,
            replace_entire_file=ai_full_file,
            expected_base_sha256=fix_record.get("base_sha256") if ai_full_file else None,
            # ADR 0062 condition 4: the PR carries the draft's run id. None is
            # written into the PR as "not recorded", never invented.
            run_id=fix_record.get("run_id") or fix_record.get("id"),
        )
    except Exception as exc:
        logger.error("fixes router: PR publisher error for %s: %s", endpoint, type(exc).__name__)
        pr_result = {"status": "error", "error": "PR publish failed — check server logs"}

    pr_created = pr_result.get("status") == "created" and bool(pr_result.get("pr_url"))
    if not pr_created:
        # Preserve both approvals and the delivery failure on the pending
        # record. An existing quorum approver may retry publication without
        # manufacturing a third approval.
        fix_record["approvals"] = approvals
        fix_record["quorum"] = verdict.reason
        fix_record["pr_status"] = "error"
        fix_record["pr_error"] = pr_result.get("error") or "PR publisher did not return a created PR"
        if redis and raw_match is not None:
            await redis.lrem("fixes:queue", 1, raw_match)
            await redis.rpush("fixes:queue", json.dumps(fix_record))
        logger.error("fixes router: approval quorum met but PR was not created for %s", endpoint)
        return {
            "status": "approval_failed",
            "endpoint": endpoint,
            "reason": "Approval quorum is complete, but no pull request was created; the fix remains pending",
            "pr_status": "error",
            "pr_error": fix_record["pr_error"],
            "approvals": approvals,
        }

    if redis and raw_match is not None:
        await redis.lrem("fixes:queue", 1, raw_match)

    # Archive only after a real pull request exists.
    approved_record = {
        **fix_record,
        "status": "approved",
        "approved_by": approved_by,
        "approvals": approvals,
        "quorum": verdict.reason,
        "approved_at": datetime.now(UTC).isoformat(),
        "pr_url": pr_result.get("pr_url"),
        "pr_number": pr_result.get("pr_number"),
        "pr_branch": pr_result.get("branch"),
        "pr_file": pr_result.get("file_path"),
        "pr_status": pr_result.get("status"),
        "pr_error": pr_result.get("error"),
    }
    if redis:
        await redis.rpush("fixes:approved", json.dumps(approved_record))
        await redis.ltrim("fixes:approved", -500, -1)

    logger.info(
        "fixes router: approved endpoint=%s pr_status=%s pr_url=%s by=%s",
        endpoint,
        pr_result.get("status"),
        pr_result.get("pr_url"),
        approved_by,
    )

    return {
        "status": "approved",
        "endpoint": endpoint,
        "pr_url": pr_result.get("pr_url"),
        "pr_number": pr_result.get("pr_number"),
        "pr_branch": pr_result.get("branch"),
        "pr_file": pr_result.get("file_path"),
        "pr_status": pr_result.get("status"),
        "pr_error": pr_result.get("error"),
    }


@router.post("/decline")
async def decline_fix(
    body: DeclineFixRequest,
    request: Request,
) -> dict[str, Any]:
    """
    Decline an LLM-generated fix.

    Removes from fixes:queue and archives in fixes:declined.
    """
    payload = _require_admin(request)
    declined_by = str(payload.get("sub") or "").strip()
    if not declined_by:
        raise HTTPException(status_code=401, detail="Authenticated subject is required")
    endpoint = body.endpoint

    redis = await _get_redis()
    found = False

    if redis:
        raw_list = await redis.lrange("fixes:queue", 0, 199)
        for raw in raw_list:
            try:
                rec = json.loads(raw)
                if rec.get("endpoint") == endpoint and rec.get("status") == "pending":
                    await redis.lrem("fixes:queue", 1, raw)
                    declined_record = {
                        **rec,
                        "status": "declined",
                        "declined_by": declined_by,
                        "declined_at": datetime.now(UTC).isoformat(),
                        "reason": body.reason,
                    }
                    await redis.rpush("fixes:declined", json.dumps(declined_record))
                    await redis.ltrim("fixes:declined", -500, -1)
                    found = True
                    break
            except json.JSONDecodeError:
                continue

    if not found:
        raise HTTPException(
            status_code=404,
            detail=f"No pending fix found for endpoint '{endpoint}'",
        )

    logger.info(
        "fixes router: declined endpoint=%s by=%s reason=%s",
        endpoint,
        declined_by,
        body.reason,
    )
    return {"status": "declined", "endpoint": endpoint}


@router.post("/scan")
async def push_scan_entry(
    body: ScanEntryRequest,
    request: Request,
) -> dict[str, Any]:
    """
    Push a vulnerability entry to the scan queue for auto-heal processing.

    Used by CI/CD pipelines, static analysis tools (bandit, semgrep), or
    manual operator submissions. HOPEFXBrain drains this queue every
    HEAL_INTERVAL seconds and generates LLM fixes.
    """
    _require_admin(request)
    redis = await _get_redis()

    entry = {
        "endpoint": body.endpoint,
        "code": body.code,
        "severity": body.severity,
        "rule": body.rule,
        "submitted_at": datetime.now(UTC).isoformat(),
    }

    if redis:
        await redis.rpush("scan:vuln_queue", json.dumps(entry))
        queue_depth = await redis.llen("scan:vuln_queue")
        logger.info(
            "fixes router: scan entry queued endpoint=%s severity=%s rule=%s depth=%d",
            body.endpoint,
            body.severity,
            body.rule,
            queue_depth,
        )
        return {
            "status": "queued",
            "endpoint": body.endpoint,
            "queue_depth": queue_depth,
        }

    # There is no in-memory scan queue. Claiming "queued_in_memory" here was a
    # false success: the caller was told the vulnerability entered the healing
    # pipeline while the record was discarded. This is a state-changing
    # control path, so unavailable persistence must fail closed.
    logger.error(
        "fixes router: scan entry NOT queued for %s — Redis unavailable",
        body.endpoint,
    )
    raise HTTPException(
        status_code=503,
        detail="Scan queue unavailable; vulnerability was not recorded",
    )
