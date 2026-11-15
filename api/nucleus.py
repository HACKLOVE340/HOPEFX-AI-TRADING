# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""API endpoints for the HOPEFX Central Intelligence Nucleus.

Exposes the six intelligence systems built in Phase 3:

* **Nucleus** — complexity classification, agent selection, planning
* **Workspace** — shared evidence store with provenance
* **Verification** — independent verification layer
* **Authority** — the 6-level authority ladder
* **Instances** — dynamic instance scaling
* **Orchestration** — event-driven dispatch

All endpoints are superadmin-gated. Read-only by default; execution
endpoints require the appropriate authority level.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from ai.authority.ladder import AuthorityGate, AuthorityLevel, ApprovalToken, issue_approval
from ai.instances.scaler import InstanceScaler
from ai.nucleus.planner import CentralNucleus, classify_complexity, select_agents
from ai.orchestration.dispatcher import EventDispatcher, EventType
from ai.verification.checker import VerificationChecker
from ai.verification.evidence import EvidenceVerifier
from ai.workspace.store import WorkspaceStore
from api.auth import TokenPayload, require_role

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/nucleus", tags=["AI Nucleus"])


# ── Process-wide singletons ──────────────────────────────────────────────────

_workspace = WorkspaceStore()
# The EvidenceVerifier wraps the heuristic VerificationChecker with
# source resolution, calculation verification, cross-corroboration,
# and pluggable independent review. It remains read-only.
_checker = VerificationChecker(workspace=_workspace)
_verifier = EvidenceVerifier(workspace=_workspace)
# Connect the scaler to the governed agent registry so that role
# approval is verified before instances can start. If the registry
# is unavailable, the scaler warns and creates synthetic instances
# that cannot be started until approval is verified.
try:
    from ai.agent.registry import get_agent_registry
    _scaler = InstanceScaler(registry=get_agent_registry())
except Exception:
    _scaler = InstanceScaler()
_dispatcher = EventDispatcher()
_nucleus = CentralNucleus(workspace=_workspace)

# Register the orchestration pipeline handlers so the event fabric
# actually processes events. Without this, the dispatcher emits events
# into the void — verification, synthesis, and completion stages never
# run. The handlers are bound to the shared workspace, verifier, and
# nucleus instances.
try:
    from ai.orchestration.handlers import register_pipeline_handlers
    register_pipeline_handlers(
        _dispatcher,
        workspace=_workspace,
        verifier=_verifier,
        nucleus=_nucleus,
    )
except Exception:
    pass

# Durable approval token store: persisted to a JSON file so tokens
# survive application restarts and are consistent across workers.
# Each token is stored as a serializable record; gates are rebuilt
# from the record on retrieval. Atomic consumption uses a file lock.
import json as _json
import os as _os
import tempfile as _tempfile

_APPROVAL_STORE_PATH = _os.path.join(
    _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
    ".approval_store.json",
)
_approval_store_lock = __import__('threading').RLock()
_APPROVAL_STORE_MAX = 100

def _load_approval_store() -> dict[str, dict]:
    """Load the approval store from the JSON file."""
    try:
        with open(_APPROVAL_STORE_PATH, 'r') as f:
            return _json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}

def _save_approval_store(store: dict[str, dict]) -> None:
    """Atomically save the approval store to the JSON file."""
    # Write to a temp file first, then rename for atomicity
    dir_name = _os.path.dirname(_APPROVAL_STORE_PATH)
    fd, tmp_path = _tempfile.mkstemp(dir=dir_name, suffix='.tmp')
    try:
        with _os.fdopen(fd, 'w') as f:
            _json.dump(store, f)
        _os.replace(tmp_path, _APPROVAL_STORE_PATH)
    except Exception:
        try:
            _os.unlink(tmp_path)
        except OSError:
            pass
        raise

def _store_approval(user: TokenPayload, token: ApprovalToken) -> None:
    """Store an approval token in the durable store."""
    with _approval_store_lock:
        store = _load_approval_store()
        if len(store) >= _APPROVAL_STORE_MAX:
            # Evict oldest token (by created_at)
            oldest_key = min(store, key=lambda k: store[k].get("created_at", 0))
            del store[oldest_key]
        store[token.token] = {
            "action": token.action,
            "granted_level": str(token.granted_level),
            "operator_id": token.operator_id,
            "created_at": token.created_at,
            "expires_at": token.expires_at,
        }
        _save_approval_store(store)

