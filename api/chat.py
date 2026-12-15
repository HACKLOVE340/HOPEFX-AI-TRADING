# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
api/chat.py
===========
AI chat endpoint — wraps brain.llm_agent.LLMAgent.chat() behind a REST
route so the dashboard (and any API client) can send free-form messages
and receive AI responses.

Routes
------
POST /api/chat          — send a message, get a response (auth required)
DELETE /api/chat/history — clear conversation history for the session (auth required)

Both routes require a valid JWT bearer token. Without auth, any bot that
discovers the URL can run up OpenAI charges indefinitely.

POST /api/chat additionally carries a per-user daily quota (core/ai_quota.py).
Auth alone bounds *who* calls the provider, not how much they spend: one
registered account looping this route still drains the LLM budget.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import time
from collections.abc import AsyncIterator
from datetime import timezone
from typing import Any, Literal
from uuid import UUID

UTC = timezone.utc

from api.auth import TokenPayload, get_current_user
from core.ai_quota import ai_quota
from ai.assistant import latency
from ai.assistant.hub_context import HubChatContext
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

# Registers the saved-conversation tables on Base.metadata (migration
# c8h9a0t1c2v3), so a create_all() run after the routers load creates them too.
import database.assistant_models  # noqa: F401  # pylint: disable=unused-import

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["AI Chat"])

# ── request / response models ─────────────────────────────────────────────────


class ChatImage(BaseModel):
    """One attached image. `data_b64` may be plain base64 or a `data:` URL."""

    media_type: str = Field("", max_length=64, description="image/png, image/jpeg, image/webp or image/gif")
    # 5 MB decoded is ~6.7M base64 characters; the data-URL prefix is allowed for.
    data_b64: str = Field(..., min_length=1, max_length=7_200_000)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4096, description="User message")
    generation_id: str | None = Field(None, min_length=1, max_length=128, description="Owned Workbench job to discuss")
    session_id: str | None = Field(
        None,
        max_length=128,
        description="Optional session ID for history isolation",
    )
    conversation_id: str | None = Field(
        None,
        min_length=1,
        max_length=64,
        description=(
            "A saved conversation of yours to continue (GET /api/chat/conversations). "
            "Omitted: the conversation your session_id label maps to, created on first use."
        ),
    )
    images: list[ChatImage] = Field(
        default_factory=list,
        max_length=4,
        description="Up to 4 images, routed to the vision model chain.",
    )
    #: Display-only Hub state. It is sanitized and injected ephemerally; it is
    #: never an identity, permission, route, tool, or attachment channel.
    hub_context: HubChatContext | None = None


class ChatResponse(BaseModel):
    response: str
    session_id: str | None = None
    #: Who answered. None when no model did (mode == "offline").
    provider: str | None = None
    model: str | None = None
    #: "model" — a model in the chain answered; "offline" — none could, and the
    #: platform's own reference answered instead.
    mode: str = "model"
    #: True when the platform reference (pages, facts, live routing) was sent
    #: with the question.
    grounded: bool = False
    #: Something the user should know about this answer, e.g. that an attached
    #: image could not be read, or that a fallback model answered.
    notice: str | None = None
    #: True/False when images were attached — whether a model actually saw them.
    images_seen: bool | None = None
    #: Read-only lookups the assistant made this turn, as the user, through the
    #: platform's own endpoints: [{tool, ok, data, error}]. The page renders them.
    tools: list[dict] = Field(default_factory=list)
    #: Opaque durable output event to which explicit helpfulness feedback can link.
    experience_event_id: str | None = None
    #: Where this turn is saved (GET /api/chat/conversations/{id}); None when not saved.
    conversation_id: str | None = None
    reply_message_id: str | None = None
    persisted: bool = False


class ChatFeedbackRequest(BaseModel):
    output_event_id: UUID
    label: Literal["helpful", "needs_correction"]


# ── per-session agent cache ───────────────────────────────────────────────────
# Agents are lightweight (just conversation history + OpenAI client).
# One agent per session_id keeps histories isolated between users/tabs.

_agents: dict[str, Any] = {}
#: One lock per conversation: `LLMAgent.chat` appends the user turn, awaits the
#: model, then appends the reply, and two concurrent turns on one agent
#: interleave those into a history whose turns do not alternate. Per key, so
#: two users never wait on each other.
_agent_locks: dict[str, asyncio.Lock] = {}
#: Bound on live conversations. `_agents` grew forever with a client-chosen
#: key — a memory leak anyone signed in could drive.
_MAX_AGENTS = int(os.getenv("CHAT_MAX_CONVERSATIONS", "500"))


def _get_agent(session_id: str | None = None) -> tuple[object, str]:
    """Return (or create) the chat agent for the given session key.

    Built by `brain.llm_agent.make_chat_agent`: routed by the gateway's chain
    (so whatever AI Core configures answers here too), grounded in the platform
    reference, and billed to the person whose key prefix this is. It used to be
    built from `_detect_llm_backend()`, which knows two vendors — and on a
    deployment with neither, fell back to `LLMAgent()`, which raised.
    """
    try:
        from brain.llm_agent import make_chat_agent
    except ImportError as exc:
        logger.error("LLM agent module unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM agent module unavailable — check server logs",
        ) from None

    key = session_id or "__default__"
    if key not in _agents:
        operator = key.split(":", 1)[0] or "chat"
        _agents[key] = make_chat_agent(operator=operator)
        _agent_locks.setdefault(key, asyncio.Lock())
        # Oldest first — dicts keep insertion order. Never the one just made.
        while len(_agents) > max(1, _MAX_AGENTS):
            oldest = next(iter(_agents))
            _agents.pop(oldest, None)
            _agent_locks.pop(oldest, None)
    return _agents[key], key


# ── saved conversations (ai/assistant/conversations.py) ──────────────────────

