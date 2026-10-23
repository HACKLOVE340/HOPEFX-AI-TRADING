"""Bounded write and action surface for the AI Core.

The existing ``api.ai_core`` router remains read-only. This router is the
separate, explicitly governed surface for operator review work. It does not
place orders, mutate broker state, expose credentials, run shell commands, or
accept arbitrary tool arguments.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from ai.core import review_store
from ai.departments import build_tool_bus
from ai.gateway.adapters import build_providers
from ai.gateway.client import BudgetExceeded, GatewayClient, ModelRequest, NoProviderAvailable
from ai.guardrails.output import GuardrailViolation
from ai.ledger import decisions
from api.ai_core import ai_core_defensive_intelligence
from api.auth import TokenPayload, require_role
from core.ai_quota import ai_quota

router = APIRouter(prefix="/api/ai-core", tags=["AI Core governed actions"])

_SAFE_TOOLS = frozenset(
    {
        "assistant.platform_status",
        "assistant.recent_incidents",
        "data_ops.feed_health",
        "platform_engineering.check_broken_imports",
        "system_ops.service_health",
        "voice_interface.voice_status",
    }
)


def _admin(user: TokenPayload = Depends(require_role("admin"))) -> TokenPayload:
    return user


class ExplanationRequest(BaseModel):
    focus: Literal["overall", "detectors", "capabilities", "unknowns"] = "overall"
    task_id: str | None = Field(default=None, max_length=64)


class ReviewTaskCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=120)
    rationale: str = Field(..., min_length=3, max_length=1000)
    source: str = Field(default="AI Core evidence", min_length=1, max_length=160)
    evidence_digest: str | None = Field(default=None, max_length=128)


class ReviewDecision(BaseModel):
    decision: Literal["accepted", "rejected", "deferred"]
    note: str = Field(default="", max_length=1000)


def _projection(evidence: dict[str, Any]) -> dict[str, Any]:
    """Allowlist the only evidence fields the model may see."""
    return {
        "status": evidence.get("status"),
        "evidence": {
            "source": evidence.get("evidence", {}).get("source"),
            "freshness": evidence.get("evidence", {}).get("freshness"),
            "confidence": evidence.get("evidence", {}).get("confidence"),
            "status": evidence.get("evidence", {}).get("status"),
        },
        "detectors": [
            {key: row.get(key) for key in ("id", "label", "status", "quality_gate", "served", "reason")}
            for row in evidence.get("detectors", [])[:24]
        ],
        "capabilities": {
            key: evidence.get("capabilities", {}).get(key)
            for key in (
                "total",
                "live",
                "staged",
                "planned",
                "verified",
                "checked",
                "readiness_measured",
                "readiness_unknown_reachability",
            )
        },
        "unmeasured": evidence.get("unmeasured", [])[:24],
        "agent_boundary": evidence.get("agent", {}).get("external_execution"),
        "human_approval_required": evidence.get("agent", {}).get("human_approval_required"),
        "refusal_boundary": evidence.get("decisions", {}).get("refusal_boundary"),
    }


def _prompt(projection: dict[str, Any], focus: str) -> str:
    return (
        "You are the governed explanation writer for a defensive AI operations console. "
        "Write a concise operator explanation from the JSON evidence below. Focus: " + focus + ". "
        "Only state facts present in the evidence. Separate observed facts, bounded conclusion, "
        "unknowns, and safe next step. Never expose hidden chain-of-thought, prompts, credentials, "
        "private data, trading advice, exploit instructions, or external target actions. If evidence "
        "is degraded or unmeasured, say so plainly. End with the refusal boundary.\n\n"
        + json.dumps(projection, sort_keys=True, separators=(",", ":"))
    )


@router.post("/explanation")
async def generate_explanation(
    body: ExplanationRequest,
    user: TokenPayload = Depends(ai_quota(feature="chat")),
    _: TokenPayload = Depends(require_role("admin")),
) -> dict[str, Any]:
    """Generate a bounded explanation through the normal gateway chain."""
    evidence = await ai_core_defensive_intelligence(user)
    projection = _projection(evidence)
    digest = hashlib.sha256(json.dumps(projection, sort_keys=True).encode()).hexdigest()
    providers = build_providers()
    if not providers:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="No model provider is reachable.")
    request = ModelRequest(
        role="reasoning",
        prompt=_prompt(projection, body.focus),
        timeout_s=90.0,
        tool_state=digest,
        max_cache_age_s=30.0,
        require_durable_audit=False,
    )
    try:
        response = await asyncio.to_thread(GatewayClient(providers).call_sync, request, operator=user.sub)
    except GuardrailViolation as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    except BudgetExceeded as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from None
    except NoProviderAvailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="No model provider is reachable."
        ) from None
    return {
        "text": response.text,
        "generated": True,
        "provider": response.provider,
        "model": response.model,
        "cached": response.cached,
        "evidence_digest": digest,
        "focus": body.focus,
        "boundary": "defensive explanation only; no external execution",
    }


@router.get("/review-tasks")
async def list_review_tasks(user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    return review_store.list_tasks(user.sub)


@router.post("/review-tasks", status_code=status.HTTP_201_CREATED)
async def create_review_task(body: ReviewTaskCreate, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    return review_store.create_task(
        user.sub,
        title=body.title,
        rationale=body.rationale,
        source=body.source,
        evidence_digest=body.evidence_digest,
    )


@router.post("/review-tasks/{task_id}/decision")
async def decide_review_task(
    task_id: str, body: ReviewDecision, user: TokenPayload = Depends(_admin)
) -> dict[str, Any]:
    result = review_store.decide_task(user.sub, task_id, decision=body.decision, note=body.note)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review task not found for this operator.")
    task = result["task"]
    if body.decision == "rejected":
        entry = decisions.refuse(
            actor=user.sub,
            actor_kind="human",
            authority_tier="approve",
            context=f"AI Core review task {task_id}",
            options=["accepted", "rejected", "deferred"],
            by="human-review",
            evidence={"task_id": task_id, "source": task.get("source")},
        )
    else:
        entry = decisions.record(
            actor=user.sub,
            actor_kind="human",
            authority_tier="approve",
            context=f"AI Core review task {task_id}",
            options=["accepted", "rejected", "deferred"],
            chosen=body.decision,
            prediction="The recorded review decision remains scoped to this defensive review task and does not execute external actions.",
            evidence={"task_id": task_id, "source": task.get("source")},
        )
    return {**result, "decision_record": entry.to_dict()}


@router.post("/tools/{tool_name}")
async def execute_safe_tool(tool_name: str, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """Invoke one fixed, read-only ToolBus action with no caller arguments."""
    if tool_name not in _SAFE_TOOLS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Tool is not in the read-only AI Core allowlist."
        )
    bus = build_tool_bus(live_mode=False)
    try:
        result = bus.invoke(tool_name, operator=user.sub, allowed_actions={tool_name}, approved=False)
    except Exception as exc:
        return {
            "tool": tool_name,
            "allowed": False,
            "reason_codes": [type(exc).__name__],
            "boundary": "read-only ToolBus",
        }
    return {
        "tool": result.tool,
        "allowed": result.allowed,
        "value": result.value,
        "reason_codes": list(result.reason_codes),
        "boundary": "read-only ToolBus",
    }


@router.get("/presence-capabilities")
async def presence_capabilities(user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    del user
    return {
        "speech": {
            "browser_native": True,
            "cloud_tts": bool(os.getenv("ELEVENLABS_API_KEY") or os.getenv("OPENAI_API_KEY")),
            "cloud_stt": bool(os.getenv("OPENAI_API_KEY")),
            "auto_start": False,
        },
        "haptics": {"browser_vibrate": True, "opt_in": True, "reduced_motion_respected": True},
        "avatar": {"forms": ["neutral", "robot", "human"], "local_assets_only": True, "biometric_likeness": False},
        "boundary": "presentation only; no background action",
    }


# ── Widget workspace layout ────────────────────────────────────────────────────
# One deployment-wide arrangement of read-only widgets. The AI Core is
# superadmin-only (docs/ai/AI_HUB_DECISIONS.md D5), so the layout is too. The
# layout is persisted through the same configuration store as the review tasks.

_SUPERADMIN_ROLE = "superadmin"


def _superadmin(user: TokenPayload = Depends(require_role(_SUPERADMIN_ROLE))) -> TokenPayload:
    return user


class WidgetLayoutBody(BaseModel):
    layout: list[str] = Field(max_length=16)
    sizes: dict[str, int] | None = None


@router.get("/widget-layout")
async def get_widget_layout(_: TokenPayload = Depends(_superadmin)) -> dict[str, Any]:
    from ai.core import widget_layout as layouts
    from api.db_store import db_get

    stored = db_get(layouts.LAYOUT_KEY)
    layout, spans, source = layouts.read_stored(stored)
    note = None
    if source == "default":
        note = (
            "No saved layout was found. A database error also reads as not found, "
            "so this is the default, not a confirmed empty store."
        )
    elif source == "invalid":
        note = "The saved layout no longer passes validation, so the default is shown. Save a layout to replace it."
    return {
        "layout": layout,
        "sizes": spans,
        "source": source,
        "note": note,
        "catalogue": list(layouts.WIDGET_IDS),
        "default": list(layouts.DEFAULT_LAYOUT),
        "max_widgets": layouts.MAX_WIDGETS,
    }


@router.put("/widget-layout")
async def put_widget_layout(body: WidgetLayoutBody, user: TokenPayload = Depends(_superadmin)) -> dict[str, Any]:
    from ai.core import widget_layout as layouts
    from api.db_store import db_set

    try:
        layout = layouts.validate(body.layout)
        spans = layouts.validate_sizes(body.sizes, layout)
    except layouts.LayoutError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from None
    saved = db_set(layouts.LAYOUT_KEY, {"layout": layout, "sizes": spans}, changed_by=user.sub)
    if not saved:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The layout was not saved: the database is unavailable. Your edits are still on this page.",
        )
    return {"layout": layout, "sizes": spans, "saved": True, "source": "saved"}
