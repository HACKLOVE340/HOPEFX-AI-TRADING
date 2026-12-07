# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
api/brain.py
============
AI Strategy Generator endpoints.

Routes
------
POST /api/brain/generate-strategy  — prompt → generated strategy code + backtest
POST /api/brain/deploy-strategy    — deploy generated strategy to paper trading
POST /api/brain/chat               — free-form chat with the trading assistant
"""

from __future__ import annotations

import logging
import asyncio
import os
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone as _tz
from typing import Literal, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from api.auth import TokenPayload, get_current_user, require_role
from core.ai_quota import ai_quota

from strategies.strategy_execution_boundary import ExecutionScope

logger = logging.getLogger(__name__)


def _activation_scope() -> ExecutionScope:
    """The scope this deployment actually activates at.

    Derived from BROKER_TYPE rather than defaulted. The gate this feeds
    (`StrategyExecutionBoundary`) previously took `ExecutionScope.RESEARCH` as
    its default and short-circuited every check on it, so activation happened
    under a scope no caller had chosen. Choosing here means the claim matches
    what the registry then does -- it sets StrategyState.ACTIVE either way.
    """
    return ExecutionScope.PAPER if os.getenv("BROKER_TYPE", "paper").strip().lower() == "paper" else ExecutionScope.LIVE


router = APIRouter(prefix="/api/brain", tags=["AI Brain"])

# Small epsilon to prevent division by zero in RSI calculation when avg_loss == 0
_RSI_EPSILON = 1e-9


# ── Helpers ───────────────────────────────────────────────────────────────────


def _detect_llm_backend() -> tuple[str | None, str | None]:
    """
    Auto-detect the configured LLM backend from environment variables.

    Returns (backend, api_key) where backend is "anthropic" | "openai" | None.
    Explicit LLM_BACKEND env var takes precedence; otherwise whichever key is set.
    """
    explicit = os.getenv("LLM_BACKEND", "").lower()
    anthropic_key = os.getenv("ANTHROPIC_API_KEY", "")
    openai_key = os.getenv("OPENAI_API_KEY", "")

    if explicit == "anthropic" and anthropic_key:
        return "anthropic", anthropic_key
    if explicit == "openai" and openai_key:
        return "openai", openai_key

    # Auto-detect: prefer Anthropic when both are set
    if anthropic_key:
        return "anthropic", anthropic_key
    if openai_key:
        return "openai", openai_key

    return None, None


_NO_BACKEND_DETAIL = (
    "No LLM backend configured. Set ANTHROPIC_API_KEY, OPENAI_API_KEY, GOOGLE_API_KEY, or run a local "
    "model with Ollama (OLLAMA_BASE_URL, or LOCAL_MODEL_AUTOSTART=true)."
)


def _configured_primary() -> Any:
    """The operator-configured primary leg, or None when unset/unreadable.

    Never fatal: a config-store problem must degrade to the environment
    defaults below, not take the LLM endpoints down.
    """
    try:
        from ai.gateway.chain import resolve_chain

        return resolve_chain("reasoning")[0]
    except Exception as exc:  # a settings read must not break inference
        logger.debug("brain: could not resolve the configured model chain: %s", exc)
        return None


def _detect_llm_runtime() -> tuple[str | None, str | None]:
    """Return (backend, model) for the raw-LLM endpoints below.

    This is the display/config-safe counterpart to ``_detect_llm_backend()``,
    which returns (backend, api_key). The two were conflated once — health,
    complete and embed unpacked the tuple as (backend, model), which sent the
    raw API key to the browser as the "model" field and passed it as the model
    name on OpenAI calls. Never return a secret from this function.

    Ollama is a fallback for local deployments: used only when neither cloud
    key is set but OLLAMA_BASE_URL is configured.
    """
    backend, _api_key = _detect_llm_backend()

    # The superadmin's configured primary wins when it names the backend we
    # actually have credentials for. Before this, Platform Configuration's
    # provider/model fields were written to the config store and read by
    # nothing -- an operator could set them, save, and change nothing (D8).
    # `_detect_llm_backend` stays as the credential-driven bootstrap: it decides
    # which backend is *reachable*, and the chain decides which model on it.
    configured = _configured_primary()
    if configured is not None and configured.provider == backend:
        return backend, configured.model

    if backend == "anthropic":
        return "anthropic", os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6")
    if backend == "openai":
        return "openai", os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    if os.getenv("OLLAMA_BASE_URL"):
        return "ollama", os.getenv("OLLAMA_MODEL", "llama3")
    return None, None


# ── Models ────────────────────────────────────────────────────────────────────


class GenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=5, max_length=2000)
    symbol: str = Field("XAU_USD")
    timeframe: str = Field("H1")
    candle_count: int = Field(500, ge=100, le=2000)


class BacktestSummary(BaseModel):
    total_return_pct: float
    sharpe_ratio: float
    max_drawdown_pct: float
    win_rate: float
    total_trades: int


class GenerateResponse(BaseModel):
    success: bool
    strategy_name: str
    strategy_code: str
    backtest: BacktestSummary | None
    iterations: int
    error: str | None = None
    #: "executed" (sandbox-compiled, backtested when candles were available) or
    #: "static_only" (checked without running: model-written code execution is
    #: off). Absent on older responses.
    execution: str | None = None
    #: What the user must know about this strategy — e.g. that it was not run.
    notice: str | None = None
    #: Which vendor/model wrote it. The chain decides.
    provider: str | None = None
    model: str | None = None


class DeployRequest(BaseModel):
    strategy_name: str
    strategy_code: str
    symbol: str = "XAU_USD"
    timeframe: str = "H1"
    mode: Literal["paper", "live"] = "paper"


class DeployResponse(BaseModel):
    success: bool
    message: str
    strategy_id: str | None = None
    status: str | None = None
    validation_errors: list[str] | None = None
    #: The dry run this deployment was admitted (or refused) on — §A24. Present
    #: whenever one ran: reason code, metrics, data provenance, source sha256.
    dry_run: dict | None = None


class ChatImage(BaseModel):
    """One attached image. `data_b64` may be plain base64 or a `data:` URL."""

    media_type: str = Field("", max_length=64)
    data_b64: str = Field(..., min_length=1, max_length=7_200_000)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    # A label for ONE of this user's conversations — a tab, a thread. It is not
    # an identity and cannot select another user's history: the conversation key
    # is (authenticated sub, this label). Deliberately no user/user_id/sub field
    # here; an identity in the body is an identity the caller chooses.
    session_id: str | None = Field(default=None, max_length=64)
    #: Up to 4 images, routed to the vision chain.
    images: list[ChatImage] = Field(default_factory=list, max_length=4)


class ChatResponse(BaseModel):
    reply: str
    provider: str | None = None
    model: str | None = None
    mode: str = "model"
    grounded: bool = False
    notice: str | None = None
    images_seen: bool | None = None
    #: Read-only lookups made this turn, as the user: [{tool, ok, data, error}].
    tools: list[dict] = Field(default_factory=list)
    experience_event_id: str | None = None


# ── Strategy-generation gate (§A23) ───────────────────────────────────────────

#: The plan the AI Strategy tab (`/ai-workspace?tab=strategy`) is sold at (`frontend/src/components/sidebar/navConfig.ts`).
#: The route required role `admin` until 2026-10-02, so a paying professional
#: trader opened the page and every generation answered 403.
_STRATEGY_PLAN = "professional"

#: Quota units one generation consumes. A generation is up to
#: `LLMAgent.max_iterations` (3) model calls; charging 1 would let it cost three
#: times a chat turn while counting the same. Shares the `chat` bucket so chat
#: and generation draw on ONE daily allowance — "don't drain the account" is a
#: per-person total, not a per-feature one.
_STRATEGY_QUOTA_UNITS = 3
_STRATEGY_QUOTA_BUCKET = "chat"


def _strategy_generation_gate() -> Any:
    """Plan first, then quota: a refused plan must not consume quota units.

    Admin and superadmin pass both (``require_plan`` and ``ai_quota`` exempt
    them, as on every other AI route).
    """
    from monetization.subscription import require_plan

    plan_dep = require_plan(_STRATEGY_PLAN)
    quota_dep = ai_quota(cost=_STRATEGY_QUOTA_UNITS, feature=_STRATEGY_QUOTA_BUCKET)

    async def _gate(user: TokenPayload = Depends(plan_dep)) -> TokenPayload:
        return await quota_dep(user)

    return _gate


_require_strategy_generation = _strategy_generation_gate()


def _audit_strategy_request(user: TokenPayload, req: GenerateRequest, *, outcome: str, **fields: Any) -> None:
    """One compliance-chain entry per generation request: who, model, cost, outcome.

    Written through `ComplianceManager.log_ai_strategy_request` — the same
    single hash-chain writer the gateway's per-call records use — so there is
    one sequence. The prompt is fingerprinted, never stored. A missing or
    failing writer is logged at ERROR: an audit failure must not fail the
    request, and must not be silent either.
    """
    from ai.gateway.audit import prompt_fingerprint
    from core.app_state import app_state

    data = {
        "chain_role": "reasoning",
        "outcome": outcome,
        "symbol": req.symbol,
        "timeframe": req.timeframe,
        "prompt_sha256": prompt_fingerprint(req.prompt),
        "provider": fields.get("provider"),
        "model": fields.get("model"),
        "cost_usd": round(float(fields.get("cost_usd") or 0.0), 6),
        "model_calls": int(fields.get("model_calls") or 0),
        "iterations": int(fields.get("iterations") or 0),
        "execution": fields.get("execution"),
        "detail": fields.get("detail"),
    }
    logger.info("AI_STRATEGY request actor=%s %s", user.sub, data)
    writer = getattr(getattr(app_state, "compliance_manager", None), "log_ai_strategy_request", None)
    if writer is None:
        logger.error(
            "AI_STRATEGY request NOT in the durable audit chain (no compliance manager): actor=%s outcome=%s",
            user.sub,
            outcome,
        )
        return
    try:
        writer(user.sub, data)
    except Exception:
        logger.exception("AI_STRATEGY audit write FAILED: actor=%s outcome=%s", user.sub, outcome)


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.post("/generate-strategy", response_model=GenerateResponse)
async def generate_strategy(
    req: GenerateRequest,
    user: TokenPayload = Depends(_require_strategy_generation),
) -> GenerateResponse:
    """
    Generate a trading strategy from a plain-English prompt.

    Uses brain.llm_agent.LLMAgent routed by the gateway's chain — the same
    chain AI Core edits — so any configured model can write the strategy:
    Anthropic, OpenAI, Google, an OpenAI-compatible vendor, or a local Ollama
    model, with fall-through when one fails.

    This used to require ANTHROPIC_API_KEY or OPENAI_API_KEY specifically and
    503 otherwise, and on success-path deployments still produced nothing: with
    model-code execution off (the safe default) every attempt was "a compile
    error" and the response carried no code. The execution gate stays shut;
    the generated code is now checked statically and returned, labelled as
    unexecuted (`execution="static_only"`).

    Requires the ``professional`` plan (admins bypass), the per-user daily AI
    quota (3 units), and headroom under the caller's gateway spend ceiling —
    every call is billed to the caller's ``sub``. Until 2026-10-02 this
    required role ``admin`` while the page was sold at ``professional`` (§A23).
    Each request writes one compliance-chain audit entry.
    """
    from ai.assistant import routing
    from ai.gateway import budget

    if not await asyncio.to_thread(routing.can_answer, "reasoning"):
        detail = (await asyncio.to_thread(routing.routing_status)).get("detail") or routing.NO_MODEL_HELP
        _audit_strategy_request(user, req, outcome="refused_no_model", detail=str(detail)[:200])
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"No AI model can generate a strategy right now. {detail}",
        )

    # The gateway checks this before every call too; checking once up front
    # turns "three attempts that each fail on budget" into one clear refusal.
    allowed, reason = budget.check(user.sub)
    if not allowed:
        _audit_strategy_request(user, req, outcome="refused_budget", detail=reason)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"AI spend limit reached — {reason}",
        )

    agent = None
    try:
        from brain.llm_agent import LLMAgent

        agent = LLMAgent(backend="gateway", candle_fetcher=_strategy_candle_fetcher(), operator=user.sub)
        result = await agent.generate_strategy(
            prompt=req.prompt,
            symbol=req.symbol,
            timeframe=req.timeframe,
            candle_count=req.candle_count,
        )

        bt = None
        if result.backtest and result.backtest.error is None:
            bt = BacktestSummary(
                total_return_pct=round(result.backtest.total_return * 100, 4),
                sharpe_ratio=round(result.backtest.sharpe, 4),
                max_drawdown_pct=round(result.backtest.max_drawdown * 100, 4),
                win_rate=round(result.backtest.win_rate, 4),
                total_trades=result.backtest.trades,
            )

        response = GenerateResponse(
            success=result.success,
            strategy_name=result.strategy_name,
            strategy_code=result.strategy_code,
            backtest=bt,
            iterations=result.iterations,
            error=result.error,
            execution=getattr(result, "execution", None),
            notice=getattr(result, "notice", None),
            provider=getattr(result, "served_by", None),
            model=getattr(result, "served_model", None),
        )

        # Persist to strategy history whenever there is code to keep — a
        # strategy that missed its Sharpe target is still the user's work.
        if result.strategy_code and result.strategy_name:
            try:
                import uuid as _uuid
                from datetime import datetime as _dt, timezone as _tz

                strategies = _load_strategies(user.sub)
                strategies.append(
                    {
                        "strategy_id": f"ai_{_uuid.uuid4().hex[:8]}",
                        "strategy_name": result.strategy_name,
                        "symbol": req.symbol,
                        "timeframe": req.timeframe,
                        "created_at": _dt.now(_tz.utc).isoformat(),
                        "status": "draft",
                        "backtest": bt.model_dump() if bt else None,
                        "strategy_code": result.strategy_code,
                        "execution": getattr(result, "execution", None),
                        "provider": getattr(result, "served_by", None),
                    }
                )
                _save_strategies(user.sub, strategies[-50:])  # keep last 50
            except Exception as _save_exc:
                logger.debug("strategy history save: %s", _save_exc)

        _audit_strategy_request(
            user,
            req,
            outcome="generated" if result.success else "failed",
            provider=response.provider,
            model=response.model,
            cost_usd=getattr(agent, "spent_usd", 0.0),
            model_calls=getattr(agent, "model_calls", 0),
            iterations=result.iterations,
            execution=response.execution,
            detail=(result.error or None) and str(result.error)[:200],
        )
        return response
    except Exception as exc:
        logger.warning("LLM agent error: %s", exc, exc_info=True)
        _audit_strategy_request(
            user,
            req,
            outcome="error",
            cost_usd=getattr(agent, "spent_usd", 0.0),
            model_calls=getattr(agent, "model_calls", 0),
            detail=type(exc).__name__,
        )
        return GenerateResponse(
            success=False,
            strategy_name="",
            strategy_code="",
            backtest=None,
            iterations=0,
            error="Strategy generation failed — check server logs",
        )


def _strategy_candle_fetcher() -> Any:
    """Live candles for the generator's backtest, or None when there are none.

    Read from the same source `/api/brain/analyze` uses. No substitute series:
    backtesting an H1 strategy on a different timeframe's bars produces a
    Sharpe that measures nothing, so with no live bars the generator simply
    reports that it did not backtest. Only consulted when model-code execution
    is enabled — with it off nothing is run at all.
    """

    async def _fetch(symbol: str, timeframe: str, count: int) -> list[dict]:
        from core.app_state import app_state

        nuclear = getattr(app_state, "nuclear_streamer", None)
        if nuclear is None or not hasattr(nuclear, "get_ohlcv"):
            return []
        candles = nuclear.get_ohlcv(symbol, timeframe, count) or []
        return [dict(c) for c in candles if isinstance(c, dict) and "close" in c]

    return _fetch


@router.post("/deploy-strategy", response_model=DeployResponse)
async def deploy_strategy(
    req: DeployRequest,
    user: TokenPayload = Depends(require_role("admin")),
) -> DeployResponse:
    """
    Deploy a generated strategy to paper/live trading.

    Registers the strategy source with the DynamicStrategyRegistry — which
    AST-safety-validates and compiles it in an isolated namespace — and then
    activates it so it is actually available for live signal generation. This
    performs a real, verifiable deployment: on success the returned
    ``strategy_id`` is the registry version_id and the strategy is ACTIVE.

    If validation/compilation fails, an HONEST ``success=False`` response is
    returned with the validation errors — never a false "deployed" claim.

    **No code goes live without a passing dry run (§A24).** Registration runs
    ``backtesting.strategy_dry_run`` on the exact submitted source BEFORE it is
    executed in this process: compiled through the registry's own namespace in
    the shared sandbox and backtested on held-out bars. A strategy that raises,
    never trades, loses money after costs, breaches the drawdown ceiling,
    times out, or could not be dry-run at all is refused with
    ``status="dry_run_failed"`` and the report. This holds whatever
    ``LLM_CODE_EXECUTION_ENABLED`` says — that flag governs the generator.

    Requires: role >= 'admin' (deploys to live trading infrastructure).
    """
    if not req.strategy_code.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="strategy_code is empty",
        )

    try:
        from strategies.dynamic_registry import DryRunRefused, get_dynamic_registry
    except Exception as exc:
        # Registry unavailable — do NOT claim a deployment happened.
        logger.warning("Deploy: dynamic registry import failed: %s", exc, exc_info=True)
        return DeployResponse(
            success=False,
            message="Deployment infrastructure unavailable — strategy was NOT deployed. Check server logs.",
            status="unavailable",
        )

    registry = get_dynamic_registry()

    requested_scope = ExecutionScope(req.mode)
    actual_scope = _activation_scope()
    if requested_scope is not actual_scope:
        return DeployResponse(
            success=False,
            message=(
                f"Requested {req.mode} activation does not match this deployment's "
                f"{actual_scope.value} broker mode. Nothing was activated."
            ),
            status="mode_mismatch",
        )

    # Phase 1: register (AST safety validation + isolated compilation).
    try:
        version_id = await registry.register_strategy(
            name=req.strategy_name,
            source_code=req.strategy_code,
            symbol=req.symbol,
            timeframe=req.timeframe,
            author_id=user.sub,
        )
    except DryRunRefused as refused:
        report = refused.report
        logger.warning(
            "Deploy: strategy '%s' REFUSED by its dry run (%s): %s",
            req.strategy_name,
            report.reason_code,
            report.reason,
        )
        return DeployResponse(
            success=False,
            message=(
                f"Strategy '{req.strategy_name}' was NOT deployed: its dry run did not pass "
                f"({report.reason_code}). {report.reason}"
            ),
            status="dry_run_failed",
            validation_errors=[report.reason, *list(report.errors)[:5]],
            dry_run=report.to_dict(),
        )
    except ValueError as verr:
        # Validation/compilation rejected the strategy — return an honest failure
        # rather than pretending it deployed.
        logger.info("Deploy: strategy '%s' rejected by registry: %s", req.strategy_name, verr)
        return DeployResponse(
            success=False,
            message=f"Strategy '{req.strategy_name}' failed validation and was NOT deployed.",
            status="validation_failed",
            validation_errors=[str(verr)],
        )
    except Exception as exc:
        logger.warning("Deploy: registration error: %s", exc, exc_info=True)
        return DeployResponse(
            success=False,
            message="Deploy failed during registration — strategy was NOT deployed. Check server logs.",
            status="error",
        )

    # Phase 2: activate (atomic swap into the live active strategy set).
    try:
        await registry.activate_strategy(scope=actual_scope, version_id=version_id)
    except Exception as exc:
        # Registered/validated but activation failed — be honest about the
        # partial state instead of reporting a successful deploy.
        logger.warning("Deploy: activation error for %s: %s", version_id, exc, exc_info=True)
        return DeployResponse(
            success=False,
            message=(
                f"Strategy '{req.strategy_name}' validated and registered but activation FAILED — "
                "it is NOT active for execution. Check validation/approval logs."
            ),
            strategy_id=version_id,
            status="validated_not_activated",
        )

    version = registry._versions.get(version_id)
    dry_run = getattr(version, "dry_run", None)
    logger.info("Deployed AI strategy %s (version %s) to %s mode", req.strategy_name, version_id, req.mode)
    return DeployResponse(
        success=True,
        message=(
            f"Strategy '{req.strategy_name}' passed its dry run and is active for {req.mode} execution. "
            "Paper activation is an evidence-gathering experiment, not live approval. "
            f"Dry run: {dry_run.get('reason') if dry_run else 'n/a'}"
        ),
        strategy_id=version_id,
        status="active",
        dry_run=dry_run,
    )


def _keyless_chat_reply(message: str) -> str:
    """The platform answering from its own reference when no model can.

    This used to be a rule table that sent users to a "Risk page", a
    "Positions page", "Markets → XAUUSD" and "Brain → Generate Strategy" —
    none of which exist in the app — and told them only about Anthropic and
    OpenAI keys. It now answers from the curated platform facts and the page
    catalogue derived from the app's own navigation, so every page it names is
    real, and it names every way to get a model, including the local one.
    """
    from ai.assistant.routing import NO_MODEL_HELP
    from ai.assistant.service import offline_text

    try:
        body = offline_text(message)
    except Exception as exc:  # the offline path is the last resort; it must answer
        logger.warning("offline assistant: platform reference unavailable (%s)", exc)
        body = "I can't reach an AI model right now."
    return f"{body}\n\n_(Offline answer from the platform's own reference — no AI model answered. {NO_MODEL_HELP})_"


# ── Per-user chat conversations ───────────────────────────────────────────────
#
# This was ONE module-level `_chat_agent`, built on first use and reused for
# every request in the worker. `LLMAgent` keeps the conversation on the
# instance, and nothing about the caller chose which instance answered — so one
# worker had one conversation, shared by everyone on it. Reproduced before the
# fix by calling this endpoint with two identities and a recording backend:
# user A's "my account number is 9137-SECRET-ALPHA" appeared verbatim in the
# prompt sent on behalf of user B. On this platform that box holds balances,
# positions and intent, so it is a confidentiality defect, not untidiness.
#
# Four properties the replacement has to hold at once:
#
#   * the key starts with the AUTHENTICATED subject. A session id is a label the
#     client picks, so keying on it alone would let anyone read another user's
#     conversation by guessing one — or by two clients both defaulting to the
#     same string. `ChatRequest` carries no user field for the same reason: an
#     identity in the body is an identity the caller chooses.
#   * one request at a time per conversation. `LLMAgent.chat` appends the user
#     turn, awaits the model, then appends the reply; two concurrent requests on
#     one conversation interleave those appends and produce a history whose
#     turns do not alternate. A lock per conversation, not a global one, so two
#     users never wait on each other.
#   * bounded. An agent per user per session, kept forever, is a memory leak
#     with a user-controlled key. Least-recently-used eviction with a cap, plus
#     an idle expiry, so an abandoned conversation does not hold a slot.
#   * clearing affects one conversation. Evicting or resetting must never reach
#     another user's entry.


_CHAT_MAX_CONVERSATIONS = int(os.getenv("CHAT_MAX_CONVERSATIONS", "500"))
_CHAT_IDLE_EXPIRY_S = float(os.getenv("CHAT_IDLE_EXPIRY_SECONDS", str(2 * 60 * 60)))


@dataclass
class _Conversation:
    """One agent, the lock that serialises it, and when it was last used."""

    agent: object
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_used: float = field(default_factory=time.monotonic)


# Ordered by least-recently-used first, so eviction is `popitem(last=False)`.
_chat_conversations: OrderedDict[tuple[str, str], _Conversation] = OrderedDict()
# Guards the REGISTRY only (lookup, insert, evict) — never held across a model
# call. The per-conversation lock is what serialises the model calls.
_chat_registry_lock = asyncio.Lock()


def _chat_key(user: TokenPayload, session_id: str | None) -> tuple[str, str]:
    """The authenticated subject first; the client's session label second.

    `sub` is the only part a caller cannot choose. Anything the client sends can
    at most partition that user's own conversations.
    """
    sub = (user.sub or "").strip()
    if not sub:
        # No subject means no isolation is possible. Refuse rather than fall
        # back to a shared conversation, which is the defect this replaced.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Chat requires an identified user.",
        )
    label = (session_id or "default").strip()[:64] or "default"
    return (sub, label)


def _expire_idle_conversations(now: float) -> None:
    """Drop conversations untouched for longer than the idle window.

    Caller holds `_chat_registry_lock`.
    """
    if _CHAT_IDLE_EXPIRY_S <= 0:
        return
    stale = [k for k, c in _chat_conversations.items() if now - c.last_used > _CHAT_IDLE_EXPIRY_S]
    for k in stale:
        _chat_conversations.pop(k, None)


async def _get_conversation(key: tuple[str, str], make_agent: Any) -> _Conversation:
    """The conversation for one key, creating it if this is its first message."""
    async with _chat_registry_lock:
        now = time.monotonic()
        _expire_idle_conversations(now)
        convo = _chat_conversations.get(key)
        if convo is None:
            convo = _Conversation(agent=make_agent())
            _chat_conversations[key] = convo
        convo.last_used = now
        _chat_conversations.move_to_end(key)
        # Evict the least recently used, which is never the one just touched.
        while len(_chat_conversations) > max(1, _CHAT_MAX_CONVERSATIONS):
            _chat_conversations.popitem(last=False)
        return convo


def _reset_chat_agents_for_test() -> None:
    """Drop every conversation. For tests only — never called by a route."""
    _chat_conversations.clear()


# Deprecated: use POST /api/chat/stream (docs/ai/CHAT_CONTRACT.md).
@router.post("/chat", response_model=ChatResponse, deprecated=True)
async def chat(
    req: ChatRequest,
    # Optional so the route can be called directly (tests do); FastAPI
    # injects it by annotation either way. Without it, no tools this turn.
    request: Request = None,  # type: ignore[assignment]
    user: TokenPayload = Depends(ai_quota(feature="chat")),
) -> ChatResponse:
    """
    Free-form chat with the HOPEFX AI trading assistant.

    Conversation history is kept per (authenticated user, session label), so a
    user continues their own conversation across requests and never sees another
    user's. Requires role >= 'starter'.

    Routed by the gateway's chain (whatever AI Core configures, local Ollama
    included), grounded in the platform reference, and able to carry images to
    the vision chain. When no model can answer, the platform's own reference
    answers and the response says so (`mode="offline"`).
    """
    from ai.assistant import routing, service
    from ai.memory import tiers
    from ai.memory.conversation import (
        try_remember_assistant_reply,
        try_remember_user_message,
    )

    try:
        images = service.parse_images(req.images)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None

    # Outside provider handling: a missing subject is a 401, not something to
    # degrade into a shared or anonymous memory scope.
    key = _chat_key(user, req.session_id)
    memory_session = f"{key[0]}:{key[1]}"
    try_remember_user_message(
        operator=key[0],
        session_id=memory_session,
        text=req.message,
        source="api.brain.chat",
        channel="chat",
    )

    # `_detect_llm_backend` is kept as a second witness: it can only name a
    # backend whose key the gateway would also build an adapter for.
    backend, _api_key = _detect_llm_backend()
    if not backend and not await asyncio.to_thread(routing.can_answer, "reasoning"):
        offline_reply = _keyless_chat_reply(req.message)
        experience_event_id = service.record_component_experience_output(
            tenant_id=key[0], text=offline_reply, mode="offline", images_attached=bool(images)
        )
        try_remember_assistant_reply(
            operator=key[0],
            session_id=memory_session,
            text=offline_reply,
            source="api.brain.chat:offline",
            channel="chat",
        )
        tiers.end_turn(key[0], session_id=memory_session)
        return ChatResponse(
            reply=offline_reply,
            mode="offline",
            grounded=True,
            notice=(await asyncio.to_thread(routing.routing_status)).get("detail") or routing.NO_MODEL_HELP,
            images_seen=False if images else None,
            experience_event_id=experience_event_id,
        )

    try:
        from brain.llm_agent import make_chat_agent

        convo = await _get_conversation(key, lambda: make_chat_agent(operator=key[0]))
        # One model call at a time within this conversation. `LLMAgent.chat`
        # appends the user turn, awaits the model, then appends the reply;
        # concurrent calls interleave those appends into a history whose turns
        # do not alternate. The lock is per conversation, so two users never
        # wait on each other.
        async with convo.lock:
            from ai.assistant.caller import from_request

            reply = await asyncio.wait_for(
                service.converse(convo.agent, req.message, images, caller=from_request(request, key[0])),
                timeout=service.chat_timeout_s(),
            )
        experience_event_id = (
            service.record_component_experience_output(
                tenant_id=key[0],
                text=reply.text,
                mode=reply.mode,
                provider=reply.provider,
                model=reply.model,
                tools=reply.tools,
                images_attached=bool(images),
            )
            if reply.mode != "partial"
            else None
        )
        try_remember_assistant_reply(
            operator=key[0],
            session_id=memory_session,
            text=reply.text,
            source="api.brain.chat:model",
            channel="chat",
        )
        tiers.end_turn(key[0], session_id=memory_session)
        return ChatResponse(
            reply=reply.text,
            tools=list(reply.tools),
            provider=reply.provider,
            model=reply.model,
            mode=reply.mode,
            grounded=reply.grounded,
            notice=reply.notice,
            images_seen=reply.images_seen,
            experience_event_id=experience_event_id,
        )
    except Exception as exc:
        # LLM backend errored (bad key, timeout, rate limit). Degrade to the
        # offline assistant so the user still gets a useful response.
        logger.warning("Chat agent error: %s — falling back to offline assistant", exc, exc_info=True)
        offline_reply = _keyless_chat_reply(req.message)
        experience_event_id = service.record_component_experience_output(
            tenant_id=key[0], text=offline_reply, mode="offline", images_attached=bool(images)
        )
        try_remember_assistant_reply(
            operator=key[0],
            session_id=memory_session,
            text=offline_reply,
            source="api.brain.chat:offline",
            channel="chat",
        )
        tiers.end_turn(key[0], session_id=memory_session)
        return ChatResponse(
            reply=offline_reply,
            mode="offline",
            grounded=True,
            notice="The AI model failed to answer; this is the platform's own reference.",
            images_seen=False if images else None,
            experience_event_id=experience_event_id,
        )


@router.delete("/chat/history", deprecated=True)  # use DELETE /api/chat/conversations/{id}
async def clear_chat_history(
    session_id: str | None = None,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """End exactly one authenticated brain-chat conversation and its short-lived memory."""
    from ai.memory import tiers

    key = _chat_key(user, session_id)
    async with _chat_registry_lock:
        _chat_conversations.pop(key, None)

    memory_session = f"{key[0]}:{key[1]}"
    tiers.end_session(key[0], session_id=memory_session)
    return {"cleared": True, "session_id": memory_session}


# ── Strategy history & management ─────────────────────────────────────────────
# Persisted via api.db_store so strategies survive restarts.

_STRAT_KEY = "brain:strategies:{uid}"


def _load_strategies(user_id: str) -> list[dict]:
    from api.db_store import db_get

    stored = db_get(_STRAT_KEY.format(uid=user_id))
    if stored and isinstance(stored, list):
        return stored
    return []


def _save_strategies(user_id: str, strategies: list[dict]) -> None:
    from api.db_store import db_set

    db_set(_STRAT_KEY.format(uid=user_id), strategies)


@router.get("/strategies", summary="List AI-generated strategies")
async def list_strategies(
    limit: int = 20,
    user: TokenPayload = Depends(require_role("starter")),
) -> dict:
    """Return the user's AI-generated strategy history."""
    strategies = _load_strategies(user.sub)
    return {"strategies": strategies[-limit:], "total": len(strategies)}