#: Turns still running after their client left (C-02). Held so the event loop
#: does not garbage-collect them; each removes itself when it finishes.
_BACKGROUND_TURNS: set[asyncio.Task] = set()


def _conversations() -> Any:
    """The conversation store. A function so tests can inject one."""
    from ai.assistant.conversations import default_store

    return default_store()


class _Turn:
    """Where one turn is saved, or why it is not."""

    def __init__(self) -> None:
        self.store: Any = None
        self.conversation_id: str | None = None
        self.user_message_id: str | None = None
        self.reply_message_id: str | None = None
        self.exchanges: list[tuple[str, str]] = []
        self.unsaved_reason: str | None = None

    @property
    def saved(self) -> bool:
        return self.reply_message_id is not None

    def frame(self) -> dict[str, Any]:
        return {
            "conversation_id": self.conversation_id,
            "user_message_id": self.user_message_id,
            "reply_message_id": self.reply_message_id,
            "persisted": self.saved,
            "unsaved_reason": self.unsaved_reason,
        }

    async def attach_experience(self, owner: str, event_id: str | None) -> None:
        """Save the reply's feedback id with it, so a restored reply can be rated. Never raises."""
        if not self.saved or not event_id:
            return
        try:
            await asyncio.to_thread(self.store.attach_experience_event, owner, self.reply_message_id, event_id)
        except Exception as exc:
            logger.error("chat: feedback id of reply %s was not saved (%s)", self.reply_message_id, type(exc).__name__)

    async def finish(self, owner: str, **fields: Any) -> None:
        """Finish the pending reply. Never raises: the answer still reaches the user."""
        if not self.saved:
            return
        try:
            await asyncio.to_thread(self.store.finish_reply, owner, self.reply_message_id, **fields)
        except Exception as exc:
            logger.error("chat: reply %s was not saved (%s)", self.reply_message_id, type(exc).__name__)


async def _begin_turn(user: TokenPayload, body: ChatRequest) -> _Turn:
    """Open (or create) the caller's conversation and record the question.

    A `conversation_id` that is not the caller's is a 404, identical to one
    that does not exist. A store that cannot be reached does not stop the chat:
    the turn is answered, `persisted` is false and the reason is logged at ERROR.
    """
    from ai.assistant.conversations import profile_for_role

    turn = _Turn()
    try:
        store = _conversations()
        profile = profile_for_role(getattr(user, "role", None))
        if body.conversation_id:
            conv = await asyncio.to_thread(store.get, user.sub, body.conversation_id)
            if conv is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
        else:
            conv = await asyncio.to_thread(
                store.for_client_session,
                owner=user.sub,
                profile=profile,
                client_session=body.session_id or "",
                title=body.message,
            )
        turn.exchanges = await asyncio.to_thread(store.exchanges, user.sub, conv.conversation_id)
        ids = await asyncio.to_thread(store.start_turn, user.sub, conv.conversation_id, body.message)
        if ids is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
        turn.store = store
        turn.conversation_id = conv.conversation_id
        turn.user_message_id, turn.reply_message_id = ids
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("chat: conversation store unavailable (%s); this turn is not saved", type(exc).__name__)
        turn.unsaved_reason = f"conversation store unavailable ({type(exc).__name__})"
    return turn


def _agent_for_turn(turn: _Turn, session_key: str) -> tuple[Any, str]:
    """The agent for a saved conversation, told its saved exchanges when it is new.

    Keyed on the conversation id, so a restart (or eviction) resumes from the
    database instead of starting blank.
    """
    if not turn.saved:
        return _get_agent(session_key)
    owner = session_key.split(":", 1)[0]
    agent, key = _get_agent(f"{owner}:conv:{turn.conversation_id}")
    if not getattr(agent, "_history", None) and turn.exchanges and hasattr(agent, "remember_exchange"):
        for question, answer in turn.exchanges:
            agent.remember_exchange(question, answer)
    return agent, key


# ── routes ────────────────────────────────────────────────────────────────────