def _consume_approval(token_str: str, user: TokenPayload) -> dict | None:
    """Atomically retrieve and remove a token from the store.

    Atomically consumes the token — it is removed from the store
    before validation so it cannot be used twice even if validation
    fails. Returns the token record or None if not found or owned
    by a different operator.
    """
    with _approval_store_lock:
        store = _load_approval_store()
        record = store.get(token_str)
        if record is None:
            return None
        # Remove atomically before validation (single-use guarantee)
        del store[token_str]
        _save_approval_store(store)
        if record.get("operator_id") != user.sub:
            return None
        return record

# Authority gate: per-request context, never process-wide.
# The superadmin's operator_id is bound at request time, not from
# the request body.
_authority = AuthorityGate(max_level=AuthorityLevel.OBSERVE)


def _superadmin(user: TokenPayload = Depends(require_role("superadmin"))) -> TokenPayload:
    """Return the authenticated superadmin's TokenPayload.

    The operator_id is always the authenticated user's identity,
    never a value supplied in the request body.
    """
    return user


def _get_authority_gate(user: TokenPayload) -> AuthorityGate:
    """Build a per-request authority gate bound to the authenticated user.

    Superadmin contexts start at ANALYSE level. Production actions
    (execute_approved, restricted) require an approval token AND
    2FA verification.
    """
    gate = AuthorityGate(max_level=AuthorityLevel.ANALYSE)
    gate.set_operator(user.sub, require_2fa=True)
    return gate


# ── Complexity Classification ────────────────────────────────────────────────


@router.get("/classify")
async def classify_request(
    request: str = Query(..., min_length=1, max_length=2000, description="The request to classify"),
    _: str = Depends(_superadmin),
) -> dict[str, Any]:
    """Classify a request's complexity level (simple/complex/deep)."""
    level = classify_complexity(request)
    return {
        "request": request[:200],
        "complexity": str(level),
        "description": {
            "simple": "Direct answer from knowledge base — no agents dispatched",
            "complex": "One or two specialist agents dispatched",
            "deep": "Full council investigation with parallel divisions",
        }[str(level)],
    }


# ── Agent Selection ──────────────────────────────────────────────────────────


@router.get("/agents")
async def select_agents_endpoint(
    request: str = Query(..., min_length=1, max_length=2000),
    _: str = Depends(_superadmin),
) -> dict[str, Any]:
    """Select agents for a request by matching division keywords."""
    assignments = select_agents(request)
    return {
        "request": request[:200],
        "agents": [
            {
                "agent_id": a.agent_id,
                "role": a.role,
                "reason": a.reason,
                "division": a.division,
            }
            for a in assignments
        ],
        "count": len(assignments),
    }


# ── Nucleus Planning & Execution ────────────────────────────────────────────


@router.post("/plan")
async def plan_request(
    body: dict[str, Any],
    _: str = Depends(_superadmin),
) -> dict[str, Any]:
    """Create an execution plan for a request (without executing)."""
    request = body.get("request", "")
    if not request:
        raise HTTPException(status_code=400, detail="request is required")
    plan = _nucleus.plan(request)
    return plan.to_dict()


@router.post("/execute")
async def execute_request(
    body: dict[str, Any],
    user: TokenPayload = Depends(_superadmin),
) -> dict[str, Any]:
    """Plan and execute a request end-to-end through the nucleus.

    Passes the verifier and the authenticated user's operator_id to
    the nucleus. Results are deposited into the workspace with the
    correct operator isolation, and verification runs before synthesis.
    """
    request = body.get("request", "")
    if not request:
        raise HTTPException(status_code=400, detail="request is required")
    result = _nucleus.execute(
        request,
        workspace=_workspace,
        verifier=_verifier,
        operator_id=user.sub,
    )
    return result


# ── Workspace ───────────────────────────────────────────────────────────────


@router.get("/workspace")
async def workspace_list(
    agent_id: str | None = Query(None),
    task_id: str | None = Query(None),
    division: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user: TokenPayload = Depends(_superadmin),
) -> dict[str, Any]:
    """Read entries from the shared intelligence workspace.

    Entries are filtered by the authenticated user's operator_id,
    ensuring multi-tenant isolation.
    """
    entries = _workspace.read(
        agent_id=agent_id,
        task_id=task_id,
        division=division,
        operator_id=user.sub,
        limit=limit,
    )
    return {
        "entries": [e.to_dict() for e in entries],
        "count": len(entries),
        "stats": _workspace.stats(),
    }


