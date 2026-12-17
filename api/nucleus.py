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

import contextlib
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from ai.authority.ladder import AuthorityGate, AuthorityLevel, ApprovalToken, issue_approval
from ai.instances.scaler import InstanceScaler
from ai.nucleus.planner import CentralNucleus, classify_complexity, select_agents
from ai.orchestration.dispatcher import EventDispatcher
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
except Exception as _exc:
    logger.warning("nucleus: orchestration pipeline handlers not registered: %s", _exc)

# Durable approval token store: persisted to the ConfigStore (Redis
# primary, DB fallback) so tokens survive application restarts and are
# consistent across workers and containers. Each token is stored as a
# serializable record; gates are rebuilt from the record on retrieval.
#
# Distributed consumption takes the token with `ConfigStore.getdel`, which
# lets the config database decide: the row is deleted and the DELETE's row
# count picks the one caller that gets it. Until 2026-11-24 this was `get()`
# then `delete()`, described here as "the first delete wins", and a second
# worker arriving between the two read the token too. (`ConfigStore` has no
# `acquire_lock`, so the lock branch in `_save_approval_store` does not run.)
import json as _json
import os as _os
import tempfile as _tempfile
import threading as _threading

_APPROVAL_STORE_LOCK_KEY = "nucleus:approval_store:lock"
_APPROVAL_TOKEN_PREFIX = "nucleus:approval:token:"  # noqa: S105 — a key prefix, not a secret
_APPROVAL_STORE_INDEX_KEY = "nucleus:approval_store:index"
_APPROVAL_STORE_MAX = 100

# Local lock for in-process serialization (does NOT replace distributed lock)
_approval_store_lock = _threading.RLock()

# ── ConfigStore-backed distributed store ─────────────────────────────────────
try:
    from core.config_store import config_store as _config_store

    _DISTRIBUTED_STORE = True
except ImportError:
    _DISTRIBUTED_STORE = False
    _config_store = None


def _load_approval_store() -> dict[str, dict]:
    """Load the full approval store from the ConfigStore.

    Uses the distributed store when available. Falls back to the JSON
    file for single-process environments where ConfigStore is not
    configured.
    """
    if _DISTRIBUTED_STORE and _config_store is not None:
        try:
            index_raw = _config_store.get(_APPROVAL_STORE_INDEX_KEY, default=[])
            if isinstance(index_raw, list):
                store: dict[str, dict] = {}
                for token_str in index_raw:
                    record_raw = _config_store.get(f"{_APPROVAL_TOKEN_PREFIX}{token_str}", default=None)
                    if record_raw is not None:
                        store[token_str] = record_raw
                return store
        except Exception as exc:
            logger.warning("approval store: distributed read failed, using the file store: %s", exc)
    # Fallback: JSON file (single-process)
    try:
        with open(
            _os.path.join(
                _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                ".approval_store.json",
            )
        ) as f:
            return _json.load(f)
    except (FileNotFoundError, _json.JSONDecodeError):
        return {}


def _save_approval_store(store: dict[str, dict]) -> bool:
    """Persist the approval store. Returns True only when the write is durable.

    ``ConfigStore.set`` answers a failed database write with ``False``, not an
    exception, and it writes Redis only after the database succeeds. This used to
    ignore that answer, so on a deployment whose config database was unreachable
    every approval was minted, handed to the operator, and never stored: the
    failure surfaced minutes later at execution as "Approval token not found",
    indistinguishable from a forged token. Callers now get the real outcome.

    A refused distributed write returns False rather than falling back to the
    JSON file: the distributed consume path reads the ConfigStore, not the file,
    so a token written only to the file could never be redeemed there either.
    """
    if _DISTRIBUTED_STORE and _config_store is not None:
        lock_acquired = False
        try:
            # Acquire distributed lock for store-wide operations
            lock_acquired = False
            if hasattr(_config_store, "acquire_lock"):
                lock_acquired = _config_store.acquire_lock(_APPROVAL_STORE_LOCK_KEY, ttl=30)
            try:
                ok = True
                for token_str, record in store.items():
                    if _config_store.set(f"{_APPROVAL_TOKEN_PREFIX}{token_str}", record) is False:
                        ok = False
                if _config_store.set(_APPROVAL_STORE_INDEX_KEY, list(store.keys())) is False:
                    ok = False
            finally:
                if lock_acquired and hasattr(_config_store, "release_lock"):
                    _config_store.release_lock(_APPROVAL_STORE_LOCK_KEY)
            if not ok:
                logger.error(
                    "approval store: ConfigStore refused the write; %d token(s) are not durable",
                    len(store),
                )
            return ok
        except Exception as exc:
            # A configured distributed store is authoritative. Falling back to a local file
            # can report success for a token that other workers cannot redeem.
            logger.error("approval store: distributed write failed; refusing token issuance: %s", exc)
            return False
    return _save_approval_file(store)