@router.post(
    "",
    response_model=ChatResponse,
    summary="Send a message to the AI assistant (deprecated: use POST /api/chat/stream)",
    deprecated=True,
)
async def ai_chat(
    body: ChatRequest,
    # Optional so the route can be called directly (tests do); FastAPI
    # injects it by annotation either way. Without it, no tools this turn.
    request: Request = None,  # type: ignore[assignment]
    user: TokenPayload = Depends(ai_quota(feature="chat")),
) -> ChatResponse:
    """
    Send a free-form message (and optionally images) to the HOPEFX AI assistant.

    The assistant maintains conversation history per session_id so
    follow-up questions have full context. If no session_id is provided
    all requests share a single default history per authenticated user.

    Which model answers is the gateway's chain — the one a superadmin edits on
    AI Core — so Anthropic, OpenAI, Google, the OpenAI-compatible vendors and a
    local Ollama model all serve this page, with fall-through when one fails.
    Every turn carries the platform reference, so the model can answer
    questions about the app itself. When no model can answer, the platform's
    own reference answers and says why.
    """
    from ai.memory import tiers
    from ai.memory.conversation import (
        try_remember_assistant_reply,
        try_remember_user_message,
    )

    from ai.assistant import caller as caller_mod
    from ai.assistant import routing, service
    from ai.assistant.hub_context import format_hub_context

    session_key = f"{user.sub}:{body.session_id}" if body.session_id else user.sub
    hub_context = format_hub_context(body.hub_context)

    # Refused before anything is spent or any agent is built.
    try:
        images = service.parse_images(body.images)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None

    turn = await _begin_turn(user, body)
    saved = {
        "conversation_id": turn.conversation_id,
        "reply_message_id": turn.reply_message_id,
        "persisted": turn.saved,
    }

    try:
        from ai.assistant.workbench import WorkbenchContextError, conversation_message

        try:
            message = await asyncio.to_thread(conversation_message, body.message, body.generation_id, user.sub)
        except WorkbenchContextError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None

        try_remember_user_message(
            operator=user.sub,
            session_id=session_key,
            text=body.message,
            source="api.chat",
            channel="chat",
        )

        # Off the event loop: both may probe the local model server, and a
        # server that accepts connections but does not answer held every other
        # request on this worker for the length of each probe.
        if not await asyncio.to_thread(routing.can_answer, "reasoning"):
            status_now = await asyncio.to_thread(routing.routing_status)
            offline_reply, offline_tools = await _fallback_turn(body.message, request, user.sub)
            experience_event_id = await asyncio.to_thread(
                service.record_component_experience_output,
                tenant_id=user.sub,
                text=offline_reply,
                mode="offline",
                images_attached=bool(images),
                retrieval_message=body.message,
            )
            try_remember_assistant_reply(
                operator=user.sub,
                session_id=session_key,
                text=offline_reply,
                source="api.chat:offline",
                channel="chat",
            )
            notice = status_now.get("detail") or routing.NO_MODEL_HELP
            await turn.finish(
                user.sub, text=offline_reply, status="complete", mode="offline", notice=notice, tools=offline_tools
            )
            await turn.attach_experience(user.sub, experience_event_id)
            return ChatResponse(
                response=offline_reply,
                session_id=session_key,
                mode="offline",
                grounded=True,
                notice=notice,
                images_seen=False if images else None,
                tools=offline_tools,
                experience_event_id=experience_event_id,
                **saved,
            )

        # Scope session key to the authenticated user so histories never bleed
        # across accounts even when callers omit session_id.
        agent, key = _agent_for_turn(turn, session_key)
        lock = _agent_locks.setdefault(key, asyncio.Lock())

        try:
            # Cap the round-trip so a slow/unreachable provider returns a clean
            # response instead of hanging until the client's request timeout
            # fires. Long enough for a local model on a CPU (CHAT_TIMEOUT_S).
            async with lock:
                reply = await asyncio.wait_for(
                    service.converse(
                        agent,
                        message,
                        images,
                        extra_context=hub_context,
                        caller=caller_mod.from_request(request, user.sub),
                    ),
                    timeout=service.chat_timeout_s(),
                )
        except Exception as exc:
            # Slow/failed provider (timeout, bad key, rate limit) — fall back to the
            # offline assistant so the user still gets a useful reply, and say why.
            logger.warning(
                "LLM chat unavailable (%s) — using offline assistant",
                type(exc).__name__,
            )
            offline_reply, offline_tools = await _fallback_turn(body.message, request, user.sub)
            experience_event_id = await asyncio.to_thread(
                service.record_component_experience_output,
                tenant_id=user.sub,
                text=offline_reply,
                mode="offline",
                images_attached=bool(images),
                retrieval_message=body.message,
            )
            try_remember_assistant_reply(
                operator=user.sub,
                session_id=session_key,
                text=offline_reply,
                source="api.chat:offline",
                channel="chat",
            )
            notice = (
                f"The AI model did not answer within {service.chat_timeout_s():.0f}s."
                if isinstance(exc, TimeoutError | asyncio.TimeoutError)
                else "The AI model failed to answer; this is the platform's own reference."
            )
            await turn.finish(
                user.sub, text=offline_reply, status="complete", mode="offline", notice=notice, tools=offline_tools
            )
            await turn.attach_experience(user.sub, experience_event_id)
            return ChatResponse(
                response=offline_reply,
                session_id=key,
                mode="offline",
                grounded=True,
                notice=notice,
                images_seen=False if images else None,
                tools=offline_tools,
                experience_event_id=experience_event_id,
                **saved,
            )

        try_remember_assistant_reply(
            operator=user.sub,
            session_id=session_key,
            text=reply.text,
            source="api.chat:model",
            channel="chat",
        )
        experience_event_id = (
            await asyncio.to_thread(
                service.record_component_experience_output,
                tenant_id=user.sub,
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
        from ai.generative_ui.validator import attach as attach_cards

        reply_tools = attach_cards([dict(t) if isinstance(t, dict) else t for t in reply.tools])
        await turn.finish(
            user.sub,
            text=reply.text,
            status="partial" if reply.mode == "partial" else "complete",
            mode=reply.mode,
            provider=reply.provider,
            model=reply.model,
            notice=reply.notice,
            tools=reply_tools,
        )
        await turn.attach_experience(user.sub, experience_event_id)
        return ChatResponse(
            response=reply.text,
            session_id=key,
            provider=reply.provider,
            model=reply.model,
            mode=reply.mode,
            grounded=reply.grounded,
            notice=reply.notice,
            images_seen=reply.images_seen,
            tools=reply_tools,
            experience_event_id=experience_event_id,
            **saved,
        )
    finally:
        # A turn that ended without an answer (a refused workbench id, an
        # unexpected error) is recorded as failed rather than left pending.
        # `finish_reply` never overwrites a finished reply.
        await turn.finish(user.sub, text="", status="failed", notice="The turn ended before an answer.")
        # Only the authenticated caller's current session: another tab may
        # still be mid-turn. The unscoped memory entries belong to other
        # lifecycles and are not part of this endpoint's cleanup.
        tiers.end_turn(user.sub, session_id=session_key)


async def _fallback_reply(message: str, request: Request | None, subject: str) -> str:
    """No model answered: the offline text only (see ``_fallback_turn``)."""
    text, _tools = await _fallback_turn(message, request, subject)
    return text


async def _fallback_turn(
    message: str,
    request: Request | None,
    subject: str,
    prefetched: dict[str, Any] | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """No model answered: retrieval over the platform reference (WP-7), plus
    the one matching read-only lookup run as the signed-in user under the
    approved chat AgentSpec, returned both as prose and as a tool outcome
    carrying its card. The reference text comes from
    ``api.brain._keyless_chat_reply`` so there is one offline wording.
    ``prefetched`` is the card path's lookup for this message, reused rather
    than run twice."""
    from api import brain

    # Off the event loop: retrieval builds its index on first use (seconds, cold).
    text = await asyncio.to_thread(brain._keyless_chat_reply, message)
    tools: list[dict[str, Any]] = []
    try:
        from ai.assistant import caller as caller_mod
        from ai.assistant.retrieval import lookup_intent, render_outcome
        from ai.generative_ui.chat_cards import prefetch

        outcome = prefetched
        if outcome is None and request is not None and lookup_intent(message):
            outcome = await prefetch(message, caller_mod.from_request(request, subject))
        if outcome is not None:
            looked = render_outcome(outcome)
            if looked:
                text = f"{looked}\n\n{text}"
            tools = [outcome]
    except Exception as exc:  # the offline path must always answer
        logger.warning("offline lookup skipped (%s)", type(exc).__name__)
    return text, tools


@router.post("/feedback", summary="Attach explicit feedback to one assistant answer")
async def ai_chat_feedback(
    body: ChatFeedbackRequest,
    user: TokenPayload = Depends(get_current_user),
) -> dict[str, Any]:
    """Store a bounded label against this user's exact assistant output event."""
    from ai.assistant.service import record_component_experience_feedback
    from ai.learning.experience_store import ExperienceValidationError

    try:
        event_id = record_component_experience_feedback(
            tenant_id=user.sub,
            output_event_id=str(body.output_event_id),
            label=body.label,
        )
    except ExperienceValidationError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assistant answer was not found in this account.",
        ) from None
    except Exception as exc:
        logger.warning("assistant feedback was not recorded (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Assistant feedback is temporarily unavailable.",
        ) from None
    from ai.assistant.rerank import record_label

    record_label(str(body.output_event_id), body.label)
    return {"recorded": True, "feedback_event_id": event_id}


async def warm_chat_prefix() -> dict[str, Any]:
    """Evaluate the fixed opening of every chat prompt once, so the first real turn reuses it.

    The system prompt and the rules are byte-identical on every turn and open the
    prompt, so Ollama's KV cache can serve them: ~724 estimated tokens, ~61 s of
    prefill at the owner's measured 11.8 tokens/s that the first person otherwise
    waits through. Runs through the gateway like any model call. Local first leg
    only: otherwise it does nothing, so it can never spend on a hosted vendor.
    Opt-in (``CHAT_WARM_PREFIX``); never raises.
    """
    if not latency.local_profile():
        return {"warmed": False, "reason": "first leg is not local"}
    started = time.monotonic()
    try:
        from ai.assistant.knowledge import rules_block
        from brain.llm_agent import _CHAT_SYSTEM_PROMPT, make_chat_agent

        agent = make_chat_agent(operator="platform:warmup")
        messages = [
            {"role": "system", "content": _CHAT_SYSTEM_PROMPT},
            {"role": "system", "content": rules_block()},
            {"role": "user", "content": "Reply with the single word ready."},
        ]
        _text, error = await agent._call_gateway(messages, update_history=False)
    except Exception as exc:
        return {"warmed": False, "reason": type(exc).__name__}
    return {"warmed": error is None, "seconds": round(time.monotonic() - started, 2), "reason": error}


_warm_task: asyncio.Task[Any] | None = None


def _start_prefix_warm_once() -> None:
    """With ``CHAT_WARM_PREFIX=true``, warm the prompt prefix once per process.

    Started when the chat page first asks for status, so the model reads the
    fixed opening of the prompt while the person is still typing. A hook in
    ``app.py`` was avoided on purpose: that module's coverage run is the whole
    suite. Never raises, never blocks the response.
    """
    global _warm_task
    if _warm_task is not None or not latency.warm_enabled():
        return
    try:
        _warm_task = asyncio.get_running_loop().create_task(warm_chat_prefix(), name="chat-warm-prefix")
    except RuntimeError:
        _warm_task = None


def _turn_timing(agent: Any, *, started: float, first_delta: float | None, mode: str) -> dict[str, Any]:
    """What this turn cost, for the ``done`` frame, the UI and ``GET /api/chat/status``.

    ``first_token_ms`` is what the person waited (request to first text);
    ``gateway_first_chunk_ms`` is the same measured at the model call, so the two
    show how much of the wait was before the model was asked. ``prompt_tokens``
    is the count the model server REPORTED, None when it did not.
    """
    from ai.assistant import latency

    response = getattr(agent, "last_response", None)
    now = time.monotonic()
    timing = {
        "first_token_ms": None if first_delta is None else round((first_delta - started) * 1000, 1),
        "total_ms": round((now - started) * 1000, 1),
        "gateway_first_chunk_ms": getattr(response, "time_to_first_chunk_ms", None),
        "prompt_tokens": (getattr(response, "tokens_in", 0) or None) if response is not None else None,
        "tokens_out": (getattr(response, "tokens_out", 0) or None) if response is not None else None,
        "leg": (
            {"provider": getattr(response, "provider", None), "model": getattr(response, "model", None)}
            if response is not None
            else None
        ),
        "profile": "local" if latency.local_profile() else "full",
    }
    try:
        latency.record_turn(
            provider=getattr(response, "provider", None),
            model=getattr(response, "model", None),
            local=getattr(response, "provider", None) == "ollama",
            prompt_tokens=timing["prompt_tokens"],
            first_token_ms=timing["first_token_ms"],
            total_ms=timing["total_ms"],
            tokens_out=timing["tokens_out"],
            mode=mode,
            profile=timing["profile"],
        )
    except Exception:  # a metric never fails a turn
        logger.debug("chat latency record failed", exc_info=True)
    return timing


@router.post("/stream", summary="Stream a message from the AI assistant")
async def ai_chat_stream(
    body: ChatRequest,
    request: Request,
    user: TokenPayload = Depends(ai_quota(feature="chat")),
) -> StreamingResponse:
    """Stream guardrail-safe answer chunks as newline-delimited JSON.

    The buffered POST /api/chat remains for older clients. This endpoint uses
    the same per-user agent, lock, tool loop, quota, memory path and gateway
    controls; only delivery changes. Tool-call protocol text is held until it
    has been executed, so internal tool JSON never appears in the UI.
    """
    from ai.memory import tiers
    from ai.memory.conversation import (
        try_remember_assistant_reply,
        try_remember_user_message,
    )
    from ai.assistant import caller as caller_mod
    from ai.assistant import routing, service
    from ai.assistant.hub_context import format_hub_context
    from ai.assistant.workbench import WorkbenchContextError, conversation_message

    session_key = f"{user.sub}:{body.session_id}" if body.session_id else user.sub
    hub_context = format_hub_context(body.hub_context)
    try:
        images = service.parse_images(body.images)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None

    try:
        message = await asyncio.to_thread(conversation_message, body.message, body.generation_id, user.sub)
    except WorkbenchContextError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None

    turn = await _begin_turn(user, body)

    def encode(payload: dict) -> bytes:
        return (json.dumps(payload, default=str, separators=(",", ":")) + "\n").encode("utf-8")

    def timeout_notice(exc: BaseException) -> str:
        return (
            f"The AI model did not answer within {service.chat_timeout_s():.0f}s."
            if isinstance(exc, (TimeoutError, asyncio.TimeoutError))
            else "The AI model failed to answer; this is the platform's own reference."
        )

    async def events() -> AsyncIterator[bytes]:
        try_remember_user_message(
            operator=user.sub,
            session_id=session_key,
            text=body.message,
            source="api.chat:stream",
            channel="chat",
        )
        # First frame, before any model work: where this turn is saved, so a
        # client that leaves can come back to it (GET /api/chat/conversations/{id}).
        yield encode({"type": "status", "state": "accepted", **turn.frame()})
        started = time.monotonic()
        first_delta: float | None = None
        try:
            if not await asyncio.to_thread(routing.can_answer, "reasoning"):
                status_now = await asyncio.to_thread(routing.routing_status)
                offline_reply, offline_tools = await _fallback_turn(body.message, request, user.sub)
                notice = status_now.get("detail") or routing.NO_MODEL_HELP
                await turn.finish(
                    user.sub, text=offline_reply, status="complete", mode="offline", notice=notice, tools=offline_tools
                )
                experience_event_id = await asyncio.to_thread(
                    service.record_component_experience_output,
                    tenant_id=user.sub,
                    text=offline_reply,
                    mode="offline",
                    images_attached=bool(images),
                    retrieval_message=body.message,
                )
                try_remember_assistant_reply(
                    operator=user.sub,
                    session_id=session_key,
                    text=offline_reply,
                    source="api.chat:stream:offline",
                    channel="chat",
                )
                await turn.attach_experience(user.sub, experience_event_id)
                yield encode({"type": "delta", "text": offline_reply})
                yield encode(
                    {
                        "type": "done",
                        "response": offline_reply,
                        "session_id": session_key,
                        "mode": "offline",
                        "grounded": True,
                        "notice": notice,
                        "images_seen": False if images else None,
                        "tools": offline_tools,
                        "experience_event_id": experience_event_id,
                        **turn.frame(),
                    }
                )
                return

            yield encode({"type": "status", "state": "working"})
            # The card does not wait for the model (ai/generative_ui/chat_cards.py):
            # the deterministic selector's lookup runs beside it and is sent as a
            # `card` frame the moment it is read.
            from ai.generative_ui.chat_cards import card_note
            from ai.generative_ui.chat_cards import merge as merge_cards
            from ai.generative_ui.chat_cards import prefetch as prefetch_card
            from ai.generative_ui.chat_cards import settle as settle_card

            # One selector decides both the card and the note the model is given
            # about it, so its text never argues with a card it cannot see.
            turn_context = "\n\n".join(part for part in (card_note(body.message), hub_context) if part)
            card_task: asyncio.Task[Any] = asyncio.create_task(
                prefetch_card(body.message, caller_mod.from_request(request, user.sub)),
                name=f"chat-card:{user.sub}",
            )
            card_pending: asyncio.Task[Any] | None = card_task  # cleared once its frame is sent
            agent, key = _agent_for_turn(turn, session_key)
            lock = _agent_locks.setdefault(key, asyncio.Lock())
            queue: asyncio.Queue[str] = asyncio.Queue()
            emitted: list[str] = []
            produced: list[str] = []

            async def emit(piece: str) -> None:
                if piece:
                    produced.append(piece)
                    await queue.put(piece)

            async def invoke() -> tuple[str, Any]:
                """Run the turn to its end and save it, whether or not the client is still here.

                Returns ("model", reply), ("partial", exc) or ("offline", (text, notice)).
                """
                try:
                    async with lock:
                        reply = await asyncio.wait_for(
                            service.converse_stream(
                                agent,
                                message,
                                images,
                                extra_context=turn_context,
                                caller=caller_mod.from_request(request, user.sub),
                                emit=emit,
                            ),
                            timeout=service.chat_timeout_s(),
                        )
                except Exception as exc:
                    logger.warning("Streaming LLM chat unavailable (%s)", type(exc).__name__)
                    if produced:
                        await turn.finish(
                            user.sub,
                            text="".join(produced),
                            status="partial",
                            mode="partial",
                            notice="The model stream stopped before it completed.",
                        )
                        return "partial", exc
                    offline_reply, offline_tools = await _fallback_turn(
                        body.message, request, user.sub, prefetched=await settle_card(card_task)
                    )
                    notice = timeout_notice(exc)
                    await turn.finish(
                        user.sub,
                        text=offline_reply,
                        status="complete",
                        mode="offline",
                        notice=notice,
                        tools=offline_tools,
                    )
                    return "offline", (offline_reply, notice, offline_tools)
                if reply is None:
                    await turn.finish(
                        user.sub, text="", status="failed", notice="The model stream returned no response."
                    )
                else:
                    reply_tools = merge_cards(list(reply.tools), await settle_card(card_task))
                    await turn.finish(
                        user.sub,
                        text=reply.text,
                        status="partial" if reply.mode == "partial" else "complete",
                        mode=reply.mode,
                        provider=reply.provider,
                        model=reply.model,
                        notice=reply.notice,
                        tools=reply_tools,
                    )
                    return "model", (reply, reply_tools)
                return "model", (reply, [])

            task = asyncio.create_task(invoke(), name=f"chat-stream:{user.sub}")
            # Kept until it finishes: if the client leaves, the turn still
            # completes and is saved (page audit C-02).
            _BACKGROUND_TURNS.add(task)
            task.add_done_callback(_BACKGROUND_TURNS.discard)
            beat = latency.heartbeat_s()
            while not task.done() or not queue.empty():
                if card_pending is not None and card_pending.done():
                    early = None if card_pending.cancelled() or card_pending.exception() else card_pending.result()
                    card_pending = None
                    if early is not None and early.get("ui"):
                        yield encode({"type": "card", "tool": early})
                    continue
                if not queue.empty():
                    piece = queue.get_nowait()
                    emitted.append(piece)
                    first_delta = first_delta or time.monotonic()
                    yield encode({"type": "delta", "text": piece})
                    continue

                next_piece = asyncio.create_task(queue.get())
                waiting = {next_piece, task} | ({card_pending} if card_pending is not None else set())
                try:
                    done, _pending = await asyncio.wait(
                        waiting,
                        return_when=asyncio.FIRST_COMPLETED,
                        # A slow local model is silent through its whole prefill
                        # (measured: minutes). A frame every few seconds keeps the
                        # connection and the person informed; it carries no text.
                        timeout=beat if beat > 0 and first_delta is None else None,
                    )
                except asyncio.CancelledError:
                    # The client left. The turn is NOT cancelled: it finishes
                    # and saves its answer for the client to fetch.
                    next_piece.cancel()
                    raise
                if not done:
                    next_piece.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await next_piece
                    yield encode(
                        {
                            "type": "status",
                            "state": "waiting",
                            "elapsed_s": round(time.monotonic() - started, 1),
                            "detail": "The model is reading the question; the first words have not arrived yet.",
                        }
                    )
                    continue
                if next_piece in done:
                    piece = next_piece.result()
                    emitted.append(piece)
                    first_delta = first_delta or time.monotonic()
                    yield encode({"type": "delta", "text": piece})
                else:
                    next_piece.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await next_piece

            outcome, value = await task
            if outcome == "partial":
                yield encode(
                    {
                        "type": "error",
                        "message": (
                            f"The model stream stopped before it completed within {service.chat_timeout_s():.0f}s."
                            if isinstance(value, (TimeoutError, asyncio.TimeoutError))
                            else "The model stream stopped before it completed."
                        ),
                        "partial": True,
                        "timing": _turn_timing(agent, started=started, first_delta=first_delta, mode="partial"),
                        **turn.frame(),
                    }
                )
                return
            if outcome == "offline":
                offline_reply, notice, offline_tools = value
                experience_event_id = await asyncio.to_thread(
                    service.record_component_experience_output,
                    tenant_id=user.sub,
                    text=offline_reply,
                    mode="offline",
                    images_attached=bool(images),
                    retrieval_message=body.message,
                )
                try_remember_assistant_reply(
                    operator=user.sub,
                    session_id=session_key,
                    text=offline_reply,
                    source="api.chat:stream:offline",
                    channel="chat",
                )
                await turn.attach_experience(user.sub, experience_event_id)
                yield encode({"type": "delta", "text": offline_reply})
                yield encode(
                    {
                        "type": "done",
                        "response": offline_reply,
                        "session_id": key,
                        "mode": "offline",
                        "grounded": True,
                        "notice": notice,
                        "images_seen": False if images else None,
                        "tools": offline_tools,
                        "experience_event_id": experience_event_id,
                        "timing": _turn_timing(agent, started=started, first_delta=first_delta, mode="offline"),
                        **turn.frame(),
                    }
                )
                return

            reply, reply_tools = value
            if reply is None:
                yield encode(
                    {
                        "type": "error",
                        "message": "The model stream returned no response.",
                        "partial": True,
                        **turn.frame(),
                    }
                )
                return

            if reply.text and not emitted:
                emitted.append(reply.text)
                yield encode({"type": "delta", "text": reply.text})

            if reply.mode != "partial":
                try_remember_assistant_reply(
                    operator=user.sub,
                    session_id=session_key,
                    text=reply.text,
                    source="api.chat:stream:model" if reply.mode == "model" else "api.chat:stream:offline",
                    channel="chat",
                )
                experience_event_id = await asyncio.to_thread(
                    service.record_component_experience_output,
                    tenant_id=user.sub,
                    text=reply.text,
                    mode=reply.mode,
                    provider=reply.provider,
                    model=reply.model,
                    tools=reply.tools,
                    images_attached=bool(images),
                )
            else:
                experience_event_id = None
            await turn.attach_experience(user.sub, experience_event_id)

            yield encode(
                {
                    "type": "done",
                    "response": reply.text,
                    "session_id": key,
                    "provider": reply.provider,
                    "model": reply.model,
                    "mode": reply.mode,
                    "grounded": reply.grounded,
                    "notice": reply.notice,
                    "images_seen": reply.images_seen,
                    "tools": reply_tools,
                    "experience_event_id": experience_event_id,
                    "timing": _turn_timing(agent, started=started, first_delta=first_delta, mode=reply.mode),
                    **turn.frame(),
                }
            )
        finally:
            tiers.end_turn(user.sub, session_id=session_key)

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


class ConversationCreate(BaseModel):
    title: str = Field("", max_length=200)


class ConversationRename(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


def _profile_of(user: Any) -> str:
    from ai.assistant.conversations import profile_for_role

    return profile_for_role(getattr(user, "role", None))


def _not_found() -> HTTPException:
    # Someone else's conversation and a missing one answer identically.
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")


async def _store_call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("chat: conversation store unavailable (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Saved conversations are temporarily unavailable.",
        ) from None


@router.get("/conversations", summary="Your saved assistant conversations, most recent first")
async def list_conversations(
    limit: int = 100,
    user: TokenPayload = Depends(get_current_user),
) -> dict[str, Any]:
    store = _conversations()
    rows = await _store_call(store.list_for, user.sub, limit=limit)
    return {"conversations": [r.as_dict() for r in rows]}


@router.post("/conversations", status_code=status.HTTP_201_CREATED, summary="Start a new saved conversation")
async def create_conversation(
    body: ConversationCreate,
    user: TokenPayload = Depends(get_current_user),
) -> dict[str, Any]:
    from ai.assistant.conversations import profile_for_role

    store = _conversations()
    conv = await _store_call(
        store.create, owner=user.sub, profile=profile_for_role(getattr(user, "role", None)), title=body.title
    )
    return conv.as_dict()


@router.get("/conversations/{conversation_id}", summary="One of your conversations, with its messages")
async def get_conversation(
    conversation_id: str,
    user: TokenPayload = Depends(get_current_user),
) -> dict[str, Any]:
    """Messages oldest first. An assistant message with `status: "pending"` is
    still being answered (the turn runs to its end even if the client left);
    fetch again to read it."""
    store = _conversations()
    conv = await _store_call(store.get, user.sub, conversation_id)
    if conv is None:
        raise _not_found()
    messages = await _store_call(store.messages, user.sub, conversation_id)
    if messages is None:
        raise _not_found()
    return {**conv.as_dict(), "messages": [m.as_dict() for m in messages]}


@router.patch("/conversations/{conversation_id}", summary="Rename one of your conversations")
async def rename_conversation(
    conversation_id: str,
    body: ConversationRename,
    user: TokenPayload = Depends(get_current_user),
) -> dict[str, Any]:
    store = _conversations()
    conv = await _store_call(store.rename, user.sub, conversation_id, body.title)
    if conv is None:
        raise _not_found()
    return conv.as_dict()


@router.delete("/conversations/{conversation_id}", summary="Delete one of your conversations and its messages")
async def delete_conversation(
    conversation_id: str,
    user: TokenPayload = Depends(get_current_user),
) -> dict[str, Any]:
    store = _conversations()
    if not await _store_call(store.delete, user.sub, conversation_id):
        raise _not_found()
    key = f"{user.sub}:conv:{conversation_id}"
    _agents.pop(key, None)
    _agent_locks.pop(key, None)
    try:  # the pins already read as absent once their turns are gone; this removes the rows
        await asyncio.to_thread(_workspace().forget_conversation, user.sub, conversation_id)
    except Exception as exc:
        logger.warning("chat: pins of a deleted conversation were not removed (%s)", type(exc).__name__)
    return {"deleted": True, "conversation_id": conversation_id}


# ── card interaction audit (ai/generative_ui/events.py) ──────────────────────


@router.post(
    "/ui-events",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Record what you did with a card (enumerated values and ids only)",
)
async def record_ui_event(request: Request, user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    from pydantic import ValidationError

    from ai.generative_ui.events import UIEvent, allow, write

    try:
        event = UIEvent.model_validate(await request.json())
    except (ValidationError, ValueError) as exc:
        # The body names no field values back: a refused value may be what must not be stored.
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Refused: enumerated values and ids only."
        ) from exc
    if not allow(user.sub):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many card events this minute; this one was not recorded.",
        )
    return {"recorded": await asyncio.to_thread(write, user.sub, event)}


# ── pinned-card workspace (ai/generative_ui/workspace.py) ────────────────────

_ID_PATTERN = r"^[A-Za-z0-9_-]{1,40}$"


def _workspace() -> Any:
    """The pinned-card store. A function so tests can inject one."""
    from ai.generative_ui.workspace import default_store

    return default_store()


class PinCreate(BaseModel):
    """Which saved card to pin. The owner is the token's subject, never a field."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: str = Field(pattern=_ID_PATTERN)
    message_id: str = Field(pattern=_ID_PATTERN)
    tool_index: int = Field(ge=0, le=15)


def _pin_not_found() -> HTTPException:
    # Someone else's card and a missing one answer identically.
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such card to pin.")


@router.get("/workspace/pins", summary="Your pinned cards, each re-read from its saved turn")
async def list_pins(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    store = _workspace()
    pins = await _store_call(store.list_for, user.sub)
    return {"pins": [p.as_dict() for p in pins]}


@router.post("/workspace/pins", status_code=status.HTTP_201_CREATED, summary="Pin a card from one of your saved turns")
async def create_pin(body: PinCreate, user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    from ai.generative_ui.workspace import PinLimitReached

    store = _workspace()

    def _pin() -> Any:
        try:
            return store.pin(
                user.sub, conversation_id=body.conversation_id, message_id=body.message_id, tool_index=body.tool_index
            )
        except PinLimitReached as exc:  # a refusal, not an outage: raised as HTTP so _store_call passes it on
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from None

    pin = await _store_call(_pin)
    if pin is None:
        raise _pin_not_found()
    return pin.as_dict()


@router.delete(
    "/workspace/pins/{pin_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Unpin one of your pinned cards"
)
async def delete_pin(pin_id: str, user: TokenPayload = Depends(get_current_user)) -> Response:
    store = _workspace()
    if not await _store_call(store.unpin, user.sub, pin_id[:40]):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pin not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/history", summary="Clear conversation history for a session")
async def clear_chat_history(
    session_id: str | None = None,
    user: TokenPayload = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Clear the conversation history for the given session_id (or the
    default session if none is provided). The next message will start
    a fresh conversation. Only clears history owned by the authenticated user.
    """
    key = f"{user.sub}:{session_id}" if session_id else user.sub
    if key in _agents:
        try:
            _agents[key]._history = []
        except Exception as exc:
            # The session label is client supplied and may itself contain a
            # secret. Do not print it (or an exception that may include it)
            # during a routine cleanup failure.
            logger.debug("Chat history clear failed (%s)", type(exc).__name__)
        del _agents[key]
    # Clearing this conversation ends exactly this session's short-lived
    # memory, including any turn it was in. Episodic, project, long-term and
    # another tab's memory are unaffected.
    from ai.memory import tiers

    tiers.end_session(user.sub, session_id=key)
    return {"cleared": True, "session_id": key}


def _fallback_status() -> dict:
    """What answers when no model can: local retrieval, labelled as not a model."""
    from ai.assistant import corpus_sources, rerank, retrieval

    try:
        corpus = corpus_sources.governance_status()
    except Exception as exc:  # the status page must never fail because governance reporting did
        corpus = {
            "registry": "unknown",
            "degraded": True,
            "degraded_reason": type(exc).__name__,
            "licence_approver": {"mode": "unknown"},
            "pins": {},
        }
    return {
        "mode": "retrieval",
        "is_language_model": False,
        "label": retrieval.LABEL,
        "min_confidence": retrieval.MIN_CONFIDENCE,
        "lookups": "read-only, as the signed-in user, under the approved chat agent",
        "reranker": rerank.status(),
        "corpus": corpus,
    }


def _ai_enhancements_status(reranker_status: dict[str, Any] | None = None) -> dict[str, Any]:
    """Non-sensitive status snapshot of inference, memory, safety classifier, reranker, and GraphRAG."""
    from ai.assistant import enhanced_inference, rerank, user_memory
    from ai.graph import corpus_graph
    from ai.guardrails import safety_model

    return {
        "inference": enhanced_inference.status_dict(),
        "memory_context": user_memory.status_dict(),
        "safety_model": safety_model.status(),
        "reranker": reranker_status if reranker_status is not None else rerank.status(),
        "graphrag": corpus_graph.status(),
    }


@router.get("/status", summary="AI chat readiness check")
async def chat_status(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the readiness state of the AI chat endpoint.

    Reports what the gateway would actually do: which model would answer chat,
    whether a model that can see images is reachable, whether the local model
    is up, and — when nothing can answer — why, in words an operator can act
    on. Vendor names and booleans only; never a key or a URL.

    Probes the local runtime; makes no paid model call.
    Any authenticated user may call this.
    """
    from datetime import datetime

    from ai.assistant.routing import routing_status

    # Off the event loop (it probes the local model server); see ai_chat.
    routing = await asyncio.to_thread(routing_status)
    # Cold, this builds the retrieval index and reads corpus governance:
    # measured 6.9 s on the event loop the first time.
    fallback = await asyncio.to_thread(_fallback_status)
    enhancements = await asyncio.to_thread(_ai_enhancements_status, fallback.get("reranker"))
    api_key_set = bool(routing["available"])
    model = routing["model"]

    def _agent_importable() -> str | None:
        try:
            import brain.llm_agent  # availability check only  # pylint: disable=unused-import  # noqa: F401
        except ImportError as exc:
            logger.debug("LLM agent import failed: %s", exc)
            return "LLM agent unavailable — check server logs"
        return None

    # A cold import of the agent module is seconds of work; not on the loop.
    llm_error = await asyncio.to_thread(_agent_importable)
    llm_available = llm_error is None

    _start_prefix_warm_once()
    # Count active sessions for this user
    user_sessions = [k for k in _agents if k.startswith(f"{user.sub}:") or k == user.sub]

    ready = api_key_set and llm_available

    return {
        "ready": ready,
        "api_key_configured": api_key_set,
        "llm_available": llm_available,
        "model": model,
        "backend": routing["backend"],
        "vision": routing["vision"],
        "local": routing["local"],
        "egress": routing["egress"],
        "chain": routing["chain"].get("reasoning", []),
        # Every model that could answer, its state, and which one is answering
        # (owner decision 2026-12-07). `model` above stays the first chain leg.
        "candidates": routing.get("candidates", []),
        "detail": routing["detail"],
        "active_sessions": len(user_sessions),
        "max_history_turns": int(os.getenv("CHAT_MAX_HISTORY_TURNS", "20")),
        "streaming": True,
        # Measured on this process: time to first token, prompt tokens and the
        # answering leg of recent turns, and the prompt profile in force.
        "latency": latency.snapshot(),
        "fallback": fallback,
        "inference": enhancements["inference"],
        "memory_context": enhancements["memory_context"],
        "safety_model": enhancements["safety_model"],
        "reranker": enhancements["reranker"],
        "graphrag": enhancements["graphrag"],
        # The chat profile this caller gets, decided from the token's role
        # (ai/assistant/conversations.py::profile_for_role), never by the client.
        "profile": _profile_of(user),
        "error": llm_error,
        "checked_at": datetime.now(UTC).isoformat(),
    }


# ── proactive notices (Tier 3.2) ──────────────────────────────────────────────


class NoticesSeenRequest(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=100)


@router.get("/notices", summary="What the assistant raised on its own since you last looked")
async def chat_notices(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    """Notices the AI posted unprompted — today, the risk manager's own amber
    early warning (60% of the drawdown limit) and trading halts
    (``ai/assistant/proactive.py``). Each user's "seen" is their own; the
    audience matches ``GET /api/trading/risk``, which every signed-in user
    can read.
    """
    from ai.assistant import proactive

    return {"notices": proactive.unseen_for(user.sub)}


@router.post("/notices/seen", summary="Mark proactive notices seen")
async def chat_notices_seen(body: NoticesSeenRequest, user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    from ai.assistant import proactive

    return {"marked": proactive.mark_seen(user.sub, list(body.ids))}
