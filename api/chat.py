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
from collections.abc import AsyncIterator
from datetime import timezone
from typing import Any, Literal
from uuid import UUID

UTC = timezone.utc

from api.auth import TokenPayload, get_current_user
from core.ai_quota import ai_quota
from ai.assistant.hub_context import HubChatContext
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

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
#: The stored head each cached agent's history was rebuilt at. `_agents` is a
#: cache of `ai/assistant/transcripts.py`, not the source of truth: when the
#: stored head differs (a restart, an eviction, a rewind on another worker),
#: the agent is rebuilt from the store before it answers.
_agent_heads: dict[str, str | None] = {}


# ── durable transcript (ai/assistant/transcripts.py) ──────────────────────────


def _label(session_id: str | None) -> str:
    """The client's session label as stored; the owner is always a separate column."""
    return session_id or ""


def _session_key(sub: str, session_id: str | None) -> str:
    return f"{sub}:{session_id}" if session_id else sub


def _store_or_none() -> Any:
    from ai.assistant import transcripts

    try:
        return transcripts.get_store()
    except transcripts.StoreUnavailable:
        return None


def _hydrate(agent: Any, key: str, owner: str, label: str) -> None:
    """Rebuild `agent`'s history from the store when its head is not the stored one.

    Never fails the turn: a store outage leaves the agent's in-process history
    as it was and is logged (type only — labels and content can be sensitive).
    """
    store = _store_or_none()
    if store is None:
        return
    try:
        conv = store.get(owner, label)
        head = conv["head_turn_id"] if conv else None
        if key in _agent_heads and _agent_heads[key] == head:
            return
        restore = getattr(agent, "restore_history", None)
        if callable(restore):
            restore(store.model_messages(owner, label))
        _agent_heads[key] = head
    except Exception as exc:
        logger.warning("chat transcript read skipped (%s)", type(exc).__name__)


def _record(key: str, owner: str, label: str, question: str, answer: str, meta: dict[str, Any]) -> bool:
    """Append one finished exchange. Never fails the turn; returns whether it was stored."""
    store = _store_or_none()
    if store is None:
        return False
    try:
        conv = store.append_exchange(owner, label, question, answer, meta=meta)
    except Exception as exc:
        _agent_heads.pop(key, None)
        logger.warning("chat transcript write skipped (%s)", type(exc).__name__)
        return False
    if key in _agents:
        _agent_heads[key] = conv["head_turn_id"]
    return True


def _asked(message: str, images: Any) -> str:
    """What the transcript keeps of a question: the text, and that there was an image."""
    return message if not images else f"{message}\n[attached {len(images)} image(s)]"


def _turn_meta(reply: Any) -> dict[str, Any]:
    """Who answered, never the content of a tool result (it stays out of history)."""
    return {
        "mode": getattr(reply, "mode", "model"),
        "provider": getattr(reply, "provider", None),
        "model": getattr(reply, "model", None),
        "tools": [str(t.get("tool")) for t in getattr(reply, "tools", ()) if isinstance(t, dict)],
    }


_OFFLINE_META = {"mode": "offline", "provider": None, "model": None, "tools": []}


async def _turn_context(hub_context: str, sub: str, message: str) -> str:
    """Per-turn context: the Hub state plus the caller's own relevant memories.

    `sub` is the authenticated user's, so the recall can only ever read the
    caller's memory (`ai/assistant/memory_context.py`). Ephemeral: never kept
    in history.
    """
    from ai.assistant.memory_context import memory_context

    recalled = await asyncio.to_thread(memory_context, sub, message)
    return "\n\n".join(part for part in (hub_context, recalled) if part)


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
        _agent_heads.pop(key, None)  # a new agent is always rebuilt from the store
        # Oldest first — dicts keep insertion order. Never the one just made.
        while len(_agents) > max(1, _MAX_AGENTS):
            oldest = next(iter(_agents))
            _agents.pop(oldest, None)
            _agent_locks.pop(oldest, None)
            _agent_heads.pop(oldest, None)
    return _agents[key], key


# ── routes ────────────────────────────────────────────────────────────────────