def _save_approval_file(store: dict[str, dict]) -> bool:
    """Single-process fallback: the JSON file, replaced atomically."""
    dir_name = _os.path.dirname(_os.path.abspath(__file__))
    fd, tmp_path = _tempfile.mkstemp(dir=dir_name, suffix=".tmp")
    try:
        with _os.fdopen(fd, "w") as f:
            _json.dump(store, f)
        _os.replace(
            tmp_path,
            _os.path.join(
                _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                ".approval_store.json",
            ),
        )
    except Exception as exc:
        with contextlib.suppress(OSError):
            _os.unlink(tmp_path)
        logger.error("approval store: file write failed; the approval is not durable: %s", exc)
        return False
    return True


def _store_approval(user: TokenPayload, token: ApprovalToken) -> bool:
    """Store one approval token. Returns True only when it was durably written.

    On the distributed store this writes the new token's own key and the index,
    and deletes the key of any token it evicts. It never writes another token's
    record back. It used to load every token and save every one, so a worker that
    loaded its snapshot before another worker spent token T wrote T back
    afterwards, and T could authorise a second execution.

    The index is still a read-modify-write: two concurrent issuances can lose one
    entry from the *index*. That costs eviction accounting, not redemption, because
    consumption reads the token's own key.
    """
    record = {
        "action": token.action,
        "granted_level": str(token.granted_level),
        "operator_id": token.operator_id,
        "created_at": token.created_at,
        "expires_at": token.expires_at,
    }
    with _approval_store_lock:
        if _DISTRIBUTED_STORE and _config_store is not None:
            try:
                return _store_one_distributed(token.token, record)
            except Exception as exc:
                logger.error("approval store: distributed issue failed; refusing token issuance: %s", exc)
                return False
        store = _load_approval_store()
        if len(store) >= _APPROVAL_STORE_MAX:
            # Evict oldest token (by created_at)
            oldest_key = min(store, key=lambda k: store[k].get("created_at", 0))
            del store[oldest_key]
        store[token.token] = record
        return _save_approval_file(store)


def _store_one_distributed(token_str: str, record: dict) -> bool:
    if _config_store.set(f"{_APPROVAL_TOKEN_PREFIX}{token_str}", record) is False:
        logger.error("approval store: ConfigStore refused token %s; it is not durable", token_str[:8])
        return False
    index_raw = _config_store.get(_APPROVAL_STORE_INDEX_KEY, default=[])
    index = [t for t in index_raw if t != token_str] if isinstance(index_raw, list) else []
    live: list[tuple[float, str]] = []
    for existing in index:
        rec = _config_store.get(f"{_APPROVAL_TOKEN_PREFIX}{existing}", default=None)
        if isinstance(rec, dict):
            live.append((float(rec.get("created_at", 0) or 0), existing))
    # Keep room for the new token; evict oldest first and delete their keys, so an
    # evicted token cannot be redeemed after it has left the index.
    live.sort()
    while len(live) >= _APPROVAL_STORE_MAX:
        _created, evicted = live.pop(0)
        _config_store.delete(f"{_APPROVAL_TOKEN_PREFIX}{evicted}")
    new_index = [t for _c, t in live] + [token_str]
    if _config_store.set(_APPROVAL_STORE_INDEX_KEY, new_index) is False:
        logger.error("approval store: ConfigStore refused the index write for token %s", token_str[:8])
        return False
    return True


