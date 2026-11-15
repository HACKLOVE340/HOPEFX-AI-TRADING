from __future__ import annotations

"""Superadmin review endpoints for AI recovery decisions."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.auth import TokenPayload
from core.ai_tool_permissions import ToolPermissionRegistry
from ._shared import _log_superadmin_action, _require_superadmin

router = APIRouter(prefix="/superadmin/ai-operations", tags=["ai-operations"])


def _registry() -> ToolPermissionRegistry:
    """The department registry, which is the one the ToolBus is built from.

    This router kept a second, hand-written catalog — three tools at version
    `permissions-2026-09-05` — that nothing validated against the real one and
    that no bus was ever built from. It could not answer for the actions that
    exist, and it could answer for tools that do not: the review surface for AI
    tool permissions was reviewing a list nobody executed.

    Imported lazily because `ai.departments` builds the action table and the
    durable approval store, which a router should not do at import time.
    """
    from ai.departments import permission_registry

    return permission_registry()


class ToolReviewBody(BaseModel):
    tool_name: str = Field(min_length=1, max_length=128)
    approved: bool = False
    live_mode: bool = False


@router.get("/permissions")
async def get_permissions(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    try:
        registry = _registry()
    except Exception as exc:  # a registry that cannot be built is not an empty catalog
        raise HTTPException(
            status_code=503,
            detail=f"the department tool registry is unavailable: {type(exc).__name__}",
        ) from exc
    names = registry.tool_names()
    return {
        "version": registry.version,
        "tools": list(names),
        # Which of them need a durable human approval, read from the same object
        # that will enforce it.
        "approval_required": [name for name in names if registry.approval_required(name)],
    }


@router.post("/permissions/review")
async def review_permission(
    body: ToolReviewBody,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    try:
        registry = _registry()
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"the department tool registry is unavailable: {type(exc).__name__}",
        ) from exc
    review = registry.review(body.tool_name, approved=body.approved, live_mode=body.live_mode)
    _log_superadmin_action(user, "ai_tool_permission_review", f"tool={body.tool_name} allowed={review.allowed}")
    return {
        "allowed": review.allowed,
        "reason_codes": review.reason_codes,
        "permission_version": review.permission_version,
    }


@router.post("/recovery/assess")
async def assess_recovery(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    from security.self_healer import get_healer

    healer = get_healer()
    if not hasattr(healer, "run_ai_recovery_assessment"):
        raise HTTPException(status_code=503, detail="AI recovery assessment is unavailable")
    assessment = await healer.run_ai_recovery_assessment("operator-assessment")
    _log_superadmin_action(user, "ai_recovery_assessment", assessment["decision"]["action"])
    return assessment


@router.get("/recovery/latest")
async def latest_recovery_report(user: TokenPayload = Depends(_require_superadmin)) -> dict:
    from security.self_healer import get_healer

    report = get_healer().get_last_diagnostic_report()
    return {"report": report, "repair_applied": False, "execution_mode": "assessment_only"}
