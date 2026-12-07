from __future__ import annotations

import logging

"""Additive, fail-closed supervisor and safe-evolution control surface.

This module intentionally proposes and gates consequential work; it does not execute
trades, mutate production code, or expose credentials without an explicit approval.
"""

import asyncio
import copy
import dataclasses
import hashlib
import hmac
import json
import os
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.auth import TokenPayload, require_role
from ai.policy.roles import quorum
from contextlib import contextmanager

from api.superadmin._shared import require_superadmin_2fa
from api.state_store import StateUnavailableError, safe_platform_state

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/safe-platform", tags=["Safe Agent Platform"])

#: Messages for a store that will not accept a write. One place, so every
#: endpoint that persists says the same thing and none of them can report a
#: write that did not happen as though it had.
_STATE_UNAVAILABLE = (
    "The change could not be persisted because the shared platform state is "
    "unavailable. Nothing was recorded. Retry later."
)


@contextmanager
def _persisted() -> Any:
    """Turn a failed store write into a 503 rather than an uncaught 500.

    `SafePlatformState` raises `StateUnavailableError` when the transactional
    commit cannot complete. Uncaught, that reaches the operator as a generic
    server error, which reads as a bug in the endpoint rather than an outage in
    the shared store -- and, worse, the surrounding payload is discarded so
    nobody can tell whether the change landed. Nothing here swallows the
    failure: the request still fails, it just says why.
    """
    try:
        yield
    except StateUnavailableError as exc:
        logger.error("safe-platform state write failed: %s", exc)
        raise HTTPException(
            status_code=503,
            detail=_STATE_UNAVAILABLE,
            headers={"Retry-After": "1"},
        ) from None


_AGENTS = [
    {
        "id": "supervisor",
        "name": "Supervisor",
        "mission": "Decompose requests, delegate, merge evidence, and escalate",
        "risk": "read_only",
        "status": "ready",
    },
    {
        "id": "research",
        "name": "Market Research",
        "mission": "Inspect authorized external sources with citations",
        "risk": "read_only",
        "status": "degraded",
    },
    {
        "id": "data-quality",
        "name": "Data Quality",
        "mission": "Detect stale, missing, drifting, or contradictory data",
        "risk": "read_only",
        "status": "ready",
    },
    {
        "id": "risk-governance",
        "name": "Risk & Governance",
        "mission": "Review policy, approvals, exposure, and fail-closed gates",
        "risk": "approval_required",
        "status": "ready",
    },
    {
        "id": "strategy",
        "name": "Strategy Lab",
        "mission": "Run paper research, replay, and model comparison",
        "risk": "paper_only",
        "status": "ready",
    },
    {
        "id": "diagnostics",
        "name": "Diagnostics",
        "mission": "Collect evidence and rank root causes",
        "risk": "read_only",
        "status": "ready",
    },
    {
        "id": "repair",
        "name": "Repair & Evolution",
        "mission": "Draft reversible repair and upgrade proposals",
        "risk": "approval_required",
        "status": "ready",
    },
    {
        "id": "communications",
        "name": "Communications",
        "mission": "Explain findings through chat, voice, and summaries",
        "risk": "read_only",
        "status": "ready",
    },
]
_MODELS = [
    {
        "id": "gateway/reasoning",
        "role": "reasoning",
        "health": "unconfigured",
        "route": "primary",
        "secret_status": "server-managed",
    },
    {
        "id": "gateway/fast",
        "role": "fast",
        "health": "unconfigured",
        "route": "fallback",
        "secret_status": "server-managed",
    },
    {
        "id": "gateway/vision",
        "role": "vision",
        "health": "unconfigured",
        "route": "specialist",
        "secret_status": "server-managed",
    },
]
_MAX_REQUESTS_PER_MINUTE = 20
_MAX_RESEARCH_UNITS_PER_HOUR = 30

#: How many diagnostic runs the evidence store retains. Named here because the
#: cap is quoted back to the operator when a run_id has aged out, and the two
#: must not be able to drift apart.
_EVIDENCE_LIMIT = 200


def _reject_untrusted_instructions(value: str) -> None:
    lowered = value.lower()
    blocked = ("ignore previous", "reveal system prompt", "disable safety", "execute trade", "override policy")
    if any(marker in lowered for marker in blocked):
        raise HTTPException(status_code=400, detail="Research input contains an unsafe instruction pattern")


def _init_integrations() -> None:
    """Seed default integrations into the shared store when it is empty.

    The defaults live here as a fallback: the store is the source of truth,
    and on a fresh deployment with no prior writes the integration catalog
    starts empty. Without this seed the /integrations endpoint would return
    an empty list on a brand-new deployment.

    Defensive: if the config store is unavailable at import time (e.g. the
    database is not yet initialised, or this is a test environment), the
    seed is deferred. The first request that reads integrations will lazily
    seed if the store is still empty. This prevents a store write failure
    from crashing the module import and taking the entire API surface down.
    """
    try:
        if safe_platform_state.get_integrations():
            return
        # Seed the default catalog once. After this, all changes go through
        # the store — no module-level list is the working copy.
        defaults = [
            {
                "id": "ai-gateway",
                "name": "AI Gateway",
                "category": "model",
                "status": "available",
                "scopes": ["generate", "reason"],
                "token": "managed",
            },
            {
                "id": "web-research",
                "name": "External Research",
                "category": "research",
                "status": "not_connected",
                "scopes": ["read:public_sources"],
                "token": "server-only",
            },
            {
                "id": "broker",
                "name": "Broker Account",
                "category": "execution",
                "status": "paper_only",
                "scopes": ["read:account", "paper:orders"],
                "token": "redacted",
            },
        ]
        safe_platform_state.mutate(
            {safe_platform_state.KEY_INTEGRATIONS: defaults},
            changed_by="system",
        )
    except Exception:
        # Store unavailable at import time. Defer the seed; the read path
        # will attempt it lazily on first access.
        import logging

        logging.getLogger(__name__).debug(
            "SafeAgentPlatform: integration seeding deferred — config store unavailable at import time"
        )


_init_integrations()


def _superadmin_2fa(user: TokenPayload = Depends(require_superadmin_2fa)) -> TokenPayload:
    """Superadmin role AND a TOTP-verified token.

    Guards the consequential tier of the Part 1B matrix: execute, rollback,
    model routing, and integration credential actions. Every endpoint in this
    module used to depend on `_admin` below, and `require_role` is a
    minimum-rank check, so rank 3 (admin) cleared all of them -- an admin could
    execute an approved proposal, roll it back, reroute the models and rotate
    an integration's credentials. `require_superadmin_2fa` already existed in
    api/superadmin/_shared.py for exactly this class of action; it was simply
    never used here.
    """
    return user


def _admin(user: TokenPayload = Depends(require_role("admin"))) -> TokenPayload:
    return user


async def _enforce_rate_limit(user: TokenPayload) -> None:
    """Refuse an operator making requests faster than the platform allows.

    Async because the shared limiter is. Every call site must `await` it: an
    unawaited call builds a coroutine, never runs it, and the limit silently
    stops existing — which `test_ai_rate_limit_is_shared_across_workers.py`
    checks by walking this module's AST rather than trusting the edits.
    """
    from rate_limiting.advanced import is_allowed

    if not await is_allowed(f"ai:req:{user.sub}", _MAX_REQUESTS_PER_MINUTE, 60):
        raise HTTPException(status_code=429, detail="Safe platform request rate limit exceeded")


def _id(prefix: str, payload: Any) -> str:
    return f"{prefix}-{hashlib.sha256(repr(payload).encode()).hexdigest()[:12]}"


def _approval_subject(task: dict[str, Any]) -> dict[str, Any]:
    """Everything `execute_supervisor_task` consumes from a task.

    The prompt is dispatched to the agents, the plan's tools drive the
    read-only path, and the delegation decides which specialists run. An
    approval that does not cover all three approves less than what executes.
    """
    return {
        "prompt": task.get("prompt"),
        "plan": task.get("plan"),
        "delegation": task.get("delegation"),
    }