def _take_token_record(key: str) -> Any:
    """Take a token's record so no other caller can, or refuse.

    Uses ``ConfigStore.getdel``: the config database deletes the row and only the
    caller whose DELETE removed it gets the record. When the store cannot take
    atomically (no ``getdel``, no database answering, or an error), this returns
    None and logs at ERROR. The token is then not spent and stays valid for a retry.
    It does not fall back to ``get()`` + ``delete()``: ``get`` reads the Redis cache
    first, and with the database down ``delete`` removes only the cache copy, so
    the row would survive and the same token could authorise a second execution
    once the database returned.
    """
    getdel = getattr(_config_store, "getdel", None)
    if not callable(getdel):
        logger.error("approval store: the store cannot take a token atomically; refusing %s", key[-8:])
        return None
    try:
        handled, value = getdel(key)
    except Exception as exc:
        logger.error("approval store: getdel failed for %s; refusing: %s", key[-8:], exc)
        return None
    if handled is not True:
        logger.error(
            "approval store: no database answered the take for %s; refusing (the token is not spent)",
            key[-8:],
        )
        return None
    return value


def _consume_approval(token_str: str, user: TokenPayload) -> dict | None:
    """Retrieve an approval token and retire it, so it authorises one execution.

    With the distributed ConfigStore the token is taken with ``getdel``
    (`_take_token_record`): the config database deletes the row and only the
    caller whose DELETE removed it gets the record, so two workers presenting the
    same token cannot both succeed. If the database cannot decide, the token is
    refused, not spent. This used to read with ``get()`` and remove
    with ``delete()`` while claiming the same guarantee; a second worker between
    the two read the token as well.

    What that does *not* cover is a deployment whose database offers no row lock
    and no ``RETURNING`` (an exotic dialect, or a store that cannot be reached at
    all): there the read and the delete are two statements, protected only within
    this process. That used to be the normal path, and the code described it as
    "the first delete wins, the second finds nothing" — a two-thread probe handed
    the record to 2 of 2 workers. The honest response to a store that cannot do
    this is a deployment error surfaced at readiness, not a lock here pretending;
    `_read_and_retire` logs when it falls back.

    A token presented by a different operator is retired all the same, and None
    is returned: it is destroyed rather than left live to be guessed at.

    Returns the token record or None if not found or owned by a
    different operator.
    """
    # ── Distributed path: take the token via ConfigStore.getdel ───────────
    if _DISTRIBUTED_STORE and _config_store is not None:
        try:
            key = f"{_APPROVAL_TOKEN_PREFIX}{token_str}"
            record = _take_token_record(key)
            if record is not None:
                # Remove from index
                index_raw = _config_store.get(_APPROVAL_STORE_INDEX_KEY, default=[])
                if isinstance(index_raw, list) and token_str in index_raw:
                    index_raw.remove(token_str)
                    _config_store.set(_APPROVAL_STORE_INDEX_KEY, index_raw)
            if not isinstance(record, dict):
                return None
            if record.get("operator_id") != user.sub:
                # The token was already retired above. That is deliberate and
                # worth stating: a token presented by the wrong operator is
                # destroyed rather than left live for someone to keep guessing
                # at, so this path costs the legitimate holder their approval and
                # forces a fresh one. Fail-closed, loudly enough to be noticed.
                logger.error(
                    "approval token %s was bound to %s, not %s; it has been retired",
                    token_str[:8],
                    record.get("operator_id"),
                    user.sub,
                )
                return None
            return record
        except Exception as exc:
            # The configured distributed store is authoritative. Falling back to
            # a local file could redeem a stale copy or make the same approval
            # usable after the database recovers.
            logger.error("approval store: distributed consume failed; refusing token: %s", exc)
            return None

    # ── Single-process fallback: JSON file, serialized and durable-first ────
    with _approval_store_lock:
        store = _load_approval_store()
        record = store.get(token_str)
        if record is None:
            return None
        del store[token_str]
        if not _save_approval_store(store):
            logger.error("approval store: could not retire token %s; refusing execution", token_str[:8])
            return None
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
        "stats": _operator_stats(user),
    }


def _operator_stats(user: TokenPayload) -> dict[str, Any]:
    """Workspace statistics for this operator only (never the global store stats)."""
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


