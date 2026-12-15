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
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from ai.core import review_store
from ai.departments import build_tool_bus
from ai.tools.bus import ToolDenied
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


@router.get("/tools")
async def list_safe_tools(user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """What this surface may run, and — for everything else — why not (F-76).

    Before this, the only way to learn the boundary was to be refused by it: the
    allowlist was a private constant and a tool the registry denied came back as
    a ``200`` with the exception's class name in it. The catalog states the
    boundary up front, including the case where the allowlist and the deployed
    bus **disagree** — a tool that is offered here and registered nowhere is a
    configuration fault, and reporting it as an ordinary refusal is how it stays
    unnoticed.
    """
    from ai.departments import all_actions, implemented_actions

    implemented = {action.name for action in implemented_actions()}
    declared = {action.name: action for action in all_actions()}
    # `build_tool_bus` registers exactly `implemented_actions()`, so the catalog
    # can answer "is it registered?" from that same table without building a bus
    # to introspect. One source, no private attribute.

    offered: list[dict[str, Any]] = []
    disagreements: list[dict[str, Any]] = []
    for name in sorted(_SAFE_TOOLS):
        action = declared.get(name)
        registered = name in implemented
        entry: dict[str, Any] = {
            "tool": name,
            "registered_in_bus": registered,
            "declared": action is not None,
            "risk": getattr(getattr(action, "risk", None), "value", None) if action else None,
            "summary": getattr(action, "summary", "") if action else "",
            "requires_approval": bool(getattr(action, "requires_approval", False)) if action else False,
            "callable_now": registered,
            "reason": None
            if registered
            else (
                "offered by the read-only allowlist but implemented nowhere on the bus; this is a "
                "configuration disagreement, not a permission decision"
            ),
        }
        offered.append(entry)
        if not registered:
            disagreements.append({"tool": name, "kind": "allowlisted_but_not_implemented"})

    withheld: list[dict[str, Any]] = []
    for name in sorted(set(declared) - _SAFE_TOOLS):
        action = declared[name]
        risk = getattr(action.risk, "value", str(action.risk))
        withheld.append(
            {
                "tool": name,
                "risk": risk,
                "requires_approval": bool(action.requires_approval),
                "offered_here": False,
                "reason": (
                    "not in the read-only AI Core allowlist; invoking it needs a durable human approval "
                    "bound to the exact invocation, which this surface does not collect"
                    if action.requires_approval or risk in {"live_trading", "irreversible"}
                    else "not in the read-only AI Core allowlist for this surface"
                ),
            }
        )

    return {
        "offered": offered,
        "offered_count": len(offered),
        "withheld": withheld,
        "withheld_count": len(withheld),
        "disagreements": disagreements,
        "boundary": "read-only ToolBus; every call runs with no caller-supplied arguments",
        "live_mode": False,
        "note": (
            "A tool listed as withheld is not a tool this deployment lacks — it is one this surface "
            "will not run without an approval nobody here can grant."
        ),
        "checked_at": datetime.now(UTC).isoformat(),
    }


@router.post("/tools/{tool_name}")
async def execute_safe_tool(tool_name: str, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """Invoke one fixed, read-only ToolBus action with no caller arguments.

    A refusal is reported as a refusal (F-76). This route used to catch every
    exception and return ``200`` with ``allowed: false`` and the exception's
    *class name* in ``reason_codes`` — so a denied call looked like a successful
    call that happened to say no, and the registry's actual reason codes
    (``tool_disabled``, ``human_approval_required``, ``tool_not_registered``)
    were replaced by the word ``ToolDenied`` on the way out.
    """
    if tool_name not in _SAFE_TOOLS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "tool": tool_name,
                "gate": "read_only_allowlist",
                "reason_codes": ["not_in_read_only_allowlist"],
                "boundary": "read-only ToolBus",
                "note": "GET /api/ai-core/tools lists what this surface may run",
            },
        )
    bus = build_tool_bus(live_mode=False)
    try:
        result = bus.invoke(tool_name, operator=user.sub, allowed_actions={tool_name}, approved=False)
    except ToolDenied as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "tool": tool_name,
                "gate": "tool_permission_registry",
                "reason_codes": list(exc.reason_codes) or ["denied_without_a_reason_code"],
                "boundary": "read-only ToolBus",
                "note": "the tool was not run; nothing executed on the caller's behalf",
            },
        ) from exc
    except Exception as exc:
        # Not a denial: this tool is offered by the allowlist and the deployed bus
        # cannot run it. A configuration fault reported as an ordinary refusal is
        # how it stays unnoticed, so it gets its own gate and status.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "tool": tool_name,
                "gate": "tool_not_invokable",
                "reason_codes": [type(exc).__name__],
                "boundary": "read-only ToolBus",
                "remedy": (
                    "this tool is in the read-only allowlist but the assembled bus could not run it; "
                    "GET /api/ai-core/tools reports which allowlisted tools are registered"
                ),
            },
        ) from exc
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


class PresenceMissionRequest(BaseModel):
    """Read-only multi-department mission dispatched through AI Presence Orchestrator."""

    model_config = ConfigDict(extra="forbid")

    mission: Literal["platform_audit", "market_risk_brief", "security_posture", "full_platform_sweep"] = (
        "platform_audit"
    )
    departments: list[str] | None = Field(default=None, max_length=19)


@router.post("/presence/orchestrate", summary="Run a governed read-only mission via AI Presence Orchestrator")
async def presence_orchestrate(
    body: PresenceMissionRequest,
    user: TokenPayload = Depends(_superadmin),
) -> dict[str, Any]:
    """Execute read-only multi-department synthesis via ``hopefx.presence.orchestrator``."""
    if user.role != _SUPERADMIN_ROLE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="AI Presence orchestration is restricted to the Super Admin.",
        )

    from ai.agent.presence_brain import PresenceOrchestrator
    from ai.agent.registry import AgentRegistryError

    brain = PresenceOrchestrator()
    bus = build_tool_bus(live_mode=False)
    try:
        return await asyncio.to_thread(
            brain.run_mission,
            body.mission,
            bus=bus,
            operator=user.sub,
            departments=body.departments,
        )
    except AgentRegistryError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