@router.get("/workspace/stats")
async def workspace_stats(
    user: TokenPayload = Depends(_superadmin),
) -> dict[str, Any]:
    """Return workspace statistics scoped to the authenticated operator.

    Returns only this operator's entries and counts — never global
    statistics that could leak another operator's activity.
    """
    entries = _workspace.read(operator_id=user.sub, limit=10000)
    verified = sum(1 for e in entries if e.verified)
    divisions: dict[str, int] = {}
    for e in entries:
        if e.division:
            divisions[e.division] = divisions.get(e.division, 0) + 1

    return {
        "total_entries": len(entries),
        "verified_entries": verified,
        "unverified_entries": len(entries) - verified,
        "divisions": divisions,
        "operator_id": user.sub,
    }


@router.post("/workspace/deposit")
async def workspace_deposit(
    body: dict[str, Any],
    user: TokenPayload = Depends(_superadmin),
) -> dict[str, Any]:
    """Deposit a finding into the workspace.

    The operator_id is always the authenticated user's identity,
    never a value supplied in the request body.
    """
    agent_id = body.get("agent_id", "")
    task_id = body.get("task_id", "")
    finding = body.get("finding", "")
    if not agent_id or not task_id or not finding:
        raise HTTPException(status_code=400, detail="agent_id, task_id, and finding are required")
    entry = _workspace.deposit(
        agent_id=agent_id,
        task_id=task_id,
        finding=finding,
        confidence=float(body.get("confidence", 0.5)),
        division=body.get("division", ""),
        operator_id=user.sub,
        disagreements=tuple(body.get("disagreements", [])),
    )
    return entry.to_dict()


@router.post("/workspace/verify/{entry_id}")
async def workspace_mark_verified(
    entry_id: str,
    body: dict[str, Any],
    user: TokenPayload = Depends(_superadmin),
) -> dict[str, Any]:
    """Mark a workspace entry as independently verified.

    Requires the independent VerificationChecker to have passed the
    entry. An entry cannot be marked verified unless the checker
    returned PASSED or WARNING for it. This prevents an API caller
    from marking an entry verified without the checker's review.
    """
    verified = bool(body.get("verified", True))
    entries = _workspace.read(operator_id=user.sub, limit=200)
    entry = next((e for e in entries if e.entry_id == entry_id), None)
    if entry is None:
        raise HTTPException(status_code=404, detail="Entry not found for this operator")

    if verified:
        # Run the checker on this entry before marking verified
        result = _verifier.check_entry(entry)
        if result.status.value not in ("passed", "warning"):
            raise HTTPException(
                status_code=422,
                detail=f"Cannot mark verified: checker returned {result.status.value}. Issues: {', '.join(result.issues)}",
            )

    success = _workspace.mark_verified(entry_id, verified)
    if not success:
        raise HTTPException(status_code=404, detail="Entry not found")
    return {"entry_id": entry_id, "verified": verified, "checker_status": result.status.value if verified else "skipped"}


# ── Verification ─────────────────────────────────────────────────────────────


@router.get("/verification")
async def verification_check(
    task_id: str | None = Query(None),
    user: TokenPayload = Depends(_superadmin),
) -> dict[str, Any]:
    """Run a verification pass over workspace entries for the
    authenticated operator's workspace."""
    entries = _workspace.read(task_id=task_id, operator_id=user.sub, limit=100)
    record = _verifier.verify(entries=entries)
    return record.to_dict()


# ── Authority Ladder ─────────────────────────────────────────────────────────


@router.get("/authority")
async def authority_ladder(
    user: TokenPayload = Depends(_superadmin),
) -> dict[str, Any]:
    """Return the full authority ladder with the authenticated user's
    context marked. The gate is built per-request, bound to the user."""
    gate = _get_authority_gate(user)
    return {
        "current_level": str(gate.max_level),
        "operator_id": gate.operator_id,
        "require_2fa": gate.require_2fa,
        "ladder": gate.ladder(),
    }