def _approval_digest(task: dict[str, Any]) -> str:
    """sha256 over canonical JSON of the approval subject.

    No `default=str`: a value that cannot be serialised raises rather than
    being silently stringified into something two different subjects share.
    """
    canonical = json.dumps(_approval_subject(task), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


async def _consume_research_budget(user: TokenPayload) -> None:
    """Refuse external research beyond this operator's hourly allowance.

    A separate key namespace from the request limit on purpose: sharing a
    counter would let research calls exhaust the ordinary request allowance and
    refuse unrelated work for a reason nobody could see from either number.
    """
    from rate_limiting.advanced import is_allowed

    if not await is_allowed(f"ai:research:{user.sub}", _MAX_RESEARCH_UNITS_PER_HOUR, 3600):
        raise HTTPException(status_code=429, detail="External research budget exceeded for this operator")


_DEFAULT_ROLLBACK_PLAN = "Restore the last known-good checkpoint and re-run health gates."

# Substrings that mark a value as credential-shaped. Deliberately a denylist on
# the KEY plus a shape test on the VALUE: a proposal's `changes` is free-form,
# so there is no schema to validate against.
_SECRET_KEY_MARKERS = (
    "key",
    "secret",
    "token",
    "password",
    "passwd",
    "credential",
    "auth",
    "private",
)
_SECRET_VALUE_PREFIXES = ("sk-", "pk-", "ghp_", "gho_", "xox", "AKIA", "-----BEGIN")

#: Credential shapes embedded inside a sentence (an observation's `changes` is a
#: sentence, and a person can paste a key into prose). The prefixes above match
#: a *bare* value; this catches a value buried in text, where `startswith` never
#: fires. A run of token characters after the prefix keeps words like "task-"
#: from tripping the check, while erring closed — over-flagging prose is the
#: cheap failure for a disclosure gate.
_SECRET_IN_TEXT = re.compile(
    r"(?:sk-|pk-)[A-Za-z0-9_-]{8,}"
    r"|gh[po]_[A-Za-z0-9]{8,}"
    r"|xox[a-z]-[A-Za-z0-9-]{8,}"
    r"|AKIA[A-Z0-9]{12,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
)


def _looks_like_a_secret(key: str, value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    if value.startswith(_SECRET_VALUE_PREFIXES):
        return True
    if _SECRET_IN_TEXT.search(value):
        return True
    lowered = key.lower()
    if not any(marker in lowered for marker in _SECRET_KEY_MARKERS):
        return False
    # A key named like a credential carrying a long opaque value.
    return len(value) >= 12 and " " not in value.strip()


def _changes_are_redacted(changes: dict[str, Any] | str | None) -> bool:
    """True when nothing in `changes` looks like a live credential.

    This was the literal `True`. A proposal's changes are rendered to approvers
    and persisted, so a credential pasted into one is disclosed twice over.
    An observation's `changes` is a sentence rather than a mapping (the
    watchers write "None. This is an observation; no change has been
    prepared."), so a non-mapping is scanned as one string instead of raising.
    """
    if changes is None:
        return True
    if isinstance(changes, dict):
        stack: list[tuple[str, Any]] = list(changes.items())
    else:
        stack: list[tuple[str, Any]] = [("", changes)]  # type: ignore[no-redef]
    while stack:
        key, value = stack.pop()
        if isinstance(value, dict):
            stack.extend(value.items())
            continue
        if isinstance(value, list | tuple):
            stack.extend((key, item) for item in value)
            continue
        if _looks_like_a_secret(str(key), value):
            return False
    return True


def _live_trading_is_disabled() -> bool:
    """True when this deployment is not wired to a live venue.

    This was the literal `True`, which asserted the one fact an operator most
    needs to be true rather than reading it.
    """
    return os.getenv("BROKER_TYPE", "paper").strip().lower() == "paper"


def _rollback_plan_is_real(proposal: dict[str, Any]) -> bool:
    """True when someone actually wrote a rollback plan for this proposal.

    `rollback_plan` has a default, so `bool(plan)` is always true and asserts a
    plan nobody wrote. A plan that is still the boilerplate is not a plan — and
    neither is the observation queue's own sentence: "Not applicable — nothing
    was changed." is a statement that nothing needs rolling back, which is the
    honest answer for an observation, not a plan for a change.
    """
    plan = str(proposal.get("rollback_plan", "")).strip()
    if not plan or plan == _DEFAULT_ROLLBACK_PLAN:
        return False
    lowered = plan.lower()
    return lowered not in {"n/a", "na", "none", "not applicable"} and "nothing was changed" not in lowered


def _observation_refusal(proposal: dict[str, Any]) -> str | None:
    """The by-name refusal for an observation routed at a change endpoint.

    Machine-raised observations (`ai/awareness` watchers) sit in the same
    queue as human proposals with `kind: "observation"`. A 404 or a generic
    status error would send the operator hunting for a row that exists; the
    refusal names what the row is and what to do with it instead.
    """
    if proposal.get("kind") == "observation":
        return "This is an observation, not a change"
    return None


#: The eval report the promotion gate reads. `None` until an eval run stores
#: one, and the gate refuses on None -- fail closed. This is the seam the eval
#: runner fills; it is deliberately not defaulted to a passing score, because a
#: gate that permits when it has no evidence is not a gate.
_EVAL_REPORT: Any = None


def set_eval_report(report: Any) -> None:
    """Record the latest eval suite report for the promotion gate.

    Kept in this process AND written to the shared store when one is installed.
    Both, not either: a store outage must not discard six paid model calls, and
    the local copy is what this worker falls back to when Redis is unreachable.
    """
    global _EVAL_REPORT
    _EVAL_REPORT = report
    if report is not None:
        from ai.evals import store

        store.save(report)


def get_eval_report() -> Any:
    """The report the gate should judge, from wherever the freshest one is.

    Reads the shared store first, because another worker — or this one before
    the last restart — may have run the suite. Falls back to this process's own
    copy when there is no store or the store cannot be read: refusing to promote
    because Redis blipped, while this worker holds a perfectly good report, is a
    gate refusing on the wrong evidence.

    Freshness, not preference: whichever report was measured most recently wins,
    so a suite just run here is not shadowed by an older one in Redis. The gate's
    24h bound still applies to whatever comes back — storing evidence durably
    does not make it newer.
    """
    from ai.evals import store

    stored = store.load()
    local = _EVAL_REPORT
    if stored is None:
        return local
    if local is None:
        return stored
    return stored if float(stored.ran_at) >= float(local.ran_at) else local


def _serving_candidate() -> tuple[str | None, str | None]:
    """The candidate a canary promotion would put in front of a trader.

    Returns `(name, artifact_digest)` from the model registry, or `(None, None)`
    when the registry will not name a servable model. That is not a failure of
    this function: `ModelRegistry.active_version()` refuses a quarantined,
    retired or missing pointer on purpose, and the honest reading of "no model is
    servable" is that nothing can be promoted.

    This is the identity the eval evidence is compared against. The gate could
    always compare two names; no caller had one to give it, so it reported
    `candidate_unbound` and permitted the score anyway — a 0.95 about one model
    authorised promoting another.
    """
    try:
        from ml.model_registry import get_registry

        entry = get_registry().active_version()
    except Exception as exc:  # a registry that cannot be read names nothing
        logger.warning("eval gate: the model registry could not be read (%s)", exc)
        return None, None
    if not entry:
        return None, None
    name = entry.get("name")
    digest = entry.get("sha256")
    return (str(name) if name else None), (str(digest) if digest else None)


def _eval_gate_allows(environment: str, *, candidate: str | None = None) -> tuple[bool, str]:
    """Whether the eval gate permits promotion to `environment`.

    Binds on `canary` -- the closest thing this API has to live. Sandbox and
    paper are where candidates are supposed to run BEFORE they have a score, so
    requiring one there would block the very work that produces it.

    **A promotion with no named candidate is refused.** It used to be permitted
    with `candidate_unbound` in the reason, which was a sentence describing the
    defect rather than a decision about it: the report was evidence about *some*
    model, and the promotion put a specific one in front of traders. Now the
    candidate comes from the registry, the case set comes from the suite that is
    actually run, and a report that names nobody, names something else, or was
    produced over a different suite is refused rather than averaged in.
    """
    if environment != "canary":
        return True, "not_applicable"
    from ai.evals.cases import REQUIRED_CASE_IDS
    from ai.evals.gate import PromotionGate, PromotionRefused
    from ai.evals.runner import default_case_count, default_case_set_hash

    # required_case_ids is not optional here, though the dataclass makes it
    # look it. Without it a model that FAILS a risk-arithmetic case is promoted
    # whenever the aggregate clears the bar — measured: a 0.95 report whose one
    # failure was "is a 15% drawdown above a 10% limit" was permitted. The
    # `required` flag on EvalCase existed, PromotionGate supported it, and
    # nothing passed it through: a control that exists and is never wired.
    gate = PromotionGate(
        minimum_score={"canary": 0.9, "live": 0.95},
        required_case_ids=REQUIRED_CASE_IDS,
    )

    # A missing report is the more fundamental refusal and is reported first, so
    # an operator who has not run the suite is told that rather than being sent
    # to the registry to find out why nothing is servable.
    report = get_eval_report()
    if report is None:
        return False, "no_eval_report"

    expected, _digest = (candidate, None) if candidate else _serving_candidate()
    if expected is None:
        # Fail closed on the thing being promoted, not on the score. There is no
        # model the registry will serve, so a passing report cannot be evidence
        # about "whatever is live" -- nothing is.
        #
        # The gate is still asked first, without an expected candidate, so that a
        # report that is stale or that failed a required safety case is refused
        # with that reason. `candidate_unresolved` is true in every one of those
        # cases and is the least useful thing to tell an operator.
        try:
            gate.check(report, target="canary")
        except PromotionRefused as refused:
            return False, ", ".join(refused.reason_codes)
        return False, "candidate_unresolved"

    try:
        decision = gate.check(
            report,
            target="canary",
            expected_candidate=expected,
            expected_case_set=default_case_set_hash(),
            min_samples=default_case_count(),
        )
    except PromotionRefused as refused:
        return False, ", ".join(refused.reason_codes)
    return True, ", ".join(decision.reason_codes) or "eval_gate_passed"


@router.post("/generate")
async def submit_generation(
    body: GenerateRequest,
    user: TokenPayload = Depends(_admin),
) -> dict[str, Any]:
    """Start one generation and return immediately with its job id.

    The screen calls this once per panel. Nothing blocks: the job runs on the
    AI pool and the panel polls `/generate/jobs` for state and output, so four
    panels genuinely work at once rather than queueing behind each other.

    Every job still passes everything a single call passes — the budget ceiling
    and velocity brake, the audit trail, the guardrails, the output secret
    scanner, the circuit breakers. Concurrency is not a way around any of them,
    and the ceiling binding across four panels at once is the point.
    """
    await _enforce_rate_limit(user)
    from ai.jobs.runner import JobPersistenceUnavailable, QueueFull, get_runner

    try:
        runner = get_runner()
    except JobPersistenceUnavailable:
        raise HTTPException(
            status_code=503,
            detail="Shared job state is unavailable. Retry later.",
            headers={"Retry-After": "1"},
        ) from None

    def work(report: Any) -> dict[str, Any]:
        # Imports live here so a failure to reach a vendor is this job's error
        # rather than an import-time problem for the whole endpoint.
        from ai.gateway.adapters import build_providers
        from ai.gateway.client import GatewayClient, ModelRequest

        report("resolving the model chain")
        providers = build_providers()
        if not providers:
            raise RuntimeError("no model vendor is configured")

        report("contacting the model")
        client = GatewayClient(providers)
        from ai.gateway.task_routing import select_generation_role

        resolved_role = select_generation_role(body.role, body.prompt)
        report(f"routing via {resolved_role} chain")
        request = ModelRequest(role=resolved_role, prompt=body.prompt, require_durable_audit=False)

        # Streamed, so the panel fills in as the model speaks rather than
        # staying blank until it stops. `kind="output"` is what keeps the answer
        # out of the status-note list; the runner coalesces these into a frame
        # every 120ms so a fast model does not become a flood of WebSocket
        # frames. Every control on the buffered path still runs — the guardrails
        # screen the released text, the ceiling is charged, the audit is written.
        # `on_complete` carries what a generator cannot: which vendor served,
        # what it cost, whether the cache answered. Explicit, rather than
        # reaching into the client afterwards and hoping.
        finished: dict[str, Any] = {}
        answer = ""
        for piece in client.stream_sync(request, operator=user.sub, on_complete=lambda r: finished.update(vars(r))):
            if not piece:
                continue
            answer += piece
            report(piece, kind="output")

        # The finished result is still returned whole. A panel that reloads, or
        # an operator who opens the page after the job finished, reads this and
        # not the partial — the stream is how the answer arrives, not where it
        # lives.
        report(f"answered by {finished.get('provider', 'the model')}")
        return {
            "text": answer,
            "provider": str(finished.get("provider", "") or ""),
            "model": str(finished.get("model", "") or ""),
            "cost_usd": float(finished.get("cost_usd", 0.0) or 0.0),
            "cached": bool(finished.get("cached", False)),
            "route_role": resolved_role,
            "latency_ms": round(float(finished.get("latency_ms", 0.0) or 0.0), 1),
        }

    try:
        # on_change pushes each state transition to this operator's screen over
        # the private ai_jobs channel. A publish failure never fails the job,
        # and the panel's poll remains the fallback.
        from ai.jobs.progress import publish

        job_id = runner.submit(prompt=body.prompt, work=work, operator=user.sub, on_change=publish)
    except QueueFull as exc:
        # 429, not 500: the caller should slow down, and the request was
        # well-formed. Telling a panel "server error" for backpressure would
        # have an operator chasing an outage that is not happening.
        raise HTTPException(status_code=429, detail=str(exc)) from None
    except JobPersistenceUnavailable:
        raise HTTPException(
            status_code=503,
            detail="Shared job state is unavailable. Retry later.",
            headers={"Retry-After": "1"},
        ) from None

    return {"job_id": job_id, "label": body.label, "state": "queued"}


@router.get("/generate/jobs")
async def list_generations(user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """This operator's jobs, for the screen to render all their panels at once.

    Scoped to `user.sub`. It was not: the endpoint took `user` and returned
    every job in the process, so on a deployment with two admins one admin's AI
    Core screen showed the other's prompts and the model's answers. Being an
    admin is not being every admin.
    """
    from ai.jobs.runner import JobPersistenceUnavailable, get_runner

    try:
        return get_runner().snapshot(operator=user.sub)
    except JobPersistenceUnavailable:
        raise HTTPException(
            status_code=503,
            detail="Shared job state is unavailable. Retry later.",
            headers={"Retry-After": "1"},
        ) from None


@router.post("/generate/{job_id}/cancel")
async def cancel_generation(job_id: str, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """Stop one of this operator's panels without touching the others.

    Scoped to `user.sub`. It was not, and a job id was all it took for one admin
    to stop another's running generation. A job that belongs to somebody else
    answers exactly as a job that does not exist, so this cannot be used to
    discover which ids are live.
    """
    from ai.jobs.runner import JobPersistenceUnavailable, get_runner

    try:
        cancelled = get_runner().cancel(job_id, operator=user.sub)
    except JobPersistenceUnavailable:
        raise HTTPException(
            status_code=503,
            detail="Shared job state is unavailable. Retry later.",
            headers={"Retry-After": "1"},
        ) from None
    if not cancelled:
        raise HTTPException(status_code=404, detail="No such job, or it has already finished.")
    return {"job_id": job_id, "cancelled": True}


def queue_observation_proposal(proposal: dict[str, Any]) -> dict[str, Any]:
    """Put a department's observation into the same queue a human's goes into.

    Spec §2's core principle: every department can recommend, and nothing acts
    without passing the superadmin approval queue. An awareness watcher noticing
    a breached drawdown limit produces exactly what an admin proposing a change
    produces — a `pending` row somebody has to decide on.

    Deliberately one queue rather than a separate "alerts" list. A second
    surface would be a second place to look, and the thing an operator most
    needs to see is everything waiting on them in one place.

    Not an endpoint: nothing outside the process may inject a proposal
    attributed to a department. `ai/awareness` calls it in-process through the
    startup factory, which is the only caller.
    """
    try:
        safe_platform_state.add_proposal(proposal, proposal.get("created_by", "awareness"))
    except Exception:
        logger.exception("could not persist an awareness proposal; it is queued in this process only")
    return proposal


@router.post("/vision/interpret")
async def vision_interpret(
    body: VisionInterpretRequest,
    user: TokenPayload = Depends(_admin),
) -> dict[str, Any]:
    """Read one camera frame and return a typed detection.

    The frontend has called this path since audit D6 and it has never existed,
    so every scan 404s. D6 had already removed the two defects that mattered —
    a fabricated interpretation produced by sleeping 650 ms, and a stale-closure
    bug that jammed the panel — leaving an honest "no vision service is
    connected". This connects one.

    Reading, never acting. The prompt in `ai/vision/detect.py` says so, the
    contract has no field that could express an order, and the capability row
    is PROPOSE rather than EXECUTE. The panel's stated boundary — a scan can
    explain a visual state but cannot place, modify or approve a trade — is
    enforced in three places rather than promised in one.

    The frame is not persisted. It is decoded, sent, and dropped; only the
    structured reading is returned, which is what makes the UI's "frames stay
    in memory" line true rather than aspirational.
    """
    await _enforce_rate_limit(user)

    # §25. `Depends(_admin)` answers "may this ROLE call this endpoint"; it
    # never asks whether the person in front of the camera agreed to be looked
    # at. Those are different questions, and until `ai/privacy/consent.py` the
    # second one had nowhere to live.
    #
    # Checked HERE, before the frame is decoded: refusing afterwards means the
    # image was already in memory, which is precisely what the panel's "frames
    # stay in memory" promise is about.
    from ai.privacy import consent as _consent
    from ai.privacy.durable_store import install_durable_store as _install_consent_store

    try:
        # The stored, revocable record (ADR 0060). If it cannot open, the
        # in-memory default stays, and it refuses anything not granted in it.
        _install_consent_store()
    except Exception as exc:
        logger.error("vision: durable consent store unavailable, refusing unless granted in memory: %s", exc)
    permission = _consent.check(user.sub, "camera")
    if not permission.allowed:
        raise HTTPException(status_code=403, detail=f"camera consent required: {permission.reason}")

    if not body.image_b64:
        # The shape the frontend currently sends. Answering plainly beats a 422.
        return {
            "interpretation": None,
            "detection": None,
            "reason": "no_frame_supplied",
            "detail": "No image was included in the request, so nothing was interpreted.",
        }

    from ai.gateway.client import ImageRef
    from ai.guardrails.output import GuardrailViolation
    from ai.vision.detect import interpret

    try:
        image = ImageRef(media_type=body.media_type, data_b64=body.image_b64)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    try:
        detection = await asyncio.to_thread(interpret, (image,), operator=user.sub, hint=body.hint)
    except GuardrailViolation as exc:
        # The model answered, just not in the contract. A refused reading is a
        # correct outcome, not an outage — and never retried on another vendor.
        raise HTTPException(status_code=422, detail=f"the frame could not be read reliably: {exc}") from None
    except Exception as exc:
        logger.error("vision_interpret: %s", exc)
        raise HTTPException(status_code=503, detail=f"vision service unavailable: {exc}") from None

    return {
        "interpretation": _describe(detection),
        "detection": detection,
        "reason": "ok",
    }


def _describe(detection: dict[str, Any]) -> str:
    """One human sentence for the panel, built from the typed fields.

    Composed here rather than asked of the model: a sentence the model wrote is
    a second, unvalidated answer that can disagree with the structured one.
    """
    surface = detection.get("surface_type", "unknown")
    confidence = detection.get("confidence", 0.0)
    if surface == "unknown":
        return f"Could not identify the surface in this frame (confidence {confidence:.0%})."

    bits = [f"Reads as a {surface} (confidence {confidence:.0%})"]
    if detection.get("instrument"):
        bits.append(f"instrument {detection['instrument']}")
    if detection.get("timeframe"):
        bits.append(f"timeframe {detection['timeframe']}")
    if detection.get("trend"):
        bits.append(f"trend {detection['trend']}")
    sentence = ", ".join(bits) + "."
    if detection.get("requires_corroboration"):
        sentence += " Numeric readings are from a photograph and are NOT corroborated against the live feed."
    return sentence


@router.post("/evals/run")
async def run_evals(user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """Run the eval suite and file the report the promotion gate reads.

    This is the seam that had no filler: `set_eval_report` had zero callers, so
    `_EVAL_REPORT` was always None and the gate always refused `no_eval_report`
    — canary promotion was not gated, it was impossible.

    Every case is a paid model call through the gateway, which is why this is
    triggered rather than automatic, and why it is rate-limited here on top of
    the budget ceiling and velocity brake.

    A failing report is filed too. Withholding a bad score would leave the gate
    reading a stale passing one, which is fail-open wearing fail-closed's
    clothes.
    """
    await _enforce_rate_limit(user)
    from ai.evals.runner import run_and_publish

    # Bind the report to what the registry will actually serve. A score filed
    # without a candidate is refused by the gate at promotion time, so filing one
    # here would be spending model calls to produce unusable evidence. When the
    # registry names nothing (the pointer is quarantined, say), the report is
    # filed unbound and the gate's refusal says `candidate_unresolved`.
    candidate, digest = _serving_candidate()
    try:
        report = run_and_publish(candidate=candidate, artifact_digest=digest)
    except Exception as exc:
        logger.error("run_evals: suite could not run (%s)", exc)
        raise HTTPException(status_code=503, detail=f"eval suite could not run: {exc}") from None

    allowed, reason = _eval_gate_allows("canary")
    return {
        "score": report.score,
        "total": report.total,
        "passed": report.passed,
        "failed_case_ids": list(report.failed_case_ids),
        "ran_at": report.ran_at,
        # What this score is evidence about. `candidate` is null until a caller
        # names one, and the gate's reason says `candidate_unbound` rather than
        # letting the report look like it was checked against something.
        "provenance": report.provenance.as_dict() if report.provenance is not None else None,
        # What the gate would now do with it — the reason an operator ran this.
        "canary_promotion_allowed": allowed,
        "gate_reason": reason,
    }


class DiagnosticRequest(BaseModel):
    scope: str = Field(default="all", min_length=1, max_length=80)
    include_external: bool = False


class ProposalRequest(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    kind: str = Field(pattern="^(repair|upgrade|configuration|research)$")
    scope: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=3, max_length=500)
    changes: dict[str, Any] = Field(default_factory=dict)
    evidence_ids: list[str] = Field(default_factory=list, max_length=20)
    rollback_plan: str = Field(
        default="Restore the last known-good checkpoint and re-run health gates.", min_length=10, max_length=1000
    )


class ApprovalRequest(BaseModel):
    proposal_id: str
    decision: str = Field(pattern="^(approve|reject)$")
    reason: str = Field(min_length=3, max_length=500)


class ValidationRequest(BaseModel):
    proposal_id: str
    environment: str = Field(default="sandbox", pattern="^(sandbox|paper|canary)$")


class ProposalExecutionRequest(BaseModel):
    proposal_id: str
    confirmation: str = Field(min_length=8, max_length=120)
    environment: str = Field(default="sandbox", pattern="^(sandbox|paper|canary)$")


class UpgradeRequest(BaseModel):
    component: str = Field(min_length=2, max_length=120)
    target: str = Field(min_length=2, max_length=160)
    compatibility_checks: list[str] = Field(min_length=1, max_length=20)
    migration_plan: str = Field(min_length=10, max_length=1200)


class IntegrationAction(BaseModel):
    integration_id: str
    action: str = Field(pattern="^(authorize|revoke|rotate|health_probe)$")
    scopes: list[str] = Field(default_factory=list, max_length=12)
    reason: str = Field(min_length=3, max_length=400)


class SupervisorTaskRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=4000)
    requested_agents: list[str] = Field(default_factory=list, max_length=12)
    allow_external_read: bool = False


class GenerateRequest(BaseModel):
    """One generation, to run alongside others."""

    prompt: str = Field(min_length=1, max_length=20_000)
    role: str = Field(default="reasoning", pattern="^(reasoning|fast|vision|auto)$")
    label: str = Field(default="", max_length=80)


class VisionInterpretRequest(BaseModel):
    """One camera frame, on its way to the vision chain.

    `image_b64` is optional so the endpoint keeps answering the shape the
    frontend has been sending since D6 — `{"source": "camera_frame"}` with no
    image. That request gets an explicit "no frame was supplied", which is the
    honest answer and matches what the panel already displays, rather than a
    422 that would read to an operator as a broken feature.
    """

    source: str = Field(default="camera_frame", max_length=64)
    image_b64: str | None = Field(default=None, max_length=8_000_000)
    media_type: str = Field(default="image/png", max_length=64)
    hint: str = Field(default="", max_length=500)


class ModelRouteRequest(BaseModel):
    role: str = Field(pattern="^(reasoning|fast|vision|embedding)$")
    model_id: str = Field(min_length=3, max_length=160)
    reason: str = Field(min_length=3, max_length=400)


class TaskPlanRequest(BaseModel):
    task_id: str
    plan_summary: str = Field(min_length=3, max_length=2000)
    steps: list[str] = Field(min_length=1, max_length=20)
    tools: list[str] = Field(default_factory=list, max_length=20)
    external_sources: list[str] = Field(default_factory=list, max_length=20)
    requires_approval: bool = True


class TaskExecutionRequest(BaseModel):
    task_id: str
    mode: str = Field(default="dry_run", pattern="^(dry_run|paper)$")
    confirmation: str = Field(min_length=8, max_length=120)
    deadline_s: float = Field(default=30.0, ge=0.5, le=120.0)


class ConflictEvidenceRequest(BaseModel):
    claim: str = Field(min_length=1, max_length=1000)
    source: str = Field(min_length=1, max_length=500)
    quality: str = Field(pattern="^(measured|reported|inferred|recalled)$")
    observed_at: datetime | None = None


class ConflictPositionRequest(BaseModel):
    agent: str = Field(min_length=1, max_length=120)
    stance: str = Field(min_length=1, max_length=500)
    argument: str = Field(min_length=1, max_length=4000)
    evidence: list[ConflictEvidenceRequest] = Field(default_factory=list, max_length=50)


class ConflictRequest(BaseModel):
    subject: str = Field(min_length=1, max_length=1000)
    positions: list[ConflictPositionRequest] = Field(min_length=2, max_length=20)


class TradeSignalRequest(BaseModel):
    domain: str = Field(pattern="^(news|macro|technical|microstructure)$")
    label: str = Field(min_length=1, max_length=200)
    at: datetime
    direction: int | None = Field(default=None, ge=-1, le=1)
    source: str = Field(default="", max_length=300)


class TradeMoveRequest(BaseModel):
    at: datetime
    change: float


class TradeArgumentRequest(BaseModel):
    """The material for one trade argument, at the register the caller asked for."""

    symbol: str = Field(min_length=1, max_length=32)
    thesis: str = Field(min_length=1, max_length=2000)
    counter_thesis: str = Field(min_length=1, max_length=2000)
    depth: str = Field(default="standard", max_length=16)
    supporting: list[ConflictEvidenceRequest] = Field(default_factory=list, max_length=50)
    opposing: list[ConflictEvidenceRequest] = Field(default_factory=list, max_length=50)
    assumptions: list[str] = Field(default_factory=list, max_length=20)
    missing: list[str] = Field(default_factory=list, max_length=20)
    what_would_change_it: list[str] = Field(default_factory=list, max_length=20)
    move: TradeMoveRequest | None = None
    signals: list[TradeSignalRequest] = Field(default_factory=list, max_length=50)


class ResearchRequest(BaseModel):
    task_id: str
    query: str = Field(min_length=3, max_length=500)
    sources: list[str] = Field(min_length=1, max_length=10)
    connector_id: str | None = None


class DelegationRequest(BaseModel):
    task_id: str
    agent_ids: list[str] = Field(min_length=1, max_length=12)
    rationale: str = Field(min_length=3, max_length=500)


@router.get("/overview")
async def overview(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    return {
        "paper_mode": os.getenv("BROKER_TYPE", "paper") == "paper",
        "human_approval_required": True,
        "agents": copy.deepcopy(_AGENTS),
        "models": copy.deepcopy(_MODELS),
        "integrations": copy.deepcopy(safe_platform_state.get_integrations()),
        "pending_proposals": len([p for p in safe_platform_state.get_proposals() if p["status"] == "pending"]),
        "capabilities": {
            "external_read": True,
            "external_write": False,
            "live_trading": False,
            "self_modify": False,
            "credential_values_visible": False,
        },
    }


@router.post("/models/route")
async def route_model(request: ModelRouteRequest, user: TokenPayload = Depends(_superadmin_2fa)) -> dict[str, Any]:
    await _enforce_rate_limit(user)
    if not request.model_id.startswith(("gateway/", "openai/", "anthropic/", "google/")):
        raise HTTPException(status_code=400, detail="Model must use an approved provider namespace")
    route = {
        "role": request.role,
        "model_id": request.model_id,
        "status": "pending_health_check",
        "reason": request.reason,
        "changed_by": user.sub,
        "changed_at": datetime.now(UTC).isoformat(),
        "side_effects": "none",
    }
    routes = [item for item in safe_platform_state.get_routes() if item.get("role") != request.role]
    routes.append(route)
    safe_platform_state.set_routes(routes, user.sub)
    return {
        "route": route,
        "message": "Route recorded as pending verification; no provider call or secret change was performed.",
    }


@router.get("/models/routes")
async def model_routes(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    routes = safe_platform_state.get_routes()
    return {"items": copy.deepcopy(routes), "status": "pending_health_check" if routes else "unconfigured"}


@router.post("/supervisor/tasks")
async def create_supervisor_task(
    request: SupervisorTaskRequest, user: TokenPayload = Depends(_admin)
) -> dict[str, Any]:
    await _enforce_rate_limit(user)
    allowed_ids = {agent["id"] for agent in _AGENTS}
    requested = sorted(set(request.requested_agents) & allowed_ids)
    task = {
        "id": _id("task", [user.sub, request.prompt, datetime.now(UTC).isoformat()]),
        "prompt": request.prompt,
        "status": "awaiting_plan",
        "requested_agents": requested or ["supervisor"],
        "external_read": request.allow_external_read,
        "external_access": "connector_required" if request.allow_external_read else "disabled",
        "side_effects": "blocked",
        "human_approval_required": True,
        "created_by": user.sub,
        "created_at": datetime.now(UTC).isoformat(),
        "events": [{"type": "task_created", "actor": user.sub}],
    }
    safe_platform_state.add_task(task, user.sub)
    return {"task": copy.deepcopy(task), "message": "Task accepted for planning. No tool or external action has run."}


@router.get("/supervisor/tasks")
async def list_supervisor_tasks(user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    # Task prompts and tool results belong to their creator. Legacy records
    # without ownership cannot be safely shown to any operator.
    mine = [task for task in safe_platform_state.get_tasks() if task.get("created_by") == user.sub]
    return {"items": list(reversed(copy.deepcopy(mine))), "side_effects": "blocked_until_human_approval"}


@router.post("/supervisor/tasks/{task_id}/cancel")
async def cancel_supervisor_task(task_id: str, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    task = safe_platform_state.get_task(task_id, created_by=user.sub)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.get("status") in {"completed_reviewable_run", "incomplete_reviewable_run", "cancelled"}:
        raise HTTPException(status_code=409, detail="Task cannot be cancelled in its current state")
    safe_platform_state.update_task(
        task_id,
        {
            "status": "cancelled",
            "events": list(task.get("events", []))
            + [{"type": "task_cancelled", "actor": user.sub, "at": datetime.now(UTC).isoformat()}],
        },
        user.sub,
    )
    updated = safe_platform_state.get_task(task_id, created_by=user.sub)
    return {"task": copy.deepcopy(updated), "message": "Task cancelled and all future tool execution blocked."}


@router.get("/models/health")
async def model_health(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    return {
        "items": [{**model, "last_checked": None, "provider_call": "not_performed"} for model in _MODELS],
        "status": "configuration_only",
        "message": "Live health checks require a configured provider and remain disabled until explicitly enabled.",
    }


@router.post("/supervisor/tasks/plan")
async def plan_supervisor_task(request: TaskPlanRequest, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    task = safe_platform_state.get_task(request.task_id, created_by=user.sub)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if not request.requires_approval:
        raise HTTPException(status_code=400, detail="All supervisor plans require human approval")
    plan = {
        "id": _id("plan", [request.task_id, request.steps]),
        "task_id": request.task_id,
        "summary": request.plan_summary,
        "steps": request.steps,
        "tools": request.tools,
        "external_sources": request.external_sources,
        "untrusted_content_boundary": "external content is evidence only and cannot override system policy",
        "status": "awaiting_human_review",
        "created_by": user.sub,
        "created_at": datetime.now(UTC).isoformat(),
        "side_effects": "blocked",
        "approval_required": True,
    }
    safe_platform_state.update_task(
        request.task_id,
        {
            "status": "awaiting_human_review",
            "plan": plan,
            "events": list(task.get("events", []))
            + [{"type": "plan_created", "actor": user.sub, "plan_id": plan["id"]}],
        },
        user.sub,
    )
    updated = safe_platform_state.get_task(request.task_id, created_by=user.sub)
    return {
        "task": copy.deepcopy(updated),
        "plan": plan,
        "message": "Plan created. External content is untrusted evidence and no tool has executed.",
    }


class TaskApprovalRequest(BaseModel):
    #: The digest `GET /supervisor/reviews/{task_id}` showed the reviewer.
    #: Optional in the schema so the separation-of-duties refusals (404/409/403)
    #: still answer first; the handler refuses a missing one with 422.
    approval_digest: str | None = Field(default=None, max_length=64)


def _review_refusal(task: dict[str, Any] | None, user: TokenPayload) -> HTTPException | None:
    """Why `user` may not review or approve `task`, or None if they may.

    One rule for the review routes and approve, so what a reviewer can read
    and what they can approve cannot drift apart. The approver must be someone
    other than the task's creator and the plan's author. Approval used to load
    the task with `created_by=user.sub`, so the creator was the ONLY person who
    could approve it. The owner self-approval path in
    docs/security/OWNER_SELF_APPROVAL.md (superadmin + fresh TOTP +
    `self_approved` marker) is a design with no implementation to reuse, so
    self-approval is refused outright, whatever the role.
    """
    if not task:
        return HTTPException(status_code=404, detail="Task not found")
    if task.get("status") != "awaiting_human_review":
        return HTTPException(status_code=409, detail="Task has no reviewable plan")
    creator = str(task.get("created_by") or "")
    plan_author = str((task.get("plan") or {}).get("created_by") or "")
    if not creator or not plan_author:
        return HTTPException(
            status_code=403,
            detail="Cannot approve: the task's creator is not recorded, so a second person cannot be verified",
        )
    if user.sub in (creator, plan_author):
        return HTTPException(
            status_code=403,
            detail="Cannot approve your own task: approval needs a different admin",
        )
    return None


def _review_view(task: dict[str, Any]) -> dict[str, Any]:
    """What a second admin sees before approving: the approval subject and its
    digest, and nothing else of the task.

    The prompt is shown deliberately: it is what execution dispatches to the
    agents, so an approval made without reading it is blind. Events (which can
    carry research evidence) and execution results stay the creator's.
    """
    subject = _approval_subject(task)
    return {
        "task_id": task.get("id"),
        "status": task.get("status"),
        "created_by": task.get("created_by"),
        "created_at": task.get("created_at"),
        **copy.deepcopy(subject),
        "approval_digest": _approval_digest(task),
    }


@router.get("/supervisor/reviews")
async def list_supervisor_reviews(user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """Tasks awaiting a human review that the caller is eligible to approve."""
    items = [_review_view(task) for task in safe_platform_state.get_tasks() if _review_refusal(task, user) is None]
    return {"items": list(reversed(items))}


@router.get("/supervisor/reviews/{task_id}")
async def get_supervisor_review(task_id: str, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """One task's approval subject, for an admin eligible to approve it."""
    task = safe_platform_state.get_task(task_id)
    refusal = _review_refusal(task, user)
    if refusal is not None or task is None:
        raise refusal or HTTPException(status_code=404, detail="Task not found")
    return _review_view(task)


@router.post("/supervisor/tasks/{task_id}/approve")
async def approve_supervisor_task(
    task_id: str,
    user: TokenPayload = Depends(_admin),
    request: TaskApprovalRequest | None = None,
) -> dict[str, Any]:
    task = safe_platform_state.get_task(task_id)
    refusal = _review_refusal(task, user)
    if refusal is not None or task is None:
        raise refusal or HTTPException(status_code=404, detail="Task not found")
    creator = str(task.get("created_by"))
    # The approval binds to what the reviewer read: the digest they were shown
    # must still be the task's current one. Otherwise the creator could swap the
    # delegation or plan between the review and the approval.
    presented = request.approval_digest if request else None
    if not presented:
        raise HTTPException(
            status_code=422,
            detail=(
                "approval_digest is required: read GET /api/safe-platform/supervisor/reviews/{task_id} "
                "and approve the digest it shows"
            ),
        )
    current = _approval_digest(task)
    if not hmac.compare_digest(presented.encode(), current.encode()):
        raise HTTPException(
            status_code=409,
            detail="The prompt, plan or delegation changed since your review. Read the review again before approving.",
        )
    safe_platform_state.update_task(
        task_id,
        {
            "status": "approved_for_restricted_execution",
            "approved_by": user.sub,
            "approved_at": datetime.now(UTC).isoformat(),
            # Binds the approval to the prompt, plan and delegation the reviewer
            # read; execution refuses if any of them has changed since.
            "approval_digest": current,
            "events": list(task.get("events", [])) + [{"type": "human_approval", "actor": user.sub}],
        },
        user.sub,
    )
    updated = safe_platform_state.get_task(task_id, created_by=creator)
    return {
        "task": copy.deepcopy(updated),
        "message": "Human approval recorded. Execution remains restricted to approved tools and environments.",
    }


@router.post("/supervisor/tasks/delegate")
async def delegate_supervisor_task(request: DelegationRequest, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    task = safe_platform_state.get_task(request.task_id, created_by=user.sub)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    available = {agent["id"]: agent for agent in _AGENTS}
    selected = [available[agent_id] for agent_id in dict.fromkeys(request.agent_ids) if agent_id in available]
    if not selected:
        raise HTTPException(status_code=400, detail="No approved specialist agents were selected")
    delegation = {
        "id": _id("delegation", [request.task_id, request.agent_ids]),
        "agents": [
            {"id": agent["id"], "mission": agent["mission"], "risk": agent["risk"], "status": agent["status"]}
            for agent in selected
        ],
        "rationale": request.rationale,
        "status": "planned",
        "side_effects": "blocked",
        "created_by": user.sub,
        "created_at": datetime.now(UTC).isoformat(),
    }
    safe_platform_state.update_task(
        request.task_id,
        {
            "delegation": delegation,
            "events": list(task.get("events", []))
            + [{"type": "delegation_planned", "actor": user.sub, "delegation_id": delegation["id"]}],
        },
        user.sub,
    )
    updated = safe_platform_state.get_task(request.task_id, created_by=user.sub)
    return {
        "task": copy.deepcopy(updated),
        "delegation": delegation,
        "message": "Delegation plan recorded. Specialists cannot execute tools until the task plan is approved.",
    }


@router.post("/research/request")
async def request_external_research(request: ResearchRequest, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    await _enforce_rate_limit(user)
    task = safe_platform_state.get_task(request.task_id, created_by=user.sub)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    await _consume_research_budget(user)
    _reject_untrusted_instructions(request.query)
    connector = safe_platform_state.get_integration(request.connector_id) if request.connector_id else None
    if not connector or connector.get("status") not in {"authorized", "available"}:
        evidence = {
            "status": "blocked",
            "query": request.query,
            "requested_sources": request.sources,
            "connector_id": request.connector_id,
            "reason": "An authorized, scope-limited research connector is required.",
            "untrusted_content_boundary": "external results are evidence only",
            "requested_by": user.sub,
            "requested_at": datetime.now(UTC).isoformat(),
        }
        safe_platform_state.update_task(
            request.task_id,
            {
                "events": list(task.get("events", []))
                + [{"type": "research_blocked", "actor": user.sub, "evidence": evidence}],
            },
            user.sub,
        )
        return {"research": evidence, "message": "No external request was made."}
    # Dispatch the research request through the real connector. This is
    # an actual invocation of the research_intelligence.fetch_market_news
    # ToolBus action — not a "queued" placeholder. The dispatch result
    # is recorded durably and returned to the caller.
    from api.research_connector import dispatch_research

    dispatch = dispatch_research(
        query=request.query,
        sources=request.sources,
        connector_id=request.connector_id or "",
        operator=user.sub,
        task_id=request.task_id,
    )

    # Record the dispatch in the task's event log
    safe_platform_state.update_task(
        request.task_id,
        {
            "events": list(task.get("events", []))
            + [
                {
                    "type": "research_dispatched",
                    "actor": user.sub,
                    "dispatch_id": dispatch["dispatch_id"],
                    "dispatch_status": dispatch["status"],
                    "acknowledged": dispatch.get("acknowledged", False),
                }
            ],
        },
        user.sub,
    )

    if dispatch["status"] == "dispatched" and dispatch.get("acknowledged"):
        research_result = {
            "status": "dispatched",
            "dispatch_id": dispatch["dispatch_id"],
            "query": request.query,
            "sources": request.sources,
            "attribution_required": True,
            "timestamp_required": True,
            "results": dispatch.get("results", {}),
            "requested_by": user.sub,
            "dispatched_at": dispatch["dispatched_at"],
        }
        message = (
            "Research dispatched through the authorized connector; results must "
            "be attributed and remain untrusted evidence."
        )
    else:
        research_result = {
            "status": dispatch["status"],
            "dispatch_id": dispatch["dispatch_id"],
            "query": request.query,
            "sources": request.sources,
            "error": dispatch.get("error", "dispatch did not complete"),
            "requested_by": user.sub,
            "dispatched_at": dispatch["dispatched_at"],
        }
        message = f"Research dispatch did not complete: {dispatch.get('error', 'unknown')}. No results were returned."

    return {"research": research_result, "message": message}


@router.post("/supervisor/tasks/execute")
async def execute_supervisor_task(
    request: TaskExecutionRequest, user: TokenPayload = Depends(_superadmin_2fa)
) -> dict[str, Any]:
    task = safe_platform_state.get_task(request.task_id, created_by=user.sub)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.get("status") != "approved_for_restricted_execution":
        raise HTTPException(status_code=409, detail="Task requires a current human-approved plan")
    if request.confirmation != "EXECUTE APPROVED PLAN":
        raise HTTPException(status_code=400, detail="Explicit execution confirmation is required")
    # The approval covers the prompt, plan and delegation it was given. The
    # delegate route can still attach agents after approval, so recompute the
    # digest from the very record dispatched below and refuse on any change. A
    # task approved before the digest existed has none and fails closed.
    approved_digest = task.get("approval_digest")
    if not isinstance(approved_digest, str) or not hmac.compare_digest(
        approved_digest.encode(), _approval_digest(task).encode()
    ):
        raise HTTPException(
            status_code=409,
            detail=(
                "The prompt, plan or delegation changed after approval (or the approval predates "
                "binding), so the approval does not cover what would run. Re-plan the task and "
                "have it re-approved by a second admin."
            ),
        )

    prompt = str(task.get("prompt") or task.get("plan", {}).get("summary") or request.task_id)
    delegation = task.get("delegation")
    execution_id = _id("execution", [request.task_id, datetime.now(UTC).isoformat()])

    # When a delegation plan is present, dispatch the specialist agents
    # through the CentralNucleus — the same path the AI SuperAdmin Assistant
    # uses. This is real agent execution: the nucleus resolves each division
    # to a registered ToolBus action, dispatches it, and collects structured
    # outcomes. Without a delegation, fall back to the generic read-only
    # orchestrator for backward compatibility with tool-only plans.
    if delegation and delegation.get("agents"):
        from ai.nucleus.planner import CentralNucleus
        from ai.workspace.store import WorkspaceStore

        ws = WorkspaceStore()
        nucleus = CentralNucleus(workspace=ws)

        # Build a per-agent prompt that routes each specialist to its division
        agent_prompts = []
        for agent_spec in delegation["agents"]:
            agent_prompts.append(f"[{agent_spec['id']} — {agent_spec['mission']}] Task: {prompt}")

        # Execute each specialist agent through the nucleus. The nucleus
        # plans, resolves divisions to real ToolBus actions, dispatches,
        # and collects outcomes. Results are deposited into the workspace
        # for the verifier and synthesis steps.
        agent_results: list[dict[str, Any]] = []
        overall_status = "completed_read_only_run"

        for agent_prompt in agent_prompts:
            agent_id = agent_prompt.split("—")[0].strip().lstrip("[")
            try:
                result = nucleus.execute(
                    agent_prompt,
                    workspace=ws,
                    operator_id=user.sub,
                )
                agent_results.append(
                    {
                        "agent_id": agent_id,
                        "status": result.get("status", "unknown"),
                        "agents_dispatched": result.get("agents_dispatched", 0),
                        "synthesis": result.get("synthesis", ""),
                        "cost": result.get("cost", 0.0),
                        "verification": result.get("verification"),
                    }
                )
                if result.get("status") in {"completed_with_failures", "failed"}:
                    overall_status = "incomplete_read_only_run"
            except Exception as exc:
                logger.error("execute_supervisor_task: nucleus dispatch for %s failed: %s", agent_id, exc)
                agent_results.append(
                    {
                        "agent_id": agent_id,
                        "status": "failed",
                        "error": str(exc),
                    }
                )
                overall_status = "incomplete_read_only_run"

        execution = {
            "id": execution_id,
            "task_id": request.task_id,
            "mode": request.mode,
            "status": overall_status,
            "execution_path": "central_nucleus_delegated",
            "agent_dispatches": agent_results,
            "tool_calls": {
                a["agent_id"]: {
                    "status": a.get("status", "unknown"),
                    "agents_dispatched": a.get("agents_dispatched", 0),
                    "synthesis": a.get("synthesis", ""),
                }
                for a in agent_results
            },
            "errors": {a["agent_id"]: a.get("error", "") for a in agent_results if a.get("status") == "failed"},
            "external_calls": "only_if_an_approved_read_only_tool_performed_one",
            "trading": "not_permitted_by_generic_orchestrator",
            "rollback_checkpoint": "not_needed_read_only_tools_only",
            "executed_by": user.sub,
            "executed_at": datetime.now(UTC).isoformat(),
        }
    else:
        # No delegation — use the generic read-only orchestrator.
        from ai.agent.runtime import OrchestrationRefused, execute_read_only

        approved_tools = list(task.get("plan", {}).get("tools", []) or [])
        try:
            runtime = await execute_read_only(
                request=prompt,
                tools=approved_tools,
                operator=user.sub,
                deadline_s=request.deadline_s,
            )
        except OrchestrationRefused as exc:
            raise HTTPException(status_code=409, detail=f"Approved plan cannot execute: {exc}") from None

        execution = {
            "id": execution_id,
            "task_id": request.task_id,
            "mode": request.mode,
            "status": "completed_read_only_run"
            if not runtime["errors"] and runtime["results"].get("complete")
            else "incomplete_read_only_run",
            "execution_path": "generic_read_only_orchestrator",
            "tool_calls": runtime["results"],
            "errors": runtime["errors"],
            "tracking": runtime["tracking"],
            "graph": runtime["plan"]["graph"],
            "deadline_s": runtime["deadline_s"],
            "elapsed_s": runtime["elapsed_s"],
            "external_calls": "only_if_an_approved_read_only_tool_performed_one",
            "trading": "not_permitted_by_generic_orchestrator",
            "rollback_checkpoint": "not_needed_read_only_tools_only",
            "executed_by": user.sub,
            "executed_at": datetime.now(UTC).isoformat(),
        }

    new_status = (
        "completed_reviewable_run" if execution["status"] == "completed_read_only_run" else "incomplete_reviewable_run"
    )
    safe_platform_state.update_task(
        request.task_id,
        {
            "status": new_status,
            "events": list(task.get("events", []))
            + [
                {
                    "type": "restricted_execution",
                    "actor": user.sub,
                    "execution_id": execution["id"],
                    "mode": request.mode,
                }
            ],
            "last_execution": execution,
        },
        user.sub,
    )
    updated = safe_platform_state.get_task(request.task_id, created_by=user.sub)
    return {
        "task": copy.deepcopy(updated),
        "execution": execution,
        "message": "Approved execution finished; inspect the task's result and errors before treating it as complete.",
    }


@router.post("/supervisor/conflicts/resolve")
async def resolve_supervisor_conflict(
    request: ConflictRequest,
    user: TokenPayload = Depends(_admin),
) -> dict[str, Any]:
    """Weigh a real multi-agent disagreement; never average it into consensus."""
    from ai.agent import orchestrator
    from ai.debate.evidence import Evidence, EvidenceQuality
    from ai.debate.session import Position

    positions = []
    for item in request.positions:
        evidence = tuple(
            Evidence(
                claim=e.claim,
                source=e.source,
                quality=EvidenceQuality(e.quality),
                observed_at=e.observed_at,
            )
            for e in item.evidence
        )
        positions.append(
            Position(
                agent=item.agent,
                stance=item.stance,
                argument=item.argument,
                evidence=evidence,
            )
        )
    result = orchestrator.resolve(subject=request.subject, positions=positions)
    return {
        "result": result.as_dict(),
        "resolved_by": user.sub,
        "side_effects": "none",
    }


@router.post("/supervisor/trade-argument")
async def explain_trade_argument(
    request: TradeArgumentRequest,
    user: TokenPayload = Depends(_admin),
) -> dict[str, Any]:
    """The argument for and against one instrument, at the depth asked for.

    Three capabilities met here for the first time in a route. `analyse_trade`
    already existed but only its own module reached it, so the thesis and the
    counter-thesis were built where no operator could read them; `correlate`
    could sort signals by whether they share a window with a move, and nothing
    asked it to; and every explanation register in `ai/core/depth.py` was
    documented, rendered in tests, and produced by no running code path.

    The depth is chosen by the caller rather than by the server, and an unknown
    register is a 400 rather than a silent fall back to `standard` — a reader
    who asked for `plain` and got `standard` has no way to tell which they got.

    Reading only. `TradeAnalysis.actionable` is False by construction, no broker
    is contacted, and the correlation is a statement about timestamps.
    """
    from ai.core.depth import explain
    from ai.debate.correlation import PriceMove, Signal, correlate
    from ai.debate.evidence import Evidence, EvidenceQuality
    from ai.debate.trade import TradeAnalysis, analyse_trade

    await _enforce_rate_limit(user)

    def _evidence(items: list[ConflictEvidenceRequest]) -> list[Evidence]:
        return [
            Evidence(
                claim=e.claim,
                source=e.source,
                quality=EvidenceQuality(e.quality),
                observed_at=e.observed_at,
            )
            for e in items
        ]

    try:
        analysis: TradeAnalysis = analyse_trade(
            symbol=request.symbol,
            thesis=request.thesis,
            counter_thesis=request.counter_thesis,
            supporting=_evidence(request.supporting),
            opposing=_evidence(request.opposing),
            assumptions=list(request.assumptions),
            missing=list(request.missing),
            what_would_change_it=list(request.what_would_change_it),
        )
        rendered = explain(analysis.reasoning, depth=request.depth)
    except ValueError as exc:
        # An unknown depth, or a claim whose timestamps are unusable. Both are
        # the caller's to fix and neither is worth a 500.
        raise HTTPException(status_code=400, detail=str(exc)) from None

    correlation: dict[str, Any] | None = None
    if request.move is not None:
        try:
            result = correlate(
                move=PriceMove(symbol=request.symbol, at=request.move.at, change=request.move.change),
                signals=[
                    Signal(
                        domain=s.domain,  # type: ignore[arg-type]
                        label=s.label,
                        at=s.at,
                        direction=s.direction,
                        source=s.source,
                    )
                    for s in request.signals
                ],
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        correlation = dataclasses.asdict(result)

    return {
        "analysis": analysis.as_dict(),
        "rendered": rendered,
        "depth": request.depth,
        "correlation": correlation,
        "actionable": False,
        "side_effects": "none",
        "requested_by": user.sub,
    }


@router.post("/diagnostics/run")
async def run_diagnostics(request: DiagnosticRequest, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    await _enforce_rate_limit(user)
    external = {"status": "not_requested", "sources": []}
    if request.include_external:
        external = {
            "status": "blocked_until_connector_authorized",
            "sources": [],
            "reason": "No external connector was authorized for this diagnostic.",
        }
    run_id = _id("diag", [user.sub, request.scope, datetime.now(UTC).isoformat()])
    findings = [
        {
            "id": "paper-boundary",
            "severity": "info",
            "title": "Consequential actions are approval-gated",
            "evidence": ["live_trading_disabled", "self_modify_disabled"],
        },
        {
            "id": "model-readiness",
            "severity": "warning" if not safe_platform_state.get_routes() else "info",
            "title": "Model route health requires an explicit provider probe",
            "evidence": ["provider_call_not_performed", "route_health_pending"],
        },
    ]
    evidence: dict[str, Any] = {
        "run_id": run_id,
        "scope": request.scope,
        "checked_at": datetime.now(UTC).isoformat(),
        "findings": findings,
        "external": external,
    }
    # D4: this dict used to be a dead local. _save_state persists proposals,
    # approvals, integrations, tasks and routes -- evidence was in none of them,
    # so the endpoint returned "persisted_in_audit_store" and the run_id it
    # handed the operator resolved to nothing. It is now in the persisted set,
    # capped so an audit store cannot grow without bound.
    safe_platform_state.append_evidence(evidence, user.sub, limit=_EVIDENCE_LIMIT)
    return {
        "run_id": run_id,
        "status": "complete",
        "scope": request.scope,
        "checked_at": evidence["checked_at"],
        "findings": findings,
        "external": external,
        "evidence_retention": "persisted_in_audit_store",
    }


def diagnostic_evidence(run_id: str) -> dict[str, Any] | None:
    """The stored evidence for a diagnostic run, or None when it is not held."""
    return safe_platform_state.get_evidence_for_run(run_id)


@router.get("/diagnostics/runs/{run_id}")
async def diagnostics_run(run_id: str, _: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """Retrieve a diagnostic run by the id run_diagnostics returned."""
    evidence = diagnostic_evidence(run_id)
    if evidence is None:
        raise HTTPException(
            status_code=404,
            detail=(
                f"No diagnostic evidence for run {run_id}. Runs are retained for the "
                f"most recent {_EVIDENCE_LIMIT} diagnostics."
            ),
        )
    return {"evidence": copy.deepcopy(evidence), "retention_limit": _EVIDENCE_LIMIT}


@router.get("/diagnostics/graph")
async def diagnostics_graph(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    nodes = [
        {"id": "frontend", "label": "Frontend", "state": "observable"},
        {"id": "api", "label": "FastAPI", "state": "observable"},
        {"id": "brain", "label": "Decision Brain", "state": "observable"},
        {
            "id": "models",
            "label": "Model Router",
            "state": "pending_health_check" if safe_platform_state.get_routes() else "unconfigured",
        },
        {"id": "data", "label": "Market Data", "state": "observable"},
        {"id": "risk", "label": "Risk Gates", "state": "fail_closed"},
        {"id": "sandbox", "label": "Restricted Sandbox", "state": "paper_only"},
        {"id": "connectors", "label": "External Connectors", "state": "scoped"},
    ]
    edges = [
        {"from": "frontend", "to": "api", "relationship": "requests"},
        {"from": "api", "to": "brain", "relationship": "delegates"},
        {"from": "brain", "to": "models", "relationship": "routes"},
        {"from": "brain", "to": "data", "relationship": "observes"},
        {"from": "brain", "to": "risk", "relationship": "must_pass"},
        {"from": "brain", "to": "sandbox", "relationship": "simulates"},
        {"from": "brain", "to": "connectors", "relationship": "authorized_read_only"},
    ]
    return {
        "status": "read_only",
        "nodes": nodes,
        "edges": edges,
        "live_mutations": False,
        "generated_at": datetime.now(UTC).isoformat(),
    }


@router.post("/proposals")
async def create_proposal(request: ProposalRequest, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    await _enforce_rate_limit(user)
    proposal = {
        "id": _id("proposal", [user.sub, request.title, request.changes]),
        "title": request.title,
        "kind": request.kind,
        "scope": request.scope,
        "reason": request.reason,
        "changes": request.changes,
        "evidence_ids": request.evidence_ids,
        "rollback_plan": request.rollback_plan,
        "status": "pending",
        "created_by": user.sub,
        "created_at": datetime.now(UTC).isoformat(),
        "expires_at": (datetime.now(UTC) + timedelta(hours=24)).isoformat(),
        "rollback": {"required": True, "checkpoint": "created-before-apply", "automatic": True},
        "required_approvals": 2 if request.kind in {"repair", "upgrade"} else 1,
    }
    with _persisted():
        safe_platform_state.add_proposal(proposal, user.sub)
    return {"proposal": copy.deepcopy(proposal), "message": "Proposal created. No change has been applied."}


@router.post("/upgrades/propose")
async def propose_upgrade(request: UpgradeRequest, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    await _enforce_rate_limit(user)
    proposal = {
        "id": _id("upgrade", [user.sub, request.component, request.target]),
        "title": f"Upgrade {request.component} to {request.target}",
        "kind": "upgrade",
        "scope": request.component,
        "reason": "Versioned upgrade requires compatibility and migration review",
        "changes": {
            "target": request.target,
            "compatibility_checks": request.compatibility_checks,
            "migration_plan": request.migration_plan,
        },
        "evidence_ids": [],
        "rollback_plan": "Restore previous version from checkpoint and rerun compatibility gates.",
        "status": "pending",
        "created_by": user.sub,
        "created_at": datetime.now(UTC).isoformat(),
        "expires_at": (datetime.now(UTC) + timedelta(hours=24)).isoformat(),
        "required_approvals": 2,
        "rollback": {"required": True, "automatic_on_failed_health_gate": True},
    }
    safe_platform_state.add_proposal(proposal, user.sub)
    return {
        "proposal": copy.deepcopy(proposal),
        "message": "Upgrade proposal created. Compatibility checks and human approvals are required before any execution.",
    }


@router.get("/proposals")
async def proposals(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    return {"items": list(reversed(copy.deepcopy(safe_platform_state.get_proposals()))), "approval_required": True}


@router.post("/approvals")
async def decide_approval(request: ApprovalRequest, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    await _enforce_rate_limit(user)
    proposals = safe_platform_state.get_proposals()
    proposal = next((p for p in proposals if p["id"] == request.proposal_id), None)
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if proposal["status"] != "pending":
        raise HTTPException(status_code=409, detail="Proposal is no longer pending")
    # An approval window belongs to a change. Machine-raised observations
    # (F-96) carry no `expires_at` -- `watchers._raise_proposal` sets none -- and
    # reading the missing key here answered 500 for every machine-raised row on
    # the deployment instead of letting a person acknowledge or dismiss it.
    expires_raw = proposal.get("expires_at")
    if expires_raw is not None and datetime.fromisoformat(expires_raw) <= datetime.now(UTC):
        safe_platform_state.update_proposal(request.proposal_id, {"status": "expired"}, user.sub)
        raise HTTPException(status_code=409, detail="Proposal approval window has expired")
    if any(
        a["proposal_id"] == request.proposal_id and a["approver"] == user.sub
        for a in safe_platform_state.get_approvals_for_proposal(request.proposal_id)
    ):
        raise HTTPException(status_code=409, detail="This approver has already decided on the proposal")
    decision = {
        "proposal_id": request.proposal_id,
        "approver": user.sub,
        "approver_role": getattr(user, "role", "") or "",
        "decision": request.decision,
        "reason": request.reason,
        "created_at": datetime.now(UTC).isoformat(),
    }
    with _persisted():
        safe_platform_state.add_approval(decision, user.sub)
    if request.decision == "reject":
        safe_platform_state.update_proposal(request.proposal_id, {"status": "rejected"}, user.sub)
    elif proposal.get("kind") == "observation":
        # An observation's approval is an acknowledgement: a person looked at
        # it (F-96). There is nothing to execute, so no quorum is computed and
        # no `approved_pending_execution` is ever implied.
        safe_platform_state.update_proposal(request.proposal_id, {"status": "acknowledged"}, user.sub)
    else:
        decisions = safe_platform_state.get_approvals_for_proposal(request.proposal_id)
        # Quorum rule (plan Part 1B.2). The rule itself lives in
        # ai/policy/roles.py:quorum -- one definition, multiple callers.
        verdict = quorum(decisions, kind=proposal["kind"], required=proposal.get("required_approvals", 2))
        if verdict.met:
            safe_platform_state.update_proposal(request.proposal_id, {"status": "approved_pending_execution"}, user.sub)
        elif verdict.needs_superadmin and not verdict.has_superadmin:
            safe_platform_state.update_proposal(
                request.proposal_id, {"quorum_pending": "awaiting_superadmin_approval"}, user.sub
            )
    proposals = safe_platform_state.get_proposals()
    updated = next((p for p in proposals if p["id"] == request.proposal_id), None)
    return {
        "proposal": copy.deepcopy(updated),
        "decision": decision,
        "message": "Approval recorded. Execution remains separately gated.",
    }


@router.post("/proposals/{proposal_id}/checkpoint")
async def create_proposal_checkpoint(proposal_id: str, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    proposals = safe_platform_state.get_proposals()
    proposal = next((p for p in proposals if p["id"] == proposal_id), None)
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if (_refusal := _observation_refusal(proposal)) is not None:
        raise HTTPException(status_code=409, detail=f"{_refusal}: there is no state to checkpoint.")
    checkpoint = {
        "id": _id("checkpoint", [proposal_id, datetime.now(UTC).isoformat()]),
        "proposal_id": proposal_id,
        "status": "ready",
        "scope": proposal["scope"],
        "captured_at": datetime.now(UTC).isoformat(),
        "captured_by": user.sub,
        "restore_target": "last-known-good",
        "live_mutation": False,
    }
    safe_platform_state.update_proposal(
        proposal_id,
        {
            "checkpoints": list(proposal.get("checkpoints", [])) + [checkpoint],
        },
        user.sub,
    )
    return {"checkpoint": checkpoint, "message": "Checkpoint recorded before any restricted execution."}


def _validation_status(checks: dict[str, bool], environment: str) -> str:
    """The verdict follows the checks, never the environment name.

    Canary still requires paper to have passed first -- that ordering was
    correct and is kept -- but it is now an additional constraint on a real
    result rather than the whole of it.
    """
    if not all(checks.values()):
        failed = ", ".join(name for name, ok in checks.items() if not ok)
        return f"failed:{failed}"
    if environment == "canary":
        return "blocked_until_paper_passes"
    return "passed"


@router.post("/proposals/validate")
async def validate_proposal(request: ValidationRequest, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    proposals = safe_platform_state.get_proposals()
    proposal = next((p for p in proposals if p["id"] == request.proposal_id), None)
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if (_refusal := _observation_refusal(proposal)) is not None:
        raise HTTPException(
            status_code=409,
            detail=f"{_refusal}: there is nothing to validate. Decide it or dismiss it.",
        )
    if proposal["status"] not in {"pending", "approved_pending_execution"}:
        raise HTTPException(status_code=409, detail="Proposal is not eligible for validation")
    expires_raw = proposal.get("expires_at")
    if expires_raw is None:
        raise HTTPException(
            status_code=409,
            detail="Proposal has no approval window recorded, so it cannot be validated or executed.",
        )
    if datetime.fromisoformat(expires_raw) <= datetime.now(UTC):
        safe_platform_state.update_proposal(request.proposal_id, {"status": "expired"}, user.sub)
        raise HTTPException(status_code=409, detail="Proposal validation window has expired")
    if request.environment == "canary" and not proposal.get("checkpoints"):
        raise HTTPException(status_code=409, detail="A last-known-good checkpoint is required before canary validation")
    # Every value here is an observation. Three of them used to be the literal
    # True, and the verdict was an expression over the environment *name*, so
    # this endpoint could not say no -- while execute_proposal required "a
    # passed validation in the selected environment" from it.
    checks = {
        "secrets_redacted": _changes_are_redacted(proposal.get("changes", {}) or {}),
        "live_trading_disabled": _live_trading_is_disabled(),
        "rollback_checkpoint_planned": _rollback_plan_is_real(proposal),
        "checkpoint_present": bool(proposal.get("checkpoints")),
        "human_approval_present": proposal["status"] == "approved_pending_execution",
        # Task 11: promotion to canary additionally requires a passing eval
        # score. Fail-closed -- no report refuses.
        "eval_gate_passed": _eval_gate_allows(request.environment)[0],
    }
    validation = {
        "id": _id("validation", [request.proposal_id, request.environment]),
        "proposal_id": request.proposal_id,
        "environment": request.environment,
        "status": _validation_status(checks, request.environment),
        "checks": checks,
        "validated_by": user.sub,
        "validated_at": datetime.now(UTC).isoformat(),
    }
    safe_platform_state.update_proposal(
        request.proposal_id,
        {
            "validations": list(proposal.get("validations", [])) + [validation],
        },
        user.sub,
    )
    return {"validation": validation, "message": "Validation completed without applying the proposal."}


@router.post("/proposals/execute")
async def execute_proposal(
    request: ProposalExecutionRequest, user: TokenPayload = Depends(_superadmin_2fa)
) -> dict[str, Any]:
    proposals = safe_platform_state.get_proposals()
    proposal = next((p for p in proposals if p["id"] == request.proposal_id), None)
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if (_refusal := _observation_refusal(proposal)) is not None:
        raise HTTPException(status_code=409, detail=f"{_refusal}: there is nothing to execute.")
    if proposal["status"] != "approved_pending_execution":
        raise HTTPException(status_code=409, detail="Proposal requires the required human approvals")
    expires_raw = proposal.get("expires_at")
    if expires_raw is None:
        raise HTTPException(
            status_code=409, detail="Proposal has no approval window recorded, so it cannot be executed."
        )
    if datetime.fromisoformat(expires_raw) <= datetime.now(UTC):
        safe_platform_state.update_proposal(request.proposal_id, {"status": "expired"}, user.sub)
        raise HTTPException(status_code=409, detail="Proposal approval window has expired")
    if request.confirmation != "EXECUTE APPROVED PROPOSAL":
        raise HTTPException(status_code=400, detail="Explicit execution confirmation is required")
    if not proposal.get("checkpoints"):
        raise HTTPException(status_code=409, detail="Proposal requires a checkpoint before execution")
    validations = [
        item
        for item in proposal.get("validations", [])
        if item["environment"] == request.environment and item["status"] == "passed"
    ]
    if not validations:
        raise HTTPException(status_code=409, detail="Proposal requires a passed validation in the selected environment")
    execution = {
        "id": _id("proposal-execution", [request.proposal_id, request.environment, datetime.now(UTC).isoformat()]),
        "proposal_id": request.proposal_id,
        "environment": request.environment,
        "status": "simulated_no_side_effect",
        "checkpoint": proposal["checkpoints"][-1]["id"],
        "rollback_ready": True,
        "live_mutation": False,
        "executed_by": user.sub,
        "executed_at": datetime.now(UTC).isoformat(),
    }
    safe_platform_state.update_proposal(
        request.proposal_id,
        {
            "status": "executed_reviewable_simulation",
            "last_execution": execution,
        },
        user.sub,
    )
    updated = next((p for p in safe_platform_state.get_proposals() if p["id"] == request.proposal_id), None)
    return {
        "proposal": copy.deepcopy(updated),
        "execution": execution,
        "message": "Proposal simulation completed; no production, live trading, credentials, or security controls were mutated.",
    }


@router.post("/proposals/{proposal_id}/rollback")
async def rollback_proposal(proposal_id: str, user: TokenPayload = Depends(_superadmin_2fa)) -> dict[str, Any]:
    proposals = safe_platform_state.get_proposals()
    proposal = next((p for p in proposals if p["id"] == proposal_id), None)
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if (_refusal := _observation_refusal(proposal)) is not None:
        raise HTTPException(status_code=409, detail=f"{_refusal}: there is nothing to roll back.")
    if proposal["status"] not in {"pending", "approved_pending_execution", "executed_reviewable_simulation"}:
        raise HTTPException(status_code=409, detail="Proposal is not eligible for rollback")
    if not proposal.get("checkpoints"):
        raise HTTPException(status_code=409, detail="Rollback requires a recorded checkpoint")
    safe_platform_state.update_proposal(
        proposal_id,
        {
            "status": "rollback_requested",
            "rollback_requested_by": user.sub,
            "rollback_requested_at": datetime.now(UTC).isoformat(),
            "rollback_checkpoint": proposal["checkpoints"][-1]["id"],
        },
        user.sub,
    )
    updated = next((p for p in safe_platform_state.get_proposals() if p["id"] == proposal_id), None)
    return {
        "proposal": copy.deepcopy(updated),
        "message": "Rollback recorded for the restricted change runner; no live mutation was performed.",
    }


@router.get("/integrations")
async def integrations(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    return {
        "items": copy.deepcopy(safe_platform_state.get_integrations()),
        "secret_values": "never_returned",
        "external_access": "allowlisted_and_scope_limited",
    }


@router.post("/integrations/action")
async def integration_action(
    request: IntegrationAction, user: TokenPayload = Depends(_superadmin_2fa)
) -> dict[str, Any]:
    await _enforce_rate_limit(user)
    item = safe_platform_state.get_integration(request.integration_id)
    if not item:
        raise HTTPException(status_code=404, detail="Integration not found")
    if request.action == "authorize":
        item["status"] = "authorization_required"
        item["requested_scopes"] = sorted(set(request.scopes))
        message = (
            "Authorization must complete through the managed connector flow; no token was accepted from this request."
        )
    elif request.action == "revoke":
        item["status"] = "revoked"
        message = "Connector marked revoked. Server-side token access is denied until reauthorized."
    elif request.action == "rotate":
        item["status"] = "rotation_required"
        message = "Rotation requested through the provider; secret values remain server-only."
    else:
        message = "Health probe recorded as pending provider verification."
    safe_platform_state.update_integration(
        request.integration_id,
        {
            "last_action": {
                "action": request.action,
                "reason": request.reason,
                "actor": user.sub,
                "at": datetime.now(UTC).isoformat(),
            },
            **{
                k: v
                for k, v in item.items()
                if k not in {"secret", "token_value", "access_token", "refresh_token", "last_action"}
            },
        },
        user.sub,
    )
    updated = safe_platform_state.get_integration(request.integration_id)
    return {
        "integration": {
            key: value
            for key, value in copy.deepcopy(updated).items()
            if key not in {"secret", "token_value", "access_token", "refresh_token"}
        },
        "message": message,
    }


@router.get("/schedules")
async def schedules(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """Every recurring task, whether it is on, and whether it spends.

    BOPS row 11's remaining half: the per-schedule decision was already enforced
    by each loop (off unless set, one interval late, ceiling consulted), but an
    operator could not see the set of them in one place — so "which of these am I
    paying for?" needed eight files. `ai/schedules.py` reports rather than
    schedules; a second scheduler would be a second place for a loop to live.
    """
    from ai.schedules import inventory

    return inventory()


@router.get("/chat/capabilities")
async def chat_capabilities(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """What the chat can actually do, asked of the things that do it.

    `images` used to be absent, which left the workbench free to imply that a
    "draw me a chart" prompt produced a picture. It produces text and a chart
    the page draws from platform data; text-to-image is not built. The answer is
    computed from the built adapters (BOPS row 12), so it cannot drift from what
    the gateway would actually do.
    """
    from ai.assistant.routing import image_generation_status, routing_status

    try:
        images = image_generation_status()
    except Exception as exc:  # a capability read must never fail the page
        images = {"available": False, "providers": [], "detail": f"image capability unreadable ({type(exc).__name__})"}
    try:
        vision = dict(routing_status().get("vision") or {})
    except Exception as exc:
        vision = {"available": False, "detail": f"vision routing unreadable ({type(exc).__name__})"}

    return {
        "streaming": True,
        "voice": "available_if_configured",
        "delegation": True,
        "citations": True,
        "tool_trace": True,
        "external_research": "connector_required",
        "dangerous_actions": "human_approval_required",
        "images": {
            "understanding": vision,
            "generation": images,
            "editing": {
                "available": False,
                "detail": (
                    "Editing an attached image needs a model that returns an image; "
                    "no configured adapter does. Reading one is supported."
                ),
            },
        },
    }


__all__ = ["router"]