@router.post(
    "",
    response_model=ChatResponse,
    summary="Send a message to the AI assistant",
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

    session_key = _session_key(user.sub, body.session_id)
    label = _label(body.session_id)
    hub_context = format_hub_context(body.hub_context)

    # Refused before anything is spent or any agent is built.
    try:
        images = service.parse_images(body.images)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None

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

        if not routing.can_answer("reasoning"):
            status_now = routing.routing_status()
            offline_reply = await _fallback_reply(body.message, request, user.sub)
            experience_event_id = service.record_component_experience_output(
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
            await asyncio.to_thread(
                _record, session_key, user.sub, label, _asked(body.message, images), offline_reply, _OFFLINE_META
            )
            return ChatResponse(
                response=offline_reply,
                session_id=session_key,
                mode="offline",
                grounded=True,
                notice=status_now.get("detail") or routing.NO_MODEL_HELP,
                images_seen=False if images else None,
                experience_event_id=experience_event_id,
            )

        # Scope session key to the authenticated user so histories never bleed
        # across accounts even when callers omit session_id.
        agent, key = _get_agent(session_key)
        lock = _agent_locks.setdefault(key, asyncio.Lock())

        try:
            # Cap the round-trip so a slow/unreachable provider returns a clean
            # response instead of hanging until the client's request timeout
            # fires. Long enough for a local model on a CPU (CHAT_TIMEOUT_S).
            async with lock:
                await asyncio.to_thread(_hydrate, agent, key, user.sub, label)
                turn_context = await _turn_context(hub_context, user.sub, body.message)
                reply = await asyncio.wait_for(
                    service.converse(
                        agent,
                        message,
                        images,
                        extra_context=turn_context,
                        caller=caller_mod.from_request(request, user.sub),
                    ),
                    timeout=service.chat_timeout_s(),
                )
                if reply.mode != "partial":
                    await asyncio.to_thread(
                        _record, key, user.sub, label, _asked(body.message, images), reply.text, _turn_meta(reply)
                    )
        except Exception as exc:
            # Slow/failed provider (timeout, bad key, rate limit) — fall back to the
            # offline assistant so the user still gets a useful reply, and say why.
            logger.warning(
                "LLM chat unavailable (%s) — using offline assistant",
                type(exc).__name__,
            )
            offline_reply = await _fallback_reply(body.message, request, user.sub)
            experience_event_id = service.record_component_experience_output(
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
            await asyncio.to_thread(
                _record, key, user.sub, label, _asked(body.message, images), offline_reply, _OFFLINE_META
            )
            return ChatResponse(
                response=offline_reply,
                session_id=key,
                mode="offline",
                grounded=True,
                notice=(
                    f"The AI model did not answer within {service.chat_timeout_s():.0f}s."
                    if isinstance(exc, TimeoutError | asyncio.TimeoutError)
                    else "The AI model failed to answer; this is the platform's own reference."
                ),
                images_seen=False if images else None,
                experience_event_id=experience_event_id,
            )

        try_remember_assistant_reply(
            operator=user.sub,
            session_id=session_key,
            text=reply.text,
            source="api.chat:model",
            channel="chat",
        )
        experience_event_id = (
            service.record_component_experience_output(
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
        return ChatResponse(
            response=reply.text,
            session_id=key,
            provider=reply.provider,
            model=reply.model,
            mode=reply.mode,
            grounded=reply.grounded,
            notice=reply.notice,
            images_seen=reply.images_seen,
            tools=list(reply.tools),
            experience_event_id=experience_event_id,
        )
    finally:
        # Only the authenticated caller's current session: another tab may
        # still be mid-turn. The unscoped memory entries belong to other
        # lifecycles and are not part of this endpoint's cleanup.
        tiers.end_turn(user.sub, session_id=session_key)


async def _fallback_reply(message: str, request: Request | None, subject: str) -> str:
    """No model answered: retrieval over the platform reference (WP-7), plus
    the one matching read-only lookup run as the signed-in user under the
    approved chat AgentSpec. The reference text comes from
    ``api.brain._keyless_chat_reply`` so there is one offline wording."""
    from api import brain

    text = brain._keyless_chat_reply(message)
    try:
        from ai.assistant import caller as caller_mod
        from ai.assistant.retrieval import lookup, lookup_intent

        if request is not None and lookup_intent(message):
            looked = await lookup(message, caller_mod.from_request(request, subject))
            if looked:
                text = f"{looked}\n\n{text}"
    except Exception as exc:  # the offline path must always answer
        logger.warning("offline lookup skipped (%s)", type(exc).__name__)
    return text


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

    session_key = _session_key(user.sub, body.session_id)
    label = _label(body.session_id)
    hub_context = format_hub_context(body.hub_context)
    try:
        images = service.parse_images(body.images)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None

    try:
        message = await asyncio.to_thread(conversation_message, body.message, body.generation_id, user.sub)
    except WorkbenchContextError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None

    def encode(payload: dict) -> bytes:
        return (json.dumps(payload, default=str, separators=(",", ":")) + "\n").encode("utf-8")

    async def events() -> AsyncIterator[bytes]:
        try_remember_user_message(
            operator=user.sub,
            session_id=session_key,
            text=body.message,
            source="api.chat:stream",
            channel="chat",
        )
        try:
            if not routing.can_answer("reasoning"):
                status_now = routing.routing_status()
                offline_reply = await _fallback_reply(body.message, request, user.sub)
                experience_event_id = service.record_component_experience_output(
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
                await asyncio.to_thread(
                    _record, session_key, user.sub, label, _asked(body.message, images), offline_reply, _OFFLINE_META
                )
                yield encode({"type": "delta", "text": offline_reply})
                yield encode(
                    {
                        "type": "done",
                        "response": offline_reply,
                        "session_id": session_key,
                        "mode": "offline",
                        "grounded": True,
                        "notice": status_now.get("detail") or routing.NO_MODEL_HELP,
                        "images_seen": False if images else None,
                        "tools": [],
                        "experience_event_id": experience_event_id,
                    }
                )
                return

            agent, key = _get_agent(session_key)
            lock = _agent_locks.setdefault(key, asyncio.Lock())
            queue: asyncio.Queue[str] = asyncio.Queue()
            emitted: list[str] = []

            async def emit(piece: str) -> None:
                if piece:
                    await queue.put(piece)

            async def invoke() -> Any:
                async with lock:
                    await asyncio.to_thread(_hydrate, agent, key, user.sub, label)
                    turn_context = await _turn_context(hub_context, user.sub, body.message)
                    streamed = await asyncio.wait_for(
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
                    if streamed is not None and streamed.mode != "partial":
                        await asyncio.to_thread(
                            _record,
                            key,
                            user.sub,
                            label,
                            _asked(body.message, images),
                            streamed.text,
                            _turn_meta(streamed),
                        )
                    return streamed

            task = asyncio.create_task(invoke(), name=f"chat-stream:{user.sub}")
            try:
                while not task.done() or not queue.empty():
                    if not queue.empty():
                        piece = queue.get_nowait()
                        emitted.append(piece)
                        yield encode({"type": "delta", "text": piece})
                        continue

                    next_piece = asyncio.create_task(queue.get())
                    done, _pending = await asyncio.wait(
                        {next_piece, task},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if next_piece in done:
                        piece = next_piece.result()
                        emitted.append(piece)
                        yield encode({"type": "delta", "text": piece})
                    else:
                        next_piece.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await next_piece

                reply = await task
                if reply is None:
                    yield encode(
                        {
                            "type": "error",
                            "message": "The model stream returned no response.",
                            "partial": True,
                        }
                    )
                    return
            except asyncio.CancelledError:
                task.cancel()
                raise
            except Exception as exc:
                task.cancel()
                logger.warning("Streaming LLM chat unavailable (%s)", type(exc).__name__)
                if emitted:
                    yield encode(
                        {
                            "type": "error",
                            "message": (
                                f"The model stream stopped before it completed within {service.chat_timeout_s():.0f}s."
                                if isinstance(exc, (TimeoutError, asyncio.TimeoutError))
                                else "The model stream stopped before it completed."
                            ),
                            "partial": True,
                        }
                    )
                    return

                offline_reply = await _fallback_reply(body.message, request, user.sub)
                experience_event_id = service.record_component_experience_output(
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
                await asyncio.to_thread(
                    _record, key, user.sub, label, _asked(body.message, images), offline_reply, _OFFLINE_META
                )
                yield encode({"type": "delta", "text": offline_reply})
                yield encode(
                    {
                        "type": "done",
                        "response": offline_reply,
                        "session_id": key,
                        "mode": "offline",
                        "grounded": True,
                        "notice": (
                            f"The AI model did not answer within {service.chat_timeout_s():.0f}s."
                            if isinstance(exc, (TimeoutError, asyncio.TimeoutError))
                            else "The AI model failed to answer; this is the platform's own reference."
                        ),
                        "images_seen": False if images else None,
                        "tools": [],
                        "experience_event_id": experience_event_id,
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
                experience_event_id = service.record_component_experience_output(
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
                    "tools": list(reply.tools),
                    "experience_event_id": experience_event_id,
                }
            )
        finally:
            tiers.end_turn(user.sub, session_id=session_key)

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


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
    # The durable transcript of exactly this conversation is deleted too: a
    # "clear" that left the text rewindable would be a control that does
    # nothing. Branches made from it keep their own turns (see transcripts.clear).
    _agent_heads.pop(key, None)
    deleted: int | None = None
    store = _store_or_none()
    if store is not None:
        lock = _agent_locks.setdefault(key, asyncio.Lock())
        async with lock:
            try:
                deleted = await asyncio.to_thread(store.clear, user.sub, _label(session_id))
            except _transcripts().TranscriptError:
                deleted = 0  # a label the store could never have held
            except Exception as exc:
                logger.warning("chat transcript clear failed (%s)", type(exc).__name__)
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="The stored conversation could not be deleted; try again.",
                ) from None
    return {"cleared": True, "session_id": key, "transcript_deleted": deleted}


# ── conversations: resume, rewind, branch, compact ────────────────────────────


def _transcripts() -> Any:
    from ai.assistant import transcripts

    return transcripts


def _require_store() -> Any:
    store = _store_or_none()
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Conversation history is not durable on this deployment (no database is bound).",
        )
    return store


def _http_for(exc: Exception) -> HTTPException:
    t = _transcripts()
    if isinstance(exc, (t.TurnNotFound, t.ConversationNotFound)):
        # Another owner's turn or conversation is "not found", never "forbidden".
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such conversation or turn.")
    if isinstance(exc, t.HeadMoved):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, t.TranscriptLimit):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, t.CompactionFailed):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    if isinstance(exc, t.TranscriptError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    logger.warning("chat transcript operation failed (%s)", type(exc).__name__)
    return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Conversation history is unavailable.")


_TurnId = Field(None, min_length=1, max_length=64, pattern=r"^t[0-9a-f]{32}$")


class RewindRequest(BaseModel):
    session_id: str | None = Field(None, max_length=128)
    #: The answer to continue from; null starts the conversation again (nothing is deleted).
    turn_id: str | None = _TurnId


class BranchRequest(BaseModel):
    session_id: str | None = Field(None, max_length=128)
    turn_id: str = Field(..., min_length=1, max_length=64, pattern=r"^t[0-9a-f]{32}$")
    #: Label of the new conversation; generated when omitted.
    new_session_id: str | None = Field(None, min_length=1, max_length=128)


class CompactRequest(BaseModel):
    session_id: str | None = Field(None, max_length=128)
    keep_last: int = Field(6, ge=0, le=200)
    #: "extractive" (no model, deterministic) or "model" (the chat chain, billed as a chat turn).
    summariser: Literal["extractive", "model"] = "extractive"


async def _locked(sub: str, session_id: str | None, fn: Any, *args: Any) -> Any:
    """Run a store operation under the same per-conversation lock a turn holds."""
    key = _session_key(sub, session_id)
    lock = _agent_locks.setdefault(key, asyncio.Lock())
    async with lock:
        try:
            return await asyncio.to_thread(fn, *args)
        except HTTPException:
            raise
        except Exception as exc:
            raise _http_for(exc) from None
        finally:
            # The next turn rebuilds this conversation's agent from the store.
            _agent_heads.pop(key, None)


@router.get("/conversations", summary="List your stored assistant conversations")
async def list_conversations(user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    store = _require_store()
    try:
        rows = await asyncio.to_thread(store.list_conversations, user.sub)
    except Exception as exc:
        raise _http_for(exc) from None
    return {"durable": True, "conversations": rows}


@router.get("/conversation", summary="Resume a conversation: its current turns (and optionally its whole tree)")
async def get_conversation(
    session_id: str | None = None,
    tree: bool = False,
    user: TokenPayload = Depends(get_current_user),
) -> dict[str, Any]:
    store = _require_store()
    label = _label(session_id)
    if len(label) > _transcripts().MAX_LABEL_CHARS:
        return {"durable": True, "conversation": None, "turns": [], "truncated": False, "tree": [] if tree else None}
    try:
        current = await asyncio.to_thread(store.path, user.sub, label)
        all_turns = await asyncio.to_thread(store.tree, user.sub, label) if tree else None
    except Exception as exc:
        raise _http_for(exc) from None
    return {"durable": True, **current, "tree": all_turns}


@router.post("/conversation/rewind", summary="Continue a conversation from an earlier answer (nothing is deleted)")
async def rewind_conversation(body: RewindRequest, user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    store = _require_store()
    conv = await _locked(user.sub, body.session_id, store.rewind, user.sub, _label(body.session_id), body.turn_id)
    return {"conversation": conv}


@router.post("/conversation/branch", summary="Fork a conversation from an earlier answer into a new one")
async def branch_conversation(body: BranchRequest, user: TokenPayload = Depends(get_current_user)) -> dict[str, Any]:
    store = _require_store()

    def _branch() -> dict[str, Any]:
        return store.branch(user.sub, _label(body.session_id), body.turn_id, new_label=body.new_session_id)

    conv = await _locked(user.sub, body.session_id, _branch)
    return {"conversation": conv, "session_id": conv["label"]}


async def _model_summary(owner: str, inputs: list[dict[str, Any]]) -> str:
    """Summarise with the chat chain. The turns are sent fenced, as data."""
    from ai.assistant import service
    from ai.guardrails.untrusted import guard
    from brain.llm_agent import make_chat_agent

    agent = make_chat_agent(operator=owner)
    transcript = "\n".join(f"{t.get('role')}: {t.get('content')}" for t in inputs)
    prompt = (
        "Summarise the conversation excerpt below in at most 200 words for your own later reference: "
        "facts the user stated, decisions, open questions. Do not add anything that is not in it.\n\n"
        + guard(transcript, "conversation_to_summarise").fenced
    )
    text = await asyncio.wait_for(agent.chat(prompt, persist=False), timeout=service.chat_timeout_s())
    if getattr(agent, "last_error", None):
        raise RuntimeError("the model did not answer")
    return text


@router.post("/conversation/compact", summary="Summarise the older part of a conversation (history is kept)")
async def compact_conversation(
    body: CompactRequest,
    user: TokenPayload = Depends(ai_quota(feature="chat")),
) -> dict[str, Any]:
    store = _require_store()
    t = _transcripts()
    label = _label(body.session_id)
    key = _session_key(user.sub, body.session_id)
    lock = _agent_locks.setdefault(key, asyncio.Lock())
    async with lock:
        try:
            plan = await asyncio.to_thread(store.compaction_plan, user.sub, label, keep_last=body.keep_last)
            if body.summariser == "model":
                try:
                    text = await _model_summary(user.sub, plan["inputs"])
                except Exception as exc:
                    raise t.CompactionFailed(
                        f"the model summariser failed ({type(exc).__name__}); history is unchanged"
                    ) from None
                summariser_id = "model:chat-chain"
            else:
                text = t.extractive_summary(plan["inputs"])
                summariser_id = t.EXTRACTIVE_SUMMARISER
            summary = await asyncio.to_thread(
                store.record_summary, user.sub, label, plan, text, summariser_id=summariser_id
            )
        except HTTPException:
            raise
        except Exception as exc:
            raise _http_for(exc) from None
        finally:
            _agent_heads.pop(key, None)
    return {"summary": summary}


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

    routing = routing_status()
    api_key_set = bool(routing["available"])
    model = routing["model"]

    llm_available = False
    llm_error: str | None = None
    try:
        import brain.llm_agent  # availability check only  # pylint: disable=unused-import  # noqa: F401

        llm_available = True
    except ImportError as exc:
        logger.debug("LLM agent import failed: %s", exc)
        llm_error = "LLM agent unavailable — check server logs"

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
        "detail": routing["detail"],
        "active_sessions": len(user_sessions),
        "max_history_turns": int(os.getenv("CHAT_MAX_HISTORY_TURNS", "20")),
        "streaming": True,
        "history": {"durable": _store_or_none() is not None},
        "fallback": _fallback_status(),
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