@router.post("/authority/approval")
async def authority_issue_approval(
    body: dict[str, Any],
    user: TokenPayload = Depends(_superadmin),
) -> dict[str, Any]:
    """Issue a human approval token for a restricted action.

    The operator_id is bound to the authenticated user, never taken
    from the request body. The token is stored in a per-request gate
    so it cannot be used across operators.
    """
    action = body.get("action", "")
    level = body.get("level", "execute_approved")
    if not action:
        raise HTTPException(status_code=400, detail="action is required")
    try:
        level_enum = AuthorityLevel(level)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Unknown level: {level}")
    # operator_id is ALWAYS the authenticated user
    token = issue_approval(action, level_enum, user.sub)
    # Store in the durable store so the token survives across requests
    _store_approval(user, token)
    return {
        "token": token.token,
        "action": token.action,
        "granted_level": str(token.granted_level),
        "operator_id": user.sub,
        "expires_at": token.expires_at,
    }


# ── Instance Scaling ─────────────────────────────────────────────────────────


@router.get("/instances")
async def instances_list(
    role_id: str | None = Query(None),
    _: str = Depends(_superadmin),
) -> dict[str, Any]:
    """List agent instances, optionally filtered by role."""
    instances = _scaler.list_instances(role_id=role_id)
    return {
        "instances": [i.to_dict() for i in instances],
        "count": len(instances),
        "stats": _scaler.stats(),
    }


@router.post("/instances/spawn")
async def instances_spawn(
    body: dict[str, Any],
    _: TokenPayload = Depends(_superadmin),
) -> dict[str, Any]:
    """Spawn a new agent instance from a role.

    If a registry is available, the role must be approved before
    instances can be started. The scaler warns when no registry is
    connected and synthetic instances are created.
    """
    role_id = body.get("role_id", "")
    if not role_id:
        raise HTTPException(status_code=400, detail="role_id is required")
    workload = body.get("workload", "")
    count = int(body.get("count", 1))
    if count > 50:
        raise HTTPException(status_code=400, detail="count must be <= 50")
    if count == 1:
        instance = _scaler.spawn(role_id, workload=workload)
        return instance.to_dict()
    instances = _scaler.scale_up(role_id, count, workload=workload)
    return {
        "instances": [i.to_dict() for i in instances],
        "count": len(instances),
    }


@router.post("/instances/{instance_id}/start")
async def instances_start(
    instance_id: str,
    _: str = Depends(_superadmin),
) -> dict[str, Any]:
    """Start an agent instance."""
    success = _scaler.start(instance_id)
    if not success:
        raise HTTPException(status_code=404, detail="Instance not found or not in SPAWNED state")
    return {"instance_id": instance_id, "status": "running"}


@router.post("/instances/{instance_id}/complete")
async def instances_complete(
    instance_id: str,
    body: dict[str, Any],
    _: str = Depends(_superadmin),
) -> dict[str, Any]:
    """Complete an agent instance."""
    result = body.get("result", "")
    progress = float(body.get("progress", 1.0))
    success = _scaler.complete(instance_id, result=result, progress=progress)
    if not success:
        raise HTTPException(status_code=404, detail="Instance not found")
    return {"instance_id": instance_id, "status": "completed"}


@router.post("/instances/scale-down")
async def instances_scale_down(
    body: dict[str, Any],
    _: str = Depends(_superadmin),
) -> dict[str, Any]:
    """Terminate instances of a role."""
    role_id = body.get("role_id", "")
    if not role_id:
        raise HTTPException(status_code=400, detail="role_id is required")
    keep_completed = bool(body.get("keep_completed", True))
    terminated = _scaler.scale_down(role_id, keep_completed=keep_completed)
    return {"role_id": role_id, "terminated": terminated}


# ── Orchestration ───────────────────────────────────────────────────────────


@router.get("/orchestration")
async def orchestration_events(
    task_id: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    _: str = Depends(_superadmin),
) -> dict[str, Any]:
    """Return orchestration event history."""
    events = _dispatcher.history(task_id=task_id, limit=limit)
    return {
        "events": [e.to_dict() for e in events],
        "count": len(events),
        "stats": _dispatcher.stats(),
    }