@router.get("/strategies/{strategy_id}", summary="Get a specific AI strategy")
async def get_strategy(
    strategy_id: str,
    user: TokenPayload = Depends(require_role("starter")),
) -> dict:
    strategies = _load_strategies(user.sub)
    for s in strategies:
        if s.get("strategy_id") == strategy_id:
            return s
    raise HTTPException(status_code=404, detail="Strategy not found")


@router.delete("/strategies/{strategy_id}", summary="Delete an AI strategy")
async def delete_strategy(
    strategy_id: str,
    user: TokenPayload = Depends(require_role("starter")),
) -> dict:
    strategies = _load_strategies(user.sub)
    updated = [s for s in strategies if s.get("strategy_id") != strategy_id]
    if len(updated) == len(strategies):
        raise HTTPException(status_code=404, detail="Strategy not found")
    _save_strategies(user.sub, updated)
    return {"ok": True, "strategy_id": strategy_id}


@router.post("/strategies/{strategy_id}/backtest", summary="Re-run backtest on a strategy")
async def backtest_strategy(
    strategy_id: str,
    user: TokenPayload = Depends(require_role("starter")),
) -> dict:
    strategies = _load_strategies(user.sub)
    for s in strategies:
        if s.get("strategy_id") == strategy_id:
            # Return existing backtest results or trigger a new run
            return {
                "strategy_id": strategy_id,
                "backtest": s.get("backtest"),
                "status": "completed" if s.get("backtest") else "no_backtest",
            }
    raise HTTPException(status_code=404, detail="Strategy not found")