@router.get("/workspace/stats")
async def workspace_stats(
    user: TokenPayload = Depends(_superadmin),
) -> dict[str, Any]:
    """Return workspace statistics scoped to the authenticated operator.

    Returns only this operator's entries and counts — never global
    statistics that could leak another operator's activity.
    """
    return _operator_stats(user)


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

    An entry may be marked verified ONLY by an independent reviewer (a caller
    other than the entry's author), and only when the EvidenceVerifier's final
    status is PASSED or WARNING. The author is refused 403, WARNING included.

    Until 2026-11-24 this called ``_verifier.check_entry``, a method
    ``EvidenceVerifier`` does not have, so every request for an existing
    entry answered 500 and no entry could ever be marked verified.
    """
    verified = bool(body.get("verified", True))
    if not verified:
        # Withdrawing a verification lowers trust; the entry's own operator may do it.
        own = [e for e in _workspace.read(operator_id=user.sub, limit=10000) if e.entry_id == entry_id]
        if not own:
            raise HTTPException(status_code=404, detail="Entry not found for this operator")
        if not _workspace.mark_verified(entry_id, False):
            raise HTTPException(status_code=404, detail="Entry not found")
        return {"entry_id": entry_id, "verified": False, "checker_status": "skipped"}

    # Marking verified needs an independent review: a reviewer other than the entry's
    # author (same rule as approver != proposer elsewhere). The reviewer therefore looks
    # the entry up by id across operators; only the verdict is returned, never the text.
    entry = next((e for e in _workspace.read(limit=10**6) if e.entry_id == entry_id), None)
    if entry is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    if entry.evidence.operator_id == user.sub:
        raise HTTPException(
            status_code=403,
            detail="Cannot mark verified: an entry needs an independent review by someone other than its author",
        )
    # The reviewer's own confirmation (this call, by a different operator) is the
    # independent review; the checker, sources and calculations still all apply.
    reviewed = EvidenceVerifier(workspace=_workspace, reviewer=lambda _f: {"verdict": "confirm"})
    result = reviewed.verify_entry(entry)
    if result.final_status.value not in ("passed", "warning"):
        raise HTTPException(
            status_code=422,
            detail=(
                f"Cannot mark verified: checker returned {result.final_status.value}. "
                f"Issues: {', '.join(result.final_issues)}"
            ),
        )
    if not _workspace.mark_verified(entry_id, True):
        raise HTTPException(status_code=404, detail="Entry not found")
    return {
        "entry_id": entry_id,
        "verified": True,
        "checker_status": result.final_status.value,
        "reviewer": user.sub,
    }


# ── Verification ─────────────────────────────────────────────────────────────


@router.get("/verification")
async def verification_check(
    task_id: str | None = Query(None),
    user: TokenPayload = Depends(_superadmin),
) -> dict[str, Any]:
    """Run a verification pass over workspace entries for the
    authenticated operator's workspace.

    ``EvidenceVerifier.verify_all`` returns the report as a dict. This used to call
    ``_verifier.verify``, which does not exist, so the route answered 500 every time.
    """
    entries = _workspace.read(task_id=task_id, operator_id=user.sub, limit=100)
    return _verifier.verify_all(entries=entries)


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
        raise HTTPException(status_code=400, detail=f"Unknown level: {level}") from None
    # operator_id is ALWAYS the authenticated user
    token = issue_approval(action, level_enum, user.sub)
    # Store in the durable store so the token survives across requests
    if not _store_approval(user, token):
        # A token nobody can redeem would fail later, at execution, where it reads
        # as a forged token. Nothing was authorised, so say so now.
        raise HTTPException(
            status_code=503,
            detail=(
                "Approval store unavailable: this approval was not recorded and cannot be "
                "redeemed. Retry; while this persists, no execution is authorised."
            ),
        )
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
        raise HTTPException(status_code=400, detail=f"Unknown level: {level}") from None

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
            status_code=403, detail=f"Token action mismatch: token is for '{record.get('action')}', not '{action}'"
        )
    if record.get("granted_level") != str(level_enum):
        raise HTTPException(
            status_code=403,
            detail=f"Token level mismatch: token grants '{record.get('granted_level')}', not '{level_enum}'",
        )
    import time as _time

    if _time.time() > record.get("expires_at", 0):
        raise HTTPException(status_code=403, detail="Approval token has expired")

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
        raise HTTPException(status_code=403, detail=str(exc)) from exc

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
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {
        "action": action,
        "level": str(level_enum),
        "authorized": True,
        "dispatched": True,
        "operator_id": user.sub,
        "dispatch_id": dispatch_result["dispatch_id"],
        "dispatch_status": dispatch_result["status"],
        "result": dispatch_result["result"],
        "message": (f"Action '{action}' authorized and dispatched at {level_enum} level for operator {user.sub}"),
    }