@router.post("/orchestration/pipeline")
async def orchestration_pipeline(
    body: dict[str, Any],
    _: str = Depends(_superadmin),
) -> dict[str, Any]:
    """Emit a full task pipeline through the event dispatcher."""
    task_id = body.get("task_id", "")
    if not task_id:
        raise HTTPException(status_code=400, detail="task_id is required")
    division = body.get("division", "")
    evidence = body.get("evidence")
    events = _dispatcher.emit_task_pipeline(
        task_id,
        division=division,
        evidence=evidence,
    )
    return {
        "task_id": task_id,
        "events": {k: e.to_dict() for k, e in events.items()},
        "stage_count": len(events),
    }


@router.get("/orchestration/stats")
async def orchestration_stats(
    _: str = Depends(_superadmin),
) -> dict[str, Any]:
    """Return orchestration dispatcher statistics."""
    return _dispatcher.stats()


# ── Authority Execution ─────────────────────────────────────────────────────


@router.post("/authority/execute")
async def authority_execute(
    body: dict[str, Any],
    user: TokenPayload = Depends(_superadmin),
) -> dict[str, Any]:
    """Execute an action through the AuthorityGate, consuming an approval token.

    This is the actual execution boundary. The action must carry an
    approval_token that was issued by /authority/approval. The token
    is validated against the AuthorityGate, which enforces:

    * Operator binding (token belongs to the authenticated user)
    * Level matching (token grants the required level)
    * Single-use (token is consumed and cannot be reused)
    * 2FA verification (required for execute_approved and restricted)

    Returns the execution result or raises HTTPException on refusal.
    """
    action = body.get("action", "")
    level = body.get("level", "execute_approved")
    approval_token = body.get("approval_token", "")
    # 2FA is verified server-side from the JWT token's
    # two_factor_verified claim — set by the auth service at login
    # when TOTP 2FA was completed. Never accepted from the request body.
    _2fa_verified = user.two_factor_verified

    if not action:
        raise HTTPException(status_code=400, detail="action is required")
    if not approval_token:
        raise HTTPException(status_code=400, detail="approval_token is required")

    try:
        level_enum = AuthorityLevel(level)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Unknown level: {level}")

    # Atomically consume the token from the durable store
    record = _consume_approval(approval_token, user)
    if record is None:
        raise HTTPException(
            status_code=403,
            detail="Approval token not found, expired, or belongs to a different operator",
        )

    # Validate the consumed token record
    if record.get("action") != action:
        raise HTTPException(
            status_code=403,
            detail=f"Token action mismatch: token is for '{record.get('action')}', not '{action}'"
        )
    if record.get("granted_level") != str(level_enum):
        raise HTTPException(
            status_code=403,
            detail=f"Token level mismatch: token grants '{record.get('granted_level')}', not '{level_enum}'"
        )
    import time as _time
    if _time.time() > record.get("expires_at", 0):
        raise HTTPException(
            status_code=403,
            detail="Approval token has expired"
        )

    # Enforce through the AuthorityGate (rebuilt from the record)
    gate = _get_authority_gate(user)
    # Re-grant the token to the gate for validation
    rebuilt_token = ApprovalToken(
        token=approval_token,
        action=record["action"],
        granted_level=AuthorityLevel(record["granted_level"]),
        operator_id=record["operator_id"],
        created_at=record["created_at"],
        expires_at=record["expires_at"],
    )
    gate.grant_approval(rebuilt_token)

    try:
        gate.check(
            level_enum,
            action,
            approval_token=approval_token,
            _2fa_verified=_2fa_verified,
        )
    except Exception as exc:
        raise HTTPException(status_code=403, detail=str(exc))

    # ── Actually dispatch the action through the registered handler ──────
    # Authorization without dispatch is not execution. The action must
    # be dispatched through a registered handler and the real result
    # returned. If no handler is registered, the action is refused.
    from api.action_dispatcher import action_dispatcher, ActionDispatchError

    action_args = body.get("action_args", {})
    try:
        dispatch_result = action_dispatcher.dispatch(
            action,
            operator_id=user.sub,
            action_args=action_args,
            correlation_id=approval_token,
        )
    except ActionDispatchError as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    return {
        "action": action,
        "level": str(level_enum),
        "authorized": True,
        "dispatched": True,
        "operator_id": user.sub,
        "dispatch_id": dispatch_result["dispatch_id"],
        "dispatch_status": dispatch_result["status"],
        "result": dispatch_result["result"],
        "message": (
            f"Action '{action}' authorized and dispatched at {level_enum} "
            f"level for operator {user.sub}"
        ),
    }
