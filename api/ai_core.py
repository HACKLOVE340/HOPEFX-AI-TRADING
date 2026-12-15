# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Read surface for the AI Core page (plan Task 13, item 18).

Every panel on that page reads one of these endpoints. That is the whole point:
the page the audit replaced rendered its state from constants, so a control
plane that had degraded looked identical to one that had not. Nothing here
computes a status from a literal — each field is read from the module that owns
it at the moment of the request.

Three rules shape the whole module:

* **Read-only.** Nothing here mutates. Every consequential action already lives
  in `api/safe_agent_platform.py` behind the Part 1B matrix and 2FA; a
  reporting surface that could also act would be a second, weaker door to the
  same room.
* **Admin is gated below superadmin.** `require_role` is a minimum-rank check,
  so an "admin" gate admits superadmins too — the reverse must not hold. An
  admin sees their own spend and their own call history; the per-operator
  breakdown and the platform total are superadmin-only, because knowing who is
  spending what is reconnaissance for the overtake case D7 closed.
* **No prompt and no credential ever leaves.** Call records carry the SHA-256
  the gateway's audit already keeps, never the text. Provider reachability is a
  boolean; the key that makes it true is never read into a response.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ai.gateway.discovery import VendorModels

import logging
import math
import time

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from ai.cache.store import shared_cache
from ai.evals import schedule as eval_schedule
from ai.evals import store as eval_store
from ai.gateway import audit, budget, providers
from ai.gateway.chain import DEFAULT_CHAINS, LOCAL_PROVIDER, resolve_chain, resolve_embedding_model
from ai.policy import roles as policy
from api.auth import TokenPayload, require_role

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ai-core", tags=["AI Core"])

#: The page starts at admin. Below that the AI control plane is not visible at
#: all — there is nothing on it a trader has a reason to read.
#: Owner decision 2026-10-20: AI Core and the AI Hub are one surface, Super Admin only.
#: Recorded in docs/ai/AI_HUB_DECISIONS.md. This widens the earlier D5 split on purpose.
_VIEWER_ROLE = "superadmin"

#: How many call records a single request may return. The audit ring holds 500;
#: returning all of them on every page render is a payload nobody reads.
_DEFAULT_CALL_LIMIT = 50
_MAX_CALL_LIMIT = 200


def _viewer(user: TokenPayload = Depends(require_role(_VIEWER_ROLE))) -> TokenPayload:
    return user


#: The AI Hub is Super Admin only (owner decision, 2026-10-18; docs/ai/AI_HUB_DECISIONS.md D5).
_HUB_ROLE = "superadmin"


def _hub_operator(user: TokenPayload = Depends(require_role(_HUB_ROLE))) -> TokenPayload:
    """Refuse everyone who is not the Super Admin, on the server.

    `require_role` is rank-based and Super Admin is the top rank, so it admits
    only that role. The exact-match check is a second line: it is what keeps a
    future role inserted between admin and superadmin from inheriting the Hub
    by rank alone. The UI hiding the Hub is never the control.
    """
    if user.role != _HUB_ROLE:
        raise HTTPException(status_code=403, detail="The AI Hub is available to the Super Admin only.")
    return user


def _is_superadmin(user: TokenPayload) -> bool:
    """Exact match, not rank.

    Everything superadmin-only in this module is a widening of scope — another
    operator's spend, the platform total, every operator's call history — so it
    is granted to the role that owns it and to nothing that merely outranks
    admin. A rank comparison here would re-open D7 the moment a role is added
    between the two.
    """
    return user.role == "superadmin"


def _capability_rows(role: str) -> list[dict[str, Any]]:
    """The Part 1B matrix, resolved for one role.

    The UI gates its controls on `permitted`. A button the server would refuse
    is a decorative control — the D6 defect — so the page is told what this
    caller may actually do rather than guessing from the role name.
    """
    rank = {"starter": 0, "user": 1, "trader": 2, "admin": 3, "superadmin": 4}
    caller = rank.get(role, -1)
    rows: list[dict[str, Any]] = []
    for name, capability in sorted(policy.CAPABILITIES.items()):
        admitted = policy.ROLES_ADMITTED.get(capability.tier, frozenset())
        rows.append(
            {
                "name": name,
                "tier": capability.tier,
                "min_role": capability.min_role,
                "requires_2fa": capability.requires_2fa,
                "quorum_needs_superadmin": capability.quorum_needs_superadmin,
                # Both conditions, because they are not the same question:
                # rank is what `require_role` enforces, and `ROLES_ADMITTED` is
                # the exact set the tier is meant to admit.
                "permitted": caller >= rank.get(capability.min_role, 99) and role in admitted,
            }
        )
    return rows


def _chain_rows() -> list[dict[str, Any]]:
    reachable = providers.reachability()
    rows: list[dict[str, Any]] = []
    for role in DEFAULT_CHAINS:
        legs = [
            {
                "position": index,
                "provider": leg.provider,
                "model": leg.model,
                "reachable": reachable.get(leg.provider, False),
                "local": leg.provider == LOCAL_PROVIDER,
            }
            for index, leg in enumerate(resolve_chain(role))
        ]
        usable = [leg for leg in legs if leg["reachable"]]
        rows.append(
            {
                "role": role,
                "legs": legs,
                # A chain whose later legs have no credentials has a fallback on
                # paper and one leg in practice. Reported as its own field so
                # the page can say so instead of showing three rows and implying
                # three attempts.
                "usable_legs": len(usable),
                "fallback_available": len(usable) > 1,
                "primary_reachable": bool(legs) and legs[0]["reachable"],
            }
        )
    return rows