@router.post("/strategies/{strategy_id}/activate", summary="Activate a strategy for paper trading")
async def activate_strategy(
    strategy_id: str,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    strategies = _load_strategies(user.sub)
    for s in strategies:
        if s.get("strategy_id") == strategy_id:
            s["status"] = "active"
            _save_strategies(user.sub, strategies)
            return {"ok": True, "strategy_id": strategy_id, "status": "active"}
    raise HTTPException(status_code=404, detail="Strategy not found")


@router.post("/strategies/{strategy_id}/deactivate", summary="Deactivate a strategy")
async def deactivate_strategy(
    strategy_id: str,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    strategies = _load_strategies(user.sub)
    for s in strategies:
        if s.get("strategy_id") == strategy_id:
            s["status"] = "inactive"
            _save_strategies(user.sub, strategies)
            return {"ok": True, "strategy_id": strategy_id, "status": "inactive"}
    raise HTTPException(status_code=404, detail="Strategy not found")


# ── LLM extension endpoints ───────────────────────────────────────────────────
# These endpoints expose the raw LLM backend (health probe, completion, and
# embedding) for components that need direct LLM access beyond the structured
# generate-strategy / chat flows above.


@router.get("/health", summary="LLM backend health probe")
async def brain_health(
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    """Return the detected LLM backend and whether it is reachable.

    Response never contains credentials — ``model`` is the model name only.
    Probe failures return generic detail strings for the same reason.

    Reports the leg the gateway's chain would ACTUALLY use first — which, on a
    local-only deployment, is Ollama. It used to report only what the two
    Anthropic/OpenAI env vars implied, so a working local model read as "No
    LLM backend configured" on the AI Strategy page.
    """
    from ai.assistant.routing import routing_status

    routing = await asyncio.to_thread(routing_status)
    detail: str | None = None

    if routing["available"]:
        backend, model = routing["backend"], routing["model"]
        # A real request, through the gateway's adapters.
        from ai.assistant.routing import providers

        adapter = (await asyncio.to_thread(providers)).get(backend)
        if adapter is None or not hasattr(adapter, "probe"):
            available, detail = adapter is not None, None
        else:
            available, probe_detail = await asyncio.to_thread(adapter.probe)
            detail = probe_detail or None
    else:
        # Nothing in the chain can answer. Name what the environment implies
        # anyway, so "a key is set but unusable" is distinguishable from "no key".
        backend, model = _detect_llm_runtime()
        available = False
        detail = routing.get("detail") or _NO_BACKEND_DETAIL

    return {
        "available": available,
        "backend": backend,
        "model": model,
        "detail": detail,
        "vision": routing["vision"],
        "local": routing["local"],
        "egress": routing["egress"],
        "chain": routing["chain"].get("reasoning", []),
    }


class CompleteRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=32_000)
    max_tokens: int = Field(default=1024, ge=1, le=8192)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    system: str | None = Field(default=None, max_length=4096)


class CompleteResponse(BaseModel):
    text: str
    backend: str | None
    model: str | None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cached: bool = False
    cache_age_s: float | None = None
    downgraded_from: str | None = None
    downgrade_reason: str | None = None


@router.post("/complete", response_model=CompleteResponse, summary="Raw LLM completion")
async def brain_complete(
    body: CompleteRequest,
    user: TokenPayload = Depends(ai_quota(feature="chat")),
) -> CompleteResponse:
    """Send a raw prompt through the gateway and return the completion.

    Every branch of this endpoint used to build a vendor request inline --
    posting to api.anthropic.com, calling the `openai` SDK, posting to Ollama's
    /api/generate -- which meant the platform's only model endpoint bypassed the
    spend ceiling, the fall-through chain, the guardrails and the audit record
    that `ai/gateway` exists to provide. One provider failure became a 502 with
    no second leg tried and no trace of the attempt.
    """
    from ai.gateway.adapters import build_providers
    from ai.gateway.client import (
        BudgetExceeded,
        GatewayClient,
        ModelRequest,
        NoProviderAvailable,
    )
    from ai.guardrails.output import GuardrailViolation

    providers = build_providers()
    if not providers:
        raise HTTPException(status_code=503, detail=_NO_BACKEND_DETAIL)

    client = GatewayClient(providers)
    prompt = f"{body.system}\n\n{body.prompt}" if body.system else body.prompt
    request = ModelRequest(role="reasoning", prompt=prompt, timeout_s=120.0, require_durable_audit=False)

    try:
        response = await asyncio.to_thread(client.call_sync, request, operator=user.sub)
    except GuardrailViolation as exc:
        # A guardrail rejection is an ANSWER, not an outage: 400, and never
        # retried on a second vendor.
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except BudgetExceeded as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from None
    except NoProviderAvailable:
        raise HTTPException(status_code=502, detail="LLM backend error.") from None

    return CompleteResponse(
        text=response.text,
        backend=response.provider,
        model=response.model,
        prompt_tokens=response.tokens_in or None,
        completion_tokens=response.tokens_out or None,
        cached=response.cached,
        cache_age_s=response.cache_age_s,
        downgraded_from=response.downgraded_from,
        downgrade_reason=response.downgrade_reason,
    )


class EmbedRequest(BaseModel):
    input: str | list[str] = Field(..., description="Text or list of texts to embed.")


class EmbedResponse(BaseModel):
    embeddings: list[list[float]]
    backend: str | None
    model: str | None
    dimensions: int


@router.post("/embed", response_model=EmbedResponse, summary="Generate text embeddings")
async def brain_embed(
    body: EmbedRequest,
    user: TokenPayload = Depends(ai_quota(feature="chat")),
) -> EmbedResponse:
    """Generate embeddings for one or more texts, through the gateway.

    This used to select a backend inline and hand-roll the fall-through:
    "Anthropic has no embeddings API, so if OPENAI_API_KEY is set use OpenAI,
    else if OLLAMA_BASE_URL is set use Ollama". That is a chain, written once
    here and nowhere else, with no ceiling and no record of what it cost. The
    gateway's `embedding` chain does the same thing as configuration -- a vendor
    with no embeddings API reports a leg that cannot serve, and the next leg
    answers.
    """
    from ai.gateway.adapters import build_providers
    from ai.gateway.client import BudgetExceeded, GatewayClient, NoProviderAvailable
    from ai.gateway.chain import resolve_chain
    from ai.guardrails.output import GuardrailViolation

    texts = [body.input] if isinstance(body.input, str) else body.input
    if not texts:
        raise HTTPException(status_code=400, detail="Embedding needs at least one text.")

    providers = build_providers()
    if not providers:
        raise HTTPException(status_code=503, detail=_NO_BACKEND_DETAIL)

    # A specific 503 beats a generic one here: "Anthropic is configured but has
    # no embeddings API" is a different problem from "nothing is configured",
    # and only one of them is fixed by setting ANTHROPIC_API_KEY. The old code
    # said this with a hand-written if; the chain knows it.
    if not any(leg.provider in providers for leg in resolve_chain("embedding")):
        raise HTTPException(
            status_code=503,
            detail=(
                "No configured provider offers an embeddings API — Anthropic has no embeddings API. "
                "Set OPENAI_API_KEY, GOOGLE_API_KEY or OLLAMA_BASE_URL to enable embeddings."
            ),
        )

    client = GatewayClient(providers)
    try:
        result = await asyncio.to_thread(client.embed_sync, texts, operator=user.sub)
    except GuardrailViolation as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except BudgetExceeded as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from None
    except NoProviderAvailable:
        raise HTTPException(status_code=502, detail="LLM embed error.") from None

    served = next((leg for leg in resolve_chain("embedding") if leg.provider in providers), None)
    return EmbedResponse(
        embeddings=result.vectors,
        backend=served.provider if served else None,
        model=served.model if served else None,
        dimensions=result.dimensions,
    )


# ── Market Analysis & Insights ────────────────────────────────────────────────


@router.get("/status", summary="AI Brain system status")
async def brain_status(
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    """Return overall AI brain system status including LLM backend availability.

    This returned `_detect_llm_backend()` — `(backend, api_key)` — as
    `{"backend": ..., "model": ...}`, so every signed-in browser that loaded a
    page calling it received the raw Anthropic/OpenAI key in the `model` field.
    The same defect was fixed in `/health` and named in `_detect_llm_runtime`'s
    docstring; this route was missed. It now reports the chain's routing, which
    carries vendor and model NAMES only.
    """
    from ai.assistant.routing import routing_status

    routing = await asyncio.to_thread(routing_status)
    strategy_count = len(_load_strategies(user.sub))
    can_embed = any(leg["ready"] for leg in routing["chain"].get("embedding", []))
    return {
        "llm_available": bool(routing["available"]),
        "backend": routing["backend"],
        "model": routing["model"],
        "strategies_saved": strategy_count,
        "features": {
            "generate_strategy": bool(routing["available"]),
            "market_analysis": True,
            "insights": True,
            "chat": bool(routing["available"]),
            "vision": bool(routing["vision"]["available"]),
            "embeddings": bool(can_embed),
        },
        "detail": routing["detail"],
    }


class AnalyzeRequest(BaseModel):
    symbol: str = Field("XAU_USD")
    timeframe: str = Field("H1")
    candle_count: int = Field(200, ge=50, le=2000)
    indicators: list[str] = Field(default_factory=list)


@router.post("/analyze", summary="Run AI analysis on a symbol/timeframe")
async def analyze_market(
    req: AnalyzeRequest,
    user: TokenPayload = Depends(ai_quota(feature="chat")),
) -> dict:
    """
    Fetch recent OHLCV data and return structured market analysis:
    trend, momentum, key support/resistance levels, and a directional signal.
    Uses live price data when available via the nuclear streamer.
    """
    closes: list[float] = []
    highs: list[float] = []
    lows: list[float] = []
    try:
        from core.app_state import app_state

        nuclear = getattr(app_state, "nuclear_streamer", None)
        if nuclear and hasattr(nuclear, "get_ohlcv"):
            candles = nuclear.get_ohlcv(req.symbol, req.timeframe, req.candle_count)
            closes = [float(c["close"]) for c in candles if "close" in c]
            highs = [float(c["high"]) for c in candles if "high" in c]
            lows = [float(c["low"]) for c in candles if "low" in c]
    except Exception as exc:
        logger.debug("analyze_market data fetch: %s", exc)

    if len(closes) < 20:
        return {
            "symbol": req.symbol,
            "timeframe": req.timeframe,
            "status": "insufficient_data",
            "message": "Connect a live data feed to enable AI market analysis.",
        }

    n = len(closes)
    sma20 = sum(closes[-20:]) / 20
    sma50 = sum(closes[-50:]) / 50 if n >= 50 else None
    current = closes[-1]

    # RSI-14
    gains, losses = [], []
    for i in range(max(1, n - 15), n):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0))
        losses.append(max(-diff, 0))
    avg_gain = sum(gains) / len(gains) if gains else 0
    avg_loss = sum(losses) / len(losses) if losses else _RSI_EPSILON
    rsi = 100 - (100 / (1 + avg_gain / avg_loss))

    # ATR-14
    atr_vals = []
    for i in range(max(1, n - 14), n):
        tr = max(
            highs[i] - lows[i] if (highs and lows) else 0,
            abs(highs[i] - closes[i - 1]) if highs else 0,
            abs(lows[i] - closes[i - 1]) if lows else 0,
        )
        atr_vals.append(tr)
    atr = sum(atr_vals) / len(atr_vals) if atr_vals else 0

    trend = "bullish" if current > sma20 else "bearish"
    if sma50 is not None:
        if current > sma20 > sma50:
            trend = "strong_bullish"
        elif current < sma20 < sma50:
            trend = "strong_bearish"

    momentum = "overbought" if rsi > 70 else ("oversold" if rsi < 30 else "neutral")
    resistance = max(highs[-20:]) if highs else round(current * 1.005, 2)
    support = min(lows[-20:]) if lows else round(current * 0.995, 2)

    if trend.endswith("bullish") and momentum != "overbought":
        signal = "BUY"
    elif trend.endswith("bearish") and momentum != "oversold":
        signal = "SELL"
    else:
        signal = "NEUTRAL"

    return {
        "symbol": req.symbol,
        "timeframe": req.timeframe,
        "current_price": round(current, 5),
        "trend": trend,
        "momentum": momentum,
        "signal": signal,
        "indicators": {
            "sma_20": round(sma20, 5),
            "sma_50": round(sma50, 5) if sma50 is not None else None,
            "rsi_14": round(rsi, 2),
            "atr_14": round(atr, 5),
        },
        "key_levels": {
            "resistance": round(resistance, 5),
            "support": round(support, 5),
        },
        "bars_analyzed": n,
    }


@router.get("/market-analysis", summary="Current market analysis for XAU/USD")
async def get_market_analysis(
    symbol: str = "XAU_USD",
    timeframe: str = "H1",
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    """Return the latest market analysis for the requested symbol/timeframe."""
    return await analyze_market(
        AnalyzeRequest(symbol=symbol, timeframe=timeframe, candle_count=200),
        user=user,
    )


_INSIGHTS_KEY = "brain:insights:{uid}"


@router.get("/insights", summary="AI-generated trading insights")
async def get_insights(
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    """
    Return AI-generated insights based on the user's strategy history and
    recent market conditions. Results are cached for 5 minutes per user.
    """
    from api.db_store import db_get, db_set

    cached = db_get(_INSIGHTS_KEY.format(uid=user.sub))
    if cached and isinstance(cached, dict):
        ts = cached.get("generated_at", "")
        try:
            stored_dt = datetime.fromisoformat(ts)
            # Ensure timezone-aware comparison
            if stored_dt.tzinfo is None:
                stored_dt = stored_dt.replace(tzinfo=_tz.utc)
            age_s = (datetime.now(_tz.utc) - stored_dt).total_seconds()
            if age_s < 300:
                return cached
        except Exception:  # nosec B110  # noqa: S110
            pass

    strategies = _load_strategies(user.sub)
    from ai.assistant.routing import can_answer

    backend = "chain" if await asyncio.to_thread(can_answer, "reasoning") else None
    insights: list[dict] = []

    if strategies:
        recent = strategies[-10:]
        winning = [s for s in recent if s.get("backtest") and s["backtest"].get("total_return_pct", 0) > 0]
        win_rate = len(winning) / len(recent) if recent else 0

        if win_rate >= 0.6:
            insights.append(
                {
                    "type": "performance",
                    "severity": "positive",
                    "title": "Strong Strategy Win Rate",
                    "message": f"{round(win_rate * 100)}% of your recent strategies are profitable.",
                    "action": "Consider deploying your best-performing strategy.",
                }
            )
        elif win_rate < 0.4:
            insights.append(
                {
                    "type": "performance",
                    "severity": "warning",
                    "title": "Low Strategy Win Rate",
                    "message": f"Only {round(win_rate * 100)}% of recent strategies are profitable.",
                    "action": "Review your prompts — try adding risk management constraints.",
                }
            )

        dd_vals = [abs(s["backtest"].get("max_drawdown_pct", 0)) for s in recent if s.get("backtest")]
        if dd_vals:
            avg_dd = sum(dd_vals) / len(dd_vals)
            if avg_dd > 15:
                insights.append(
                    {
                        "type": "risk",
                        "severity": "warning",
                        "title": "High Average Drawdown",
                        "message": f"Average max drawdown across recent strategies: {round(avg_dd, 1)}%.",
                        "action": "Add 'max_drawdown < 10%' constraints to your strategy prompts.",
                    }
                )

    try:
        analysis = await get_market_analysis(user=user)
        signal = analysis.get("signal", "NEUTRAL")
        trend = analysis.get("trend", "unknown")
        rsi = analysis.get("indicators", {}).get("rsi_14")
        if signal != "NEUTRAL":
            insights.append(
                {
                    "type": "market",
                    "severity": "info",
                    "title": f"XAU/USD Market Signal: {signal}",
                    "message": f"Current trend is {trend.replace('_', ' ')}."
                    + (f" RSI at {round(rsi, 1)}." if rsi else ""),
                    "action": f"Consider generating a {signal.lower()} strategy for XAU/USD H1.",
                }
            )
    except Exception as exc:
        logger.debug("insights market analysis: %s", exc)

    if not insights:
        insights.append(
            {
                "type": "onboarding",
                "severity": "info",
                "title": "Get Started",
                "message": "Generate your first AI strategy using the strategy generator.",
                "action": "Click 'Generate Strategy' and describe your trading idea.",
            }
        )

    result = {
        "insights": insights,
        "total": len(insights),
        "generated_at": datetime.now(_tz.utc).isoformat(),
        "llm_enhanced": backend is not None,
    }
    # Best-effort on purpose, and stated here rather than assumed: `result` is the thing this route
    # just generated, not a reading of stored state, so a cache write that fails costs a recompute on
    # the next request and misrepresents nothing to the caller. Converting this to a 503 would take a
    # working page down to protect a cache entry — the standing rule from the money-path sweep. What
    # was missing is the record of that reasoning, which is why `db_set`'s bool was ignored in
    # silence: it now says so where the log can also show it.
    if not db_set(_INSIGHTS_KEY.format(uid=user.sub), result):
        logger.warning("brain insights cache write failed for user=%s; the next request will regenerate them", user.sub)
    return result