@router.get("/capabilities")
async def ai_core_capabilities(user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """What this caller may do, as the server would decide it."""
    return {
        "role": user.role,
        "is_superadmin": _is_superadmin(user),
        "capabilities": _capability_rows(user.role),
        "tiers": {tier: sorted(admitted) for tier, admitted in policy.ROLES_ADMITTED.items()},
        "quorum_needs_superadmin_kinds": sorted(policy.QUORUM_NEEDS_SUPERADMIN_KINDS),
    }


def _local_runtime_status() -> dict[str, Any]:
    """What the on-hardware runtime reported, or why there is nothing to report.

    Deliberately reads the recorded status rather than probing: this is a
    page-load endpoint, and a live probe would put a network timeout in front of
    every render of the AI Core page.
    """
    try:
        from ai.local_model import autostart_enabled, get_local_model_runtime

        status = get_local_model_runtime().status()
        return {"autostart_enabled": autostart_enabled(), **status.as_dict()}
    except Exception as exc:  # reporting must never take the page down
        logger.warning("ai_core: local runtime status unavailable (%s)", exc)
        return {"autostart_enabled": False, "started": False, "refusal": "status_unavailable"}


@router.get("/chain")
async def ai_core_chain(_: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """The resolved chain per role, and which legs this deployment can reach."""
    embedding = resolve_embedding_model()
    rows = _chain_rows()
    routed_local = any(leg["local"] for row in rows for leg in row["legs"])
    return {
        "roles": rows,
        "providers": providers.reachability(),
        "embedding": {"provider": embedding.provider, "model": embedding.model} if embedding else None,
        "local_provider": LOCAL_PROVIDER,
        # Optional by design and never a primary: capability drops sharply, and
        # the page has to say so rather than presenting it as an equal choice.
        "local_inference_enabled": providers.local_inference_enabled(),
        # Three separate facts, deliberately not collapsed into one flag:
        # whether a credential exists (above), whether a resolved chain actually
        # routes to it, and whether the privacy mode has made it the only leg.
        # An operator who sees "local: enabled" cannot tell from that alone
        # whether prompts are still leaving the building.
        "local_in_chain": routed_local,
        "local_only": routed_local and all(all(leg["local"] for leg in row["legs"]) for row in rows),
        # A FOURTH fact, and the one the other three cannot supply:
        # `local_inference_enabled` above is true because OLLAMA_BASE_URL is
        # SET, which is not evidence that anything is listening on the other end
        # of it. This is what the runtime actually measured at startup, so an
        # operator can tell "configured" from "running" -- the difference
        # between a leg that is offered and a leg that can answer.
        "local_runtime": _local_runtime_status(),
    }


@router.get("/budget")
async def ai_core_budget(user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """Spend against the ceilings. Scope depends on the caller's role."""
    per_operator, global_ceiling = budget.limits()
    own = budget.spent(user.sub)
    body: dict[str, Any] = {
        "scope": "platform" if _is_superadmin(user) else "self",
        "operator": user.sub,
        "spent_usd": round(own, 6),
        "per_operator_ceiling_usd": per_operator,
        "headroom_usd": round(max(0.0, per_operator - own), 6),
    }
    if not _is_superadmin(user):
        return body
    body["operators"] = {operator: round(spent, 6) for operator, spent in budget._spend.items()}
    body["global_spent_usd"] = round(budget.total_spent(), 6)
    body["global_ceiling_usd"] = global_ceiling
    body["global_headroom_usd"] = round(max(0.0, global_ceiling - budget.total_spent()), 6)
    return body


# ── §5: what the Core knows about itself ──────────────────────────────────────
#
# Both GET. This router is asserted read-only by
# `test_the_page_reads_no_endpoint_that_can_mutate`, and recording a prediction
# or noting a task is a write that belongs on its own surface — the mistake this
# module already made once with the §19 notification settings.


@router.get("/self/context")
async def ai_core_conversation_context(user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """What is running for the caller, and what recently finished (§5).

    Scoped to the token's operator, never to a query parameter: one operator's
    work is not context for another's conversation.
    """
    from ai.core import context

    return {
        "operator": user.sub,
        "active": context.active(user.sub),
        "description": context.describe(user.sub),
    }


@router.get("/self/calibration")
async def ai_core_calibration(user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """How the stated confidences have actually held up (§5).

    An agent with too few resolved predictions is reported as unchecked rather
    than as accurate — a confidence nobody has verified is the author's
    judgement, and presenting it as a measured frequency is the fake-precision
    failure §22 exists to stop.
    """
    from ai.core import calibration

    records = calibration.summary()
    return {
        "operator": user.sub,
        "minimum_sample": calibration.MIN_SAMPLE,
        "tolerance": calibration.TOLERANCE,
        "agents": records,
        "storage": calibration.storage_status(),
        "note": (
            "Calibration annotates a stated confidence; it never rewrites one. "
            f"An agent needs {calibration.MIN_SAMPLE} resolved predictions in a "
            "confidence band before any rate is reported for it."
        ),
    }


@router.get("/self/depths")
async def ai_core_depths(_: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """The explanation registers, and the rule they all obey (§5)."""
    from ai.core import DEPTHS

    return {
        "depths": list(DEPTHS),
        "invariant": (
            "Every number, the counter-thesis, and what would change the conclusion "
            "survive every depth. A shorter version missing one of those is a "
            "different argument, not a simpler one."
        ),
    }


@router.get("/calls")
async def ai_core_calls(
    user: TokenPayload = Depends(_viewer),
    limit: int = Query(_DEFAULT_CALL_LIMIT, ge=1, le=_MAX_CALL_LIMIT),
) -> dict[str, Any]:
    """Recent model calls, newest first. Prompts are digests, never text."""
    records = audit.records()
    if not _is_superadmin(user):
        records = [record for record in records if record.get("operator") == user.sub]
    recent = list(reversed(records))[:limit]
    return {
        "scope": "platform" if _is_superadmin(user) else "self",
        "calls": recent,
        "returned": len(recent),
        "total_visible": len(records),
        # Stated rather than implied: someone reading this page needs to know
        # the window is bounded before concluding a call never happened.
        "retention": "in-memory ring, newest 500 calls",
    }


@router.get("/cache")
async def ai_core_cache(_: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """The response cache, or an honest zero when no deployment installed one."""
    cache = shared_cache()
    if cache is None:
        return {
            "enabled": False,
            "entries": 0,
            "hits": 0,
            "misses": 0,
            "hit_rate": 0.0,
            "detail": "no shared response cache is installed; every call reaches a provider",
        }
    stats = cache.stats()
    return {"enabled": True, **stats}


@router.get("/evals")
async def ai_core_evals(_: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """The latest eval report and what the promotion gate would do with it.

    "No report" is a state the page must show. The gate refuses on None — fail
    closed — and a UI that rendered that as a blank panel would hide the reason
    a promotion is being refused.
    """
    from api.safe_agent_platform import _eval_gate_allows, get_eval_report

    # The accessor the GATE uses, not the private module global. Reading
    # `_EVAL_REPORT` directly meant the page said "no report" while the gate
    # promoted happily from a report another worker had filed in Redis — the
    # page and the gate disagreeing about the same decision.
    report = get_eval_report()
    allowed, detail = _eval_gate_allows("canary")
    summary = None
    if report is not None:
        summary = {
            "score": getattr(report, "score", None),
            "total": getattr(report, "total", None),
            "passed": getattr(report, "passed", None),
            "failed_case_ids": list(getattr(report, "failed_case_ids", ()) or ()),
            "ran_at": getattr(report, "ran_at", None),
        }
    return {
        "report": summary,
        "promotion_allowed": allowed,
        "promotion_detail": detail,
        "gate_target": "canary",
    }


_DISCOVERY_TTL_S = 60.0
_discovery_cache: dict[str, tuple[float, VendorModels]] = {}


def _discover(provider: str | None = None) -> dict[str, Any]:
    """Ask the vendors, concurrently, and cache the answer briefly.

    Concurrent because eight vendors at a ten-second timeout is eighty seconds
    served one after another, and a settings page that blocks for eighty seconds
    is a page nobody opens. One slow vendor should cost its own timeout, not
    everyone else's.

    Cached for a minute because this is a page-load endpoint and the answer
    changes when a vendor ships a model, not when an operator refreshes. Without
    it, opening settings sends eight outbound requests every time.
    """
    from concurrent.futures import ThreadPoolExecutor

    from ai.gateway import discovery, vendors

    names = [provider] if provider else [*vendors.OPENAI_COMPATIBLE, discovery.LOCAL_PROVIDER]
    now = time.monotonic()
    fresh = {
        name: cached
        for name in names
        if (entry := _discovery_cache.get(name)) and now - entry[0] < _DISCOVERY_TTL_S
        for cached in (entry[1],)
    }
    stale = [name for name in names if name not in fresh]

    if stale:
        with ThreadPoolExecutor(max_workers=min(8, len(stale))) as pool:
            for name, result in zip(stale, pool.map(discovery.list_models, stale), strict=True):
                fresh[name] = result
                _discovery_cache[name] = (now, result)
    return fresh


def _attach_circuit_state(rows: list[dict[str, Any]]) -> None:
    """Add each vendor's breaker state to its row: closed, open, half_open, or unknown.

    `unknown` means no call has been recorded for that vendor since start-up, so
    the breaker does not exist yet. It is not reported as closed (healthy).
    """
    try:
        from ai.gateway import breakers

        states = breakers.status()
    except Exception:
        states = {}
    for row in rows:
        entry = states.get(str(row.get("provider", "")))
        state = entry.get("state") if isinstance(entry, dict) else None
        row["circuit"] = str(state).lower() if state else "unknown"


@router.get("/models")
async def ai_core_models(
    provider: str | None = Query(default=None, description="Ask one vendor instead of all"),
    _: TokenPayload = Depends(_viewer),
) -> dict[str, Any]:
    """Which models each vendor currently serves.

    The model chain editor offers what exists rather than what was committed
    months ago: a vendor shipping a model used to mean a code change, and a
    vendor retiring one meant a chain leg that failed at call time.

    `configured` is a boolean. The credential that makes a vendor reachable
    never crosses this boundary -- an operator needs to know a key is set, not
    what it is.
    """
    try:
        results = _discover(provider)
    except KeyError:
        # An unknown provider name is a bad request, not an empty vendor list.
        raise HTTPException(status_code=404, detail=f"unknown provider: {provider}") from None

    rows = [row.as_dict() if hasattr(row, "as_dict") else row for _name, row in sorted(results.items())]
    _attach_circuit_state(rows)
    return {
        "providers": rows,
        "configured_count": sum(1 for row in rows if row.get("configured")),
        "total_models": sum(len(row.get("models") or []) for row in rows),
    }


#: The council reads a few local probes; cache one result briefly so a page
#: refresh does not re-run them. Unmeasured readings are cached as unmeasured.
_COUNCIL_TTL_S = 60.0
_council_cache: dict[str, Any] = {"at": 0.0, "body": None}


#: A JSON-RPC message from an MCP client is small. Refuse anything larger
#: before it is parsed.
_MCP_MAX_BYTES = 64 * 1024


@router.post("/mcp")
async def ai_core_mcp(request: Request, user: TokenPayload = Depends(_viewer)) -> Response:
    """Read-only Model Context Protocol endpoint (JSON-RPC 2.0).

    Lists and calls only read-only, approval-free department actions, each
    through the tool bus with the authenticated operator. See
    `ai/tools/mcp_readonly.py` for the scope and the refusals.
    """
    import asyncio
    import json

    from fastapi.responses import JSONResponse

    from ai.tools import mcp_readonly as mcp

    raw = await request.body()
    if len(raw) > _MCP_MAX_BYTES:
        return JSONResponse(mcp._error(None, mcp.ERR_INVALID_REQUEST, "request too large"), status_code=413)
    try:
        message = json.loads(raw)
    except ValueError:
        return JSONResponse(mcp._error(None, mcp.ERR_PARSE, "parse error"), status_code=400)

    def _run() -> dict[str, Any] | None:
        from ai.departments import build_tool_bus, implemented_actions, permission_registry

        tools = mcp.exposed_tools(implemented_actions(), permission_registry())
        bus = build_tool_bus(live_mode=False)
        return mcp.handle_message(message, bus=bus, tools=tools, operator=user.sub)

    reply = await asyncio.to_thread(_run)
    if reply is None:
        return Response(status_code=202)
    return JSONResponse(reply)


@router.get("/council")
async def ai_core_council(_: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """The department council: each read-only reading, and one synthesis over them.

    Every reading is a bus action that ran. An action that could not measure
    is shown as unknown with its reason, never as clear.
    """
    import asyncio
    import time as _time

    now = _time.monotonic()
    if _council_cache["body"] is not None and now - _council_cache["at"] < _COUNCIL_TTL_S:
        return {**_council_cache["body"], "cached": True}
    try:
        from ai.council import build_council
        from ai.departments import build_tool_bus

        body = await asyncio.to_thread(build_council, build_tool_bus(live_mode=False))
    except Exception as exc:  # the page must not go down with the council
        logger.warning("ai_core: council unavailable (%s)", type(exc).__name__)
        return {"subject": "", "readings": [], "counts": {}, "synthesis": None, "error": "council_unavailable"}
    _council_cache.update({"at": now, "body": body})
    return {**body, "cached": False}


@router.get("/departments")
async def ai_core_departments(_: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """The Cluster A department directory, and what is actually wired.

    `implemented` per action is the honest field. A department whose actions are
    declared but unhandled looks identical to a working one in every listing
    that omits it — and the tool bus refuses those with `tool_not_implemented`
    rather than a successful no-op, so the page should say which is which.

    `drawable` is the owner's answer of 2026-11-04 (ADR 0037): only a department
    with a handler for every action it declares is drawn. The full list is still
    served, because a page that showed only nine tiles and no explanation would
    read as a product with nine departments rather than one with nine loops.
    """
    try:
        from ai.departments import PERMISSIONS_VERSION, all_actions, directory, implemented_actions

        rows = directory()
        return {
            "departments": rows,
            "drawable": [row["key"] for row in rows if row.get("state") == "running"],
            "permissions_version": PERMISSIONS_VERSION,
            "actions_declared": len(all_actions()),
            "actions_implemented": len(implemented_actions()),
        }
    except Exception as exc:  # reporting must never take the page down
        logger.warning("ai_core: department directory unavailable (%s)", exc)
        return {
            "departments": [],
            "drawable": [],
            "permissions_version": "",
            "actions_declared": 0,
            "actions_implemented": 0,
            "error": "directory_unavailable",
        }


@router.get("/capabilities/registry")
async def ai_core_capability_registry(_: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """What the AI Hub specification asks for, and how much of it is real.

    §30 requires that a capability which cannot be built immediately still
    exists in the system as a registry entry and roadmap point, "rather than
    being silently omitted". This is where that becomes visible: 200-odd
    capabilities, each traced to the specification section that asks for it.

    **`verified` is reported apart from `live` deliberately.** One is what the
    registry was told; the other is what `verify()` measured by resolving each
    claim's evidence. `scripts/invariant_coverage.py` collapsed that distinction
    (F176) and could not print anything but full coverage while three of the
    components it certified were unprotected. `discrepancies` is the other half
    of the same rule: a claim whose module or symbol has since disappeared is
    reported here, never quietly dropped from the count.
    """
    from ai.hub.capabilities import coverage

    return coverage()


@router.get("/capabilities/readiness")
async def ai_core_capability_readiness(_: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """Per-capability readiness dimensions, without collapsing unknowns into success."""

    from ai.hub.capabilities import readiness_report
    from invariants.ai import verify_capability_readiness_vector

    rows = readiness_report()
    invalid: dict[str, list[str]] = {}
    for capability_id, vector in rows.items():
        violations = verify_capability_readiness_vector(vector)
        if violations:
            invalid[capability_id] = [violation.message for violation in violations]
    measured = sum(1 for vector in rows.values() if vector["production_reachability"] != "unknown")
    return {
        "total": len(rows),
        "production_reachability_measured": measured,
        "production_reachability_unknown": len(rows) - measured,
        "invalid_vectors": invalid,
        "capabilities": rows,
    }


@router.get("/capabilities/app")
async def ai_core_app_surface(_: TokenPayload = Depends(_hub_operator)) -> dict[str, Any]:
    """What the PLATFORM can do, derived from the running route table.

    The AI Hub specification asks (§4, §31) for the application to be a set of
    capabilities the AI can see, rather than the AI being a component that only
    knows the endpoints somebody remembered to wire. Sixty-five routers are
    mounted; a hand-maintained list would be wrong within a day, and wrong in
    the direction nobody notices.

    **Discovery is not capability.** `visible` and `invokable` are reported
    separately and deliberately: knowing that order placement exists must not
    imply the AI can place one. Execution stays behind `ai/tools/bus.py`, and
    every write here is unreachable unless a tool was registered for it.
    """
    from ai.hub.app_surface import describe_app

    surface = describe_app()
    return {
        **surface.summary(),
        **surface.contract(),
    }


@router.get("/summary")
async def ai_core_summary(user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """One request for the page header, so it does not need seven round trips."""
    rows = _chain_rows()
    reasoning = next((row for row in rows if row["role"] == "reasoning"), None)
    reachable = providers.reachability()
    records = audit.records()
    visible = records if _is_superadmin(user) else [r for r in records if r.get("operator") == user.sub]
    unserved = [record for record in visible if record.get("served_by") is None]
    cache = shared_cache()
    return {
        "role": user.role,
        "is_superadmin": _is_superadmin(user),
        "reasoning_primary": (reasoning["legs"][0]["model"] if reasoning and reasoning["legs"] else None),
        "reasoning_primary_reachable": bool(reasoning and reasoning["primary_reachable"]),
        "fallback_available": bool(reasoning and reasoning["fallback_available"]),
        "providers_reachable": sorted(name for name, ok in reachable.items() if ok),
        "providers_unreachable": sorted(name for name, ok in reachable.items() if not ok),
        "local_inference_enabled": providers.local_inference_enabled(),
        "calls_recorded": len(visible),
        # A call no leg served is the failure the gateway exists to make
        # visible. Surfaced in the header because it is the one number that
        # should never be quietly non-zero.
        "calls_unserved": len(unserved),
        "spent_usd": round(budget.spent(user.sub), 6),
        "cache_enabled": cache is not None,
        # Which of the AI's durable stores are actually installed.
        #
        # Every one of these fails in the same silent direction: a per-process
        # spend ceiling still refuses calls, an in-memory audit trail still
        # records them, a per-process eval report still gates promotions. They
        # just do it with a fraction of the state they appear to have, and
        # nothing said so — `budget.store_is_shared`, `audit.durable_sink_installed`
        # and `evals.store.store_is_shared` were each described in
        # `core/startup_factories.py` as what "the health surface reads back",
        # and no health surface read any of them.
        "durability": {
            "budget_shared": budget.store_is_shared(),
            "audit_durable": audit.durable_sink_installed(),
            # Keep the legacy configured-sink boolean for response compatibility;
            # this richer observation distinguishes configured from acknowledged.
            "audit_health": audit.sink_health(),
            # The alarm, not just the reading. `audit_health` is a field a reader
            # has to ask for; `audit_alarm.alerting` is the state a monitor can
            # watch, and it is the answer to the dossier's remainder ("nothing
            # yet alarms on a sink that is installed and failing").
            "audit_alarm": audit.alarm_state(),
            "eval_report_shared": eval_store.store_is_shared(),
            # None means the schedule is off, which is the default and a
            # legitimate choice — every eval case is a paid model call.
            "eval_schedule_hours": (None if (interval := eval_schedule.interval_s()) is None else interval / 3600.0),
        },
    }


def _presence_block(
    *,
    status: str,
    value: Any,
    source: str,
    observed_at: float,
    reason_codes: list[str] | None = None,
    ttl_s: int = 60,
) -> dict[str, Any]:
    """Build one evidence block without turning an absent reading into zero."""
    return {
        "status": status,
        "value": value,
        "source": source,
        "observed_at": observed_at,
        "age_s": 0,
        "ttl_s": ttl_s,
        "freshness": "request-time",
        "reason_codes": reason_codes or [],
    }


def _read_job_pool() -> dict[str, Any]:
    """How many tasks this process is actually running.

    The presence plane's Agents panel had no number to show: the endpoint
    reported how many department actions are DECLARED and IMPLEMENTED, which is
    a fact about the directory, not about work in flight. `ai/telemetry/agents.py`
    already measures the pool from the runner's own snapshot and, crucially,
    reports an absent runner as unmeasured rather than as an idle pool — so this
    reads it through that owner instead of counting something itself.

    Never raises: a plane that cannot read the pool says so.
    """
    try:
        from ai.jobs.runner import get_runner
        from ai.telemetry.agents import agent_health

        pool = agent_health(runner=get_runner()).get("jobs") or {}
        return pool if isinstance(pool, dict) else {}
    except Exception as exc:  # reporting must not take the page down
        return {
            "measured": False,
            "metric": "jobs",
            "reason": f"the job pool could not be read: {type(exc).__name__}",
        }


async def _read_presence_risk(user: TokenPayload) -> tuple[str, dict[str, Any], list[str], str]:
    """Join the existing prop-firm and account risk owners into 0..1 headroom."""
    source = "/api/risk/prop-firm-status + /api/trading/risk"
    try:
        from api.prop_firm import prop_firm_status
        from api.trading import get_risk_alias

        prop = await prop_firm_status(user)
        snapshot = await get_risk_alias(user)
        raw = prop.model_dump() if hasattr(prop, "model_dump") else prop.dict()
        constraints: list[float] = []
        for used_key, limit_key in (("daily_loss_pct", "daily_loss_limit"), ("max_drawdown_pct", "max_drawdown_limit")):
            used = float(raw[used_key])
            limit = float(raw[limit_key])
            if math.isfinite(used) and math.isfinite(limit) and limit > 0:
                constraints.append(used / limit)
        if not constraints:
            raise LookupError("risk limits were returned without measurable thresholds")
        headroom = min(1.0, max(0.0, 1.0 - max(constraints)))
        snapshot_available = bool(snapshot.get("available", False))
        status = "critical" if headroom <= 0 else "degraded" if headroom < 0.25 or not snapshot_available else "healthy"
        reasons = []
        if not snapshot_available:
            reasons.append("risk_account_snapshot_unavailable")
        if headroom < 0.25:
            reasons.append("risk_headroom_low")
        return (
            status,
            {
                "available": bool(snapshot.get("available", False)),
                "headroom": round(headroom, 6),
                "daily_loss_pct": raw["daily_loss_pct"],
                "daily_loss_limit": raw["daily_loss_limit"],
                "max_drawdown_pct": raw["max_drawdown_pct"],
                "max_drawdown_limit": raw["max_drawdown_limit"],
                "open_risk_pct": snapshot.get("open_risk_pct"),
                "risk_score": snapshot.get("risk_score"),
                "kill_switch": snapshot.get("kill_switch"),
            },
            reasons,
            source,
        )
    except Exception as exc:
        logger.info("Presence risk evidence unavailable: %s", type(exc).__name__)
        return "unknown", {"available": None, "headroom": None}, ["risk_snapshot_unavailable"], source


#: The market plane surveys the approved universe, not one ticker. The regime
#: reading already covers eight symbols; a presence panel that names XAUUSD
#: alone is a claim about the platform drawn from a sample of one. Override with
#: `PRESENCE_MARKET_SYMBOLS` where a deployment streams a different set.
_PRESENCE_SYMBOLS_ENV = "PRESENCE_MARKET_SYMBOLS"


def _presence_market_symbols() -> list[str]:
    """The symbols the market plane asks about — approved universe first."""
    import os

    raw = os.getenv(_PRESENCE_SYMBOLS_ENV, "").strip()
    if raw:
        return [s.strip().upper() for s in raw.split(",") if s.strip()]
    try:
        from ml.approved_exports import approved_symbols

        universe = approved_symbols(os.getenv("REGIME_DETECT_TIMEFRAME", "H1"))
    except Exception as exc:  # an unreadable export directory is not a crash
        logger.info("Presence market universe unavailable: %s", type(exc).__name__)
        universe = []
    if universe:
        return universe
    # Nothing approved is on disk. Fall back to what the signal engine streams,
    # which is a fact about the deployment rather than a symbol picked here.
    stream = os.getenv("SIGNAL_ENGINE_SYMBOLS", "XAUUSD")
    return [s.strip().upper() for s in stream.split(",") if s.strip()]


def _read_presence_market() -> tuple[str, dict[str, Any], list[str], str]:
    """Read market freshness across the universe, through the public surface only.

    One quote used to stand for the whole market: the plane asked the data layer
    for XAUUSD and reported the answer as "the market". Every symbol is now asked
    separately, and a partial feed is visible as partial — `live_count` out of
    `universe_size`, with the per-symbol rows behind it.
    """
    source = "/api/data-layer/feed-status"
    requested = _presence_market_symbols()
    try:
        from data_layer.orchestrator import get_display_quote, get_feed_outage_status

        feed = get_feed_outage_status()
        state = str(feed.get("state", "outage"))
        rows: list[dict[str, Any]] = []
        for symbol in requested:
            try:
                quote = get_display_quote(symbol)
            except Exception as exc:  # one symbol's failure is not the market's
                rows.append(
                    {
                        "symbol": symbol,
                        "quoted": False,
                        "live": False,
                        "source": None,
                        "price": None,
                        "error": type(exc).__name__,
                    }
                )
                continue
            rows.append(
                {
                    "symbol": quote.symbol if quote else symbol,
                    "requested": symbol,
                    "quoted": quote is not None,
                    "live": bool(quote and quote.market_live),
                    "source": quote.source if quote else None,
                    "price": getattr(quote, "last", None) if quote else None,
                }
            )
        quoted = [row for row in rows if row["quoted"]]
        live = [row for row in rows if row["live"]]
        value = {
            "available": bool(quoted),
            "market_live": bool(live),
            "freshness": state,
            "age_s": feed.get("age_s"),
            "sources_up": feed.get("sources_up", 0),
            "sources_total": feed.get("sources_total", 0),
            # The MEASURED symbol: the first one the feed actually answered for,
            # or None. It used to default to "XAUUSD" when no quote had arrived —
            # a subscription the plane had never observed, the ticker equivalent
            # of an idle pool reported for an absent runner.
            "symbol": (live[0]["symbol"] if live else quoted[0]["symbol"] if quoted else None),
            "requested_symbols": requested,
            "universe_size": len(requested),
            "quoted_count": len(quoted),
            "live_count": len(live),
            "symbols": rows,
        }
        if state == "healthy" and live:
            if len(live) < len(requested):
                return "degraded", value, ["market_partial_coverage"], source
            return "healthy", value, [], source
        if state == "degraded" or quoted:
            return "degraded", value, ["market_feed_degraded"], source
        return "unavailable", value, ["market_feed_outage"], source
    except Exception as exc:
        logger.info("Presence market evidence unavailable: %s", type(exc).__name__)
        return (
            "unavailable",
            {
                "available": False,
                "freshness": "outage",
                "age_s": None,
                "sources_up": 0,
                "sources_total": 0,
                "symbol": None,
                "requested_symbols": requested,
                "universe_size": len(requested),
                "quoted_count": 0,
                "live_count": 0,
                "symbols": [],
            },
            ["market_snapshot_unavailable"],
            source,
        )


@router.get("/presence")
async def ai_core_presence(user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """One auditable snapshot for the immersive Presence surface."""
    observed_at = time.time()
    reachable = providers.reachability()
    chain = _chain_rows()
    reasoning = next((row for row in chain if row["role"] == "reasoning"), None)
    reachable_count = sum(1 for ok in reachable.values() if ok)
    provider_status = "healthy" if reachable_count > 0 else "unavailable"

    per_operator, global_ceiling = budget.limits()
    spent = budget.spent(user.sub)
    budget_headroom = max(0.0, per_operator - spent)
    budget_status = "exhausted" if budget_headroom <= 0 else "healthy"
    risk_status, risk_value, risk_reasons, risk_source = await _read_presence_risk(user)
    market_status, market_value, market_reasons, market_source = _read_presence_market()

    try:
        from ai.departments import all_actions, implemented_actions

        declared = len(all_actions())
        implemented = len(implemented_actions())
        agent_status = "healthy" if declared > 0 and implemented == declared else "degraded"
        pool = _read_job_pool()
        # `running` is None when the pool was not measured — the same rule as
        # everywhere else on this endpoint: an unobserved pool is not idle.
        running = pool.get("running") if pool.get("measured") is True else None
        agent_value: dict[str, Any] = {
            "actions_declared": declared,
            "actions_implemented": implemented,
            "running": running,
            "job_pool": pool,
        }
        agent_reasons: list[str] = [] if agent_status == "healthy" else ["actions_not_fully_implemented"]
        if running is None:
            agent_reasons.append("job_pool_unmeasured")
    except Exception:
        agent_status = "unavailable"
        agent_value = {"actions_declared": None, "actions_implemented": None}
        agent_reasons = ["department_directory_unavailable"]

    try:
        from ai.agent.presence_brain import PresenceOrchestrator

        orchestrator_value = PresenceOrchestrator().snapshot()
        orch_state = str(orchestrator_value.get("status") or "unregistered")
        orchestrator_status = "healthy" if orch_state == "approved" else "degraded"
        orchestrator_reasons = [] if orch_state == "approved" else [f"presence_orchestrator_{orch_state}"]
    except Exception:
        orchestrator_status = "unavailable"
        orchestrator_value = {"presence_agent_id": "hopefx.presence.orchestrator", "status": "unavailable"}
        orchestrator_reasons = ["presence_orchestrator_unavailable"]

    return {
        "version": 1,
        "generated_at": observed_at,
        "operator": user.sub,
        "presence": _presence_block(
            status="healthy" if reachable_count else "degraded",
            value={
                "providers_reachable": reachable_count,
                "providers_total": len(reachable),
                "reasoning_primary": reasoning["legs"][0]["model"] if reasoning and reasoning["legs"] else None,
            },
            source="/api/ai-core/summary",
            observed_at=observed_at,
            reason_codes=[] if reachable_count else ["no_provider_reachable"],
        ),
        "model_route": _presence_block(
            status=provider_status,
            value={"providers_reachable": sorted(name for name, ok in reachable.items() if ok), "chain": chain},
            source="/api/ai-core/chain",
            observed_at=observed_at,
            reason_codes=[] if reachable_count else ["no_provider_reachable"],
        ),
        "agents": _presence_block(
            status=agent_status,
            value=agent_value,
            source="/api/ai-core/departments",
            observed_at=observed_at,
            reason_codes=agent_reasons,
        ),
        "risk": _presence_block(
            status=risk_status, value=risk_value, source=risk_source, observed_at=observed_at, reason_codes=risk_reasons
        ),
        "market": _presence_block(
            status=market_status,
            value=market_value,
            source=market_source,
            observed_at=observed_at,
            reason_codes=market_reasons,
        ),
        "budget": _presence_block(
            status=budget_status,
            value={
                "spent_usd": round(spent, 6),
                "headroom_usd": round(budget_headroom, 6),
                "ceiling_usd": per_operator,
                "global_ceiling_usd": global_ceiling if _is_superadmin(user) else None,
            },
            source="/api/ai-core/budget",
            observed_at=observed_at,
            reason_codes=["budget_exhausted"] if budget_status == "exhausted" else [],
        ),
        "provider_state": _presence_block(
            status=provider_status,
            value={"reachable": reachable},
            source="ai.gateway.providers.reachability",
            observed_at=observed_at,
            reason_codes=[] if reachable_count else ["all_providers_unreachable"],
        ),
        "approvals": _presence_block(
            status="available",
            value={"capabilities": _capability_rows(user.role), "server_authoritative": True},
            source="/api/ai-core/capabilities",
            observed_at=observed_at,
        ),
        "orchestrator": _presence_block(
            status=orchestrator_status,
            value=orchestrator_value,
            source="/api/ai-core/agents",
            observed_at=observed_at,
            reason_codes=orchestrator_reasons,
        ),
    }


@router.get("/telemetry")
async def ai_core_telemetry(_: TokenPayload = Depends(_hub_operator)) -> dict[str, Any]:
    """§22. What the platform can actually measure about itself, and what it cannot.

    The rule this endpoint exists to hold: **an unmeasured metric is absent,
    never zero.** Every number here is either a real reading or `null` with a
    reason, and `unmeasured` lists the second group separately so a caller does
    not have to infer it from the first.

    That is not a hypothetical discipline. `infrastructure/metrics.py` returns
    early when psutil is unavailable, leaving `system_cpu_percent` unset — and
    an unset `Gauge` reads back 0.0, so the same registry's two readers
    disagree about whether the machine is idle or unknown.

    The `neural_engine` block is bound to real model state: which vendors this
    deployment can reach, which of their breakers are open, whether anything
    has succeeded, and provider-specific speed profiles measured from gateway
    audit records. First-output-chunk and output-rate fields remain absent with
    a reason for buffered calls or when a sample has not been observed; they are
    never inferred from end-to-end latency.
    """
    from ai import telemetry
    from ai.awareness import watchers
    from ai.telemetry import durable
    from ai.tools.bus import get_default_bus

    watcher_stats = watchers.stats()
    snapshot = telemetry.snapshot(
        runner=_job_runner(),
        tool_bus=get_default_bus(),
        watcher_runs=watcher_stats["run_count"],
    )
    snapshot["watchers"] = watcher_stats
    durable.append_snapshot(snapshot, source="ai_core_telemetry_endpoint")
    snapshot["durability"] = durable.health()
    return snapshot


@router.get("/review-status")
async def ai_core_review_status(_: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """What the operator has looked at, and what is worth surfacing.

    §19's missing half. `ai/awareness/watchers.py` already notices things on its
    own and `ai/notify/policy.py` already decides when the AI may interrupt;
    neither could say *"you have not looked at this in a while"* because nothing
    recorded what had been looked at.

    Read the `durable` flag before acting on `due`. From a process-local store
    — no Redis — a surface with no record reads as **"unknown"**, not "never",
    and `due` is empty: a volatile store cannot tell "you have never opened
    this" apart from "I forgot on the last deploy", and asserting the first
    would be the platform saying something false about the person using it.
    """
    from ai.awareness.reviewed import get_tracker

    return get_tracker().report()


def _defensive_status(*, measured: int, unmeasured: int, discrepancies: int) -> str:
    """Collapse evidence counts without turning unknowns into a healthy value."""
    if measured == 0:
        return "unmeasured"
    if unmeasured or discrepancies:
        return "degraded"
    return "measured"


def _drift_reason(status: str, *, reference_samples: int, window_samples: int) -> str:
    """Why a model is in its drift state, in the units the tracker measured.

    The status vocabulary belongs to `ml/drift_detector.py`; this only says what
    would change it. A model with no reference is not "not drifting" — it is
    unmeasured, and 6 of them reported `reference_insufficient` on the first
    honest read of this endpoint.
    """
    if status == "reference_insufficient":
        return (
            f"{reference_samples} measured out-of-sample probabilities against the 100 needed; "
            "no reference means no drift verdict, not a clean one"
        )
    if status == "warming_up":
        return f"{window_samples} live probabilities against the 30 needed for a verdict"
    if status == "evaluation_unavailable":
        return "enough samples, but the distribution test could not be evaluated"
    if status == "stable":
        return "the live window matches the measured reference"
    if status == "drift_detected":
        return "the live window no longer matches the measured reference"
    if status == "not_monitored":
        return "this model has no drift tracker in this process"
    return f"unrecognised drift state {status!r}; treated as unmeasured"


def _model_health() -> dict[str, Any]:
    """Drift and calibration, measured where they are measurable.

    Both are properties of a MODEL, not of a capability row, and the panel used
    to print `unmeasured` next to every capability — 466 identical unknowns,
    which is indistinguishable from a gap and told an operator nothing. The
    measurements exist: `ml/drift_detector.py` tracks every monitored model and
    reports `reference_insufficient` rather than a cheerful green when it has no
    measured out-of-sample reference, and `ai/core/calibration.py` records what
    each agent stated against what happened. This reads both and says which
    model is in which state; the per-capability rows now report `not_applicable`
    and point here.

    Never raises: a reporting surface that fails is worse than one that reports
    the failure.
    """
    drift: dict[str, Any] = {"status": "unmeasured", "reason": "the drift detector has not been read"}
    try:
        from ml.drift_detector import get_drift_detector

        report = get_drift_detector().get_all_drift()
        drift = {
            "status": str(report.get("overall_status") or "unmeasured"),
            "models_monitored": int(report.get("total") or 0),
            "models_measured": int(report.get("models_measured") or 0),
            "models_unmeasured": int(report.get("models_unmeasured") or 0),
            "models_drifted": int(report.get("models_drifted") or 0),
            # "Measured" above means "has a verdict"; these mean "has a
            # reference to compare against". A model waiting for its live
            # window to fill is unmeasured but is NOT missing data, and the
            # panel is wrong if it says so.
            "models_with_reference": int(report.get("models_with_reference") or 0),
            "models_without_reference": int(report.get("models_without_reference") or 0),
            "status_counts": dict(report.get("status_counts") or {}),
            "last_observation_at": report.get("last_observation_at"),
            "last_checked": report.get("last_checked"),
            "models": [
                {
                    "model": row.get("model"),
                    "status": row.get("status"),
                    "reference_samples": int(row.get("n_reference") or 0),
                    "window_samples": int(row.get("n_window") or 0),
                    "reason": _drift_reason(
                        str(row.get("status") or ""),
                        reference_samples=int(row.get("n_reference") or 0),
                        window_samples=int(row.get("n_window") or 0),
                    ),
                }
                for row in (report.get("drift_reports") or [])
            ],
            "reason": (
                "every monitored model reports a drift state of its own; a model with no measured "
                "out-of-sample reference is `reference_insufficient`, never `stable`"
            ),
        }
    except Exception as exc:  # reporting must not take the page down
        drift = {"status": "unmeasured", "reason": f"drift detector unavailable: {type(exc).__name__}"}

    try:
        from ai.core import calibration as agent_calibration

        agents = agent_calibration.summary()
        gaps = agent_calibration.gaps()
        resolved = sum(int(row.get("resolved") or 0) for row in agents.values())
        calibration: dict[str, Any] = {
            "status": "measured" if resolved else "unmeasured",
            "agents": agents,
            "gaps": gaps,
            "resolved_predictions": resolved,
            "reason": (
                f"{resolved} stated predictions have been resolved against outcomes"
                if resolved
                else "no agent has resolved a stated prediction against an outcome yet; a confidence "
                "with nothing scored behind it is not a calibrated one"
            ),
        }
    except Exception as exc:  # reporting must not take the page down
        calibration = {"status": "unmeasured", "reason": f"calibration store unavailable: {type(exc).__name__}"}

    # Two different calibrations, and reporting only one of them is misleading.
    #
    # `calibration` above is AGENT calibration: does an AI agent's stated
    # confidence match what happened? It needs resolved predictions and is
    # legitimately unmeasured until there are some.
    #
    # MODEL calibration is a separate, measured quantity: when the direction
    # model says 70%, does it happen 70% of the time? ml/train_advanced.py
    # computes it on the held-out set and writes calibration_report.json.
    # Showing "calibration: unmeasured" without this one reads as though the
    # models are uncalibrated too, which is a different claim and a false one.
    try:
        from ml.inference_engine import get_inference_engine

        _score = get_inference_engine()._recorded_calibration_score()
        if _score is None:
            model_calibration: dict[str, Any] = {
                "status": "unmeasured",
                "score": None,
                "reason": (
                    "no calibration_report.json was written by training, or the "
                    "held-out set was single-class; an unmeasured calibration is "
                    "not a passing one"
                ),
            }
        else:
            model_calibration = {
                "status": "measured",
                "score": round(float(_score), 4),
                "metric": "1 - ECE on held-out predictions",
                "source": "ml/saved_models/calibration_report.json",
                "reason": (
                    f"expected calibration error is {1.0 - float(_score):.4f} on the "
                    "held-out window; this describes the probability outputs, not "
                    "the agent confidence above"
                ),
            }
    except Exception as exc:  # reporting must not take the page down
        model_calibration = {
            "status": "unmeasured",
            "score": None,
            "reason": f"inference engine unavailable: {type(exc).__name__}",
        }

    return {
        "drift": drift,
        "calibration": calibration,
        "model_calibration": model_calibration,
    }


@router.get("/defensive-intelligence")
async def ai_core_defensive_intelligence(_: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """One live, read-only evidence envelope for the defensive AI workspace.

    This endpoint composes existing owners rather than inventing a second
    detector registry. It deliberately returns unknown where a subsystem has
    not measured a value, and it exposes the refusal boundary without adding a
    tool invocation path.
    """
    from ai import telemetry
    from ai.awareness import watchers
    from ai.hub import capabilities as capability_hub
    from ai.telemetry import durable
    from ai.tools.bus import get_default_bus

    retrieved_at = time.time()
    try:
        watcher_stats = watchers.stats()
        telemetry_snapshot = telemetry.snapshot(
            runner=_job_runner(),
            tool_bus=get_default_bus(),
            watcher_runs=watcher_stats["run_count"],
        )
        telemetry_snapshot["watchers"] = watcher_stats
        durable.append_snapshot(telemetry_snapshot, source="defensive_intelligence_endpoint")
    except Exception as exc:  # reporting must not take the page down
        logger.warning("ai_core: defensive telemetry unavailable (%s)", exc)
        telemetry_snapshot = {"unmeasured": {"telemetry": "snapshot_unavailable"}}

    try:
        readiness = capability_hub.readiness_report()
        coverage = capability_hub.coverage()
    except Exception as exc:  # reporting must not take the page down
        logger.warning("ai_core: defensive capability evidence unavailable (%s)", exc)
        readiness = {}
        coverage = {
            "total": 0,
            "live": 0,
            "staged": 0,
            "planned": 0,
            "verified": 0,
            "checked": 0,
            "discrepancies": [],
            "readiness_measured": 0,
            "readiness_unknown_reachability": 0,
        }

    unmeasured = [
        {"metric": str(metric), "reason": str(reason)}
        for metric, reason in (telemetry_snapshot.get("unmeasured") or {}).items()
    ]
    unmeasured.extend(
        {
            "metric": f"capability:{capability_id}.production_reachability",
            "reason": (
                "consumer evidence is not registered: no production module imports this capability, "
                "so nothing is known about whether it is reached. Register a consumer, or mark the "
                "capability planned — an unknown left unnamed is indistinguishable from a gap."
            ),
        }
        for capability_id, vector in readiness.items()
        if vector.get("production_reachability") == "unknown"
    )

    detectors: list[dict[str, Any]] = []
    for capability_id, vector in sorted(readiness.items()):
        production = vector.get("production_reachability")
        status = (
            "healthy"
            if production == "pass" and vector.get("implementation") == "pass"
            else ("blocked" if vector.get("implementation") == "fail" else "unmeasured")
        )
        detectors.append(
            {
                "id": capability_id,
                "label": capability_id.replace(".", " / "),
                "status": status,
                "quality_gate": vector.get("implementation"),
                # Drift and calibration are model properties, measured once in
                # `models`. Repeating `unmeasured` here, 233 times, made the
                # panel look uniformly broken and said nothing about the row.
                "drift": "not_applicable",
                "calibration": "not_applicable",
                # `served` means measured at runtime. Nothing measures that yet, so it is never
                # True. A static import shows a production module references the capability.
                "served": False,
                "reachability": production,
                "reason": (
                    "no production consumer is registered; reachability is unknown, not failed"
                    if production == "unknown"
                    else "statically referenced by a production module; runtime serving is not measured"
                    if production == "pass"
                    else None
                ),
            }
        )

    measured = sum(1 for row in detectors if row["status"] in {"healthy", "blocked"})
    evidence_status = _defensive_status(
        measured=measured,
        unmeasured=len(unmeasured),
        discrepancies=len(coverage.get("discrepancies") or []),
    )

    return {
        "status": evidence_status,
        "evidence": {
            "source": "ai-core-live-read-surface",
            "observed_at": retrieved_at,
            "retrieved_at": retrieved_at,
            "freshness": "request-time",
            "digest": None,
            "confidence": "measured" if evidence_status == "measured" else "bounded",
            "status": evidence_status,
        },
        "detectors": detectors,
        "models": _model_health(),
        "capabilities": {
            "total": coverage.get("total", 0),
            "live": coverage.get("live", 0),
            "staged": coverage.get("staged", 0),
            "planned": coverage.get("planned", 0),
            "verified": coverage.get("verified", 0),
            "checked": coverage.get("checked", 0),
            "discrepancies": coverage.get("discrepancies", []),
            "readiness_measured": coverage.get("readiness_measured", 0),
            "readiness_unknown_reachability": coverage.get("readiness_unknown_reachability", 0),
        },
        "agent": {
            "scope": "read-only AI Core evidence and review planning",
            "tools": ["inspect_evidence", "correlate_incident", "create_review_task"],
            "external_execution": "refused",
            "human_approval_required": True,
            "max_steps": None,
            "timeout_s": None,
            "limits_status": "unmeasured",
        },
        "decisions": {
            "side_effects": "none",
            "promotion": "separate gated workflow",
            "refusal_boundary": "no external target execution, credential access, or payload generation",
        },
        "unmeasured": unmeasured,
        "proof": {
            "automated": ["capability_registry", "readiness_vectors", "telemetry_snapshot"],
            "static": ["admin_viewer_gate", "read_only_router"],
            "runtime": ["durable_telemetry_store", "watcher_run_counter", "shared_tool_bus_audit"],
            "unverified": [
                "detector usefulness in production traffic",
                "whether a monitored model is drifting: the drift detector reports "
                "`reference_insufficient` until a measured out-of-sample reference exists",
            ],
        },
    }


def _job_runner() -> Any:
    """The live job pool, or None when there is not one to observe.

    None matters: `agents.agent_health` reports an absent runner as unmeasured
    rather than as an idle pool, which is the same rule as every reading here.
    """
    try:
        from ai.jobs.runner import get_runner

        return get_runner()
    except Exception:
        return None


@router.get("/governed-tasks")
async def governed_tasks(limit: int = Query(50, ge=1, le=200), user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """One governed task's evidence: agent, bounds, tools, provenance, outcome.

    This is the surface stage 5 asks for and that the platform did not have.
    Before it, the agentic loop's runs went to `ai.memory.store` (a trace) and
    model calls went to the gateway audit trail (a call record), and nothing
    joined them or exposed either. A chat turn that called no tools produced a
    fluent answer and left evidence indistinguishable from a turn that looked
    things up — because there was no evidence surface at all.

    `outcome` is derived from what the run actually returned, not from its own
    `completed` flag: a run whose tools all came back unavailable is
    `no_evidence`, which is what an operator needs to know.
    """
    from ai.governed_tasks import get_journal

    journal = get_journal()
    entries = journal.recent(limit)
    visible = entries if _is_superadmin(user) else [e for e in entries if e.get("operator") == user.sub]
    return {
        "tasks": visible,
        "count": len(visible),
        "journal": journal.stats(),
    }


@router.get("/governed-tasks/{task_id}")
async def governed_task(task_id: str, user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """One task by id, with its provenance summary."""
    from ai.governed_tasks import get_journal

    entry = get_journal().by_id(task_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"No governed task {task_id} is retained.")
    if not _is_superadmin(user) and entry.get("operator") != user.sub:
        # Another operator's task is not this operator's to read.
        raise HTTPException(status_code=404, detail=f"No governed task {task_id} is retained.")
    return {"task": entry}


@router.get("/agents")
async def governed_agents(user: TokenPayload = Depends(_viewer)) -> dict[str, Any]:
    """The agent inventory: what exists, what is approved, what it may call.

    NIST AI RMF GOVERN 1/2 asks for a live inventory of every agent and the
    authority delegated to it; MAP 2/3 asks for each agent's tools and blast
    radius. The registry enforces all of that at execution time and had no read
    surface, so the only way to answer "which agents may run, and what can they
    call" was to read the source.

    An empty inventory means every named agent is refused — the fail-closed
    default — and this returns it as an empty list rather than as an error.
    """
    from ai.agent.registry import get_agent_registry
    from ai.agent.specs.roster import PRESENCE_ORCHESTRATOR_ID, roster_by_id

    registry = get_agent_registry()
    roster = roster_by_id()
    agents: list[dict[str, Any]] = []
    depts: set[str] = set()
    for spec in registry.list():
        try:
            status = registry.status(spec.agent_id).value
        except Exception:
            status = "unknown"
        entry = roster.get(spec.agent_id)
        if entry is not None:
            depts.add(entry.department)
        agents.append(
            {
                "agent_id": spec.agent_id,
                "version": spec.version,
                "status": status,
                "purpose": spec.purpose,
                "owner": spec.owner,
                "tier": str(getattr(spec.tier, "value", spec.tier)),
                "model_route": spec.model_route,
                "allowed_tools": sorted(spec.allowed_tools),
                "tool_count": len(spec.allowed_tools),
                "max_budget": spec.max_budget,
                "timeout_seconds": spec.timeout_seconds,
                "memory_policy": str(getattr(spec.memory_policy, "value", spec.memory_policy)),
                "stop_condition": spec.stop_condition,
                "department": entry.department if entry is not None else None,
                "role": entry.role if entry is not None else None,
                "wave": entry.wave if entry is not None else None,
                "category": entry.category if entry is not None else None,
                "is_orchestrator": entry.is_orchestrator if entry is not None else False,
            }
        )
    audit = []
    for entry in tuple(registry.audit())[-50:]:
        frm = getattr(entry, "from_status", getattr(entry, "frm", None))
        to = getattr(entry, "to_status", getattr(entry, "to", None))
        audit.append(
            {
                "at": getattr(entry, "at", None),
                "actor": getattr(entry, "actor", None),
                "agent_id": getattr(entry, "agent_id", None),
                "action": getattr(entry, "action", None),
                "from": getattr(frm, "value", frm),
                "to": getattr(to, "value", to),
            }
        )
    return {
        "agents": agents,
        "count": len(agents),
        "approved": sum(1 for a in agents if a["status"] == "approved"),
        "departments_covered": sorted(depts),
        "presence_orchestrator_id": PRESENCE_ORCHESTRATOR_ID,
        "audit": audit,
    }


__all__ = ["router"]
