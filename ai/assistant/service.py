# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One conversation path for every AI page that chats.

``POST /api/chat`` (the AI Assistant page and the support widget) and
``POST /api/brain/chat`` each built their own agent their own way: one from a
per-process dict with no lock and no bound, one from the hardened per-user
registry; both chose a backend from two environment variables; neither told
the model anything about the platform; neither could carry an image. The owner
saw the sum of that as "you cannot chat there".

Both routes now come here, so they share, by construction:

* **routing** — ``brain.llm_agent.make_chat_agent`` builds
  ``LLMAgent(backend="gateway")`` (``ai`` may not import ``brain``, so the
  factory lives on the agent's side): the chain on AI Core decides
  which model answers, with fall-through, ceilings, guardrails and audit;
* **grounding** — the platform reference from ``ai.assistant.knowledge`` on
  every turn, with the live model routing in it;
* **images** — validated once, sent to the vision chain when a model there can
  see, and acknowledged — never silently dropped — when none can;
* **attribution** — every reply says which vendor and model wrote it, or that
  no model did and why.
"""

from __future__ import annotations

import re

import asyncio
import base64
import hashlib
import json
import logging
import math
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

logger = logging.getLogger(__name__)

#: Images per message. Each one is a vision-token bill; four covers "compare
#: these charts" without making one message a budget event.
MAX_IMAGES = 4

_DATA_URL = re.compile(r"^data:(?P<type>[\w/+.-]+);base64,", re.I)


@dataclass(frozen=True)
class AssistantReply:
    """What a chat route returns, whatever answered."""

    text: str
    #: "model" — a model answered; "offline" — none could, and the platform's
    #: own reference answered instead.
    mode: str
    provider: str | None = None
    model: str | None = None
    grounded: bool = False
    #: Something the user should know about THIS answer: the image was not
    #: read, the model is local, the primary was down. None when nothing.
    notice: str | None = None
    #: True — the image reached a model that can see; False — it did not;
    #: None — no image was attached.
    images_seen: bool | None = None
    #: The tools this turn called (`ai/assistant/agentic.py`), in order:
    #: {tool, ok, data, error}. Empty when none were called.
    tools: tuple[dict[str, Any], ...] = ()
    #: What a specialist handoff did (`ai/assistant/handoff.py`): results are
    #: fenced text, refusals are named. None unless CHAT_ORCHESTRATOR_ENABLED
    #: is on and the route declared steps for this turn.
    handoff: dict[str, Any] | None = None
    #: Metadata from optional inference amplification (`ai/assistant/enhanced_inference.py`),
    #: populated when CHAT_INFERENCE_MODE != 'off'. None by default.
    inference_meta: dict[str, Any] | None = None


def chat_timeout_s() -> float:
    """How long one chat turn may take, end to end.

    Was a hard-coded 25 s in ``api/chat.py``. A local 8B model on a CPU-only
    VPS routinely takes longer than that to answer a grounded question, so the
    assistant timed out and fell back to the canned offline reply on exactly
    the deployment the owner runs. Configurable, and long enough for local.
    """
    try:
        return max(5.0, float(os.getenv("CHAT_TIMEOUT_S", "90") or 90))
    except ValueError:
        return 90.0


#: Default per-model cap. On the owner's CPU sandbox a 3B model evaluated
#: prompts at ~13 tokens/s (3,700 tokens took 278 s), so a ~1,000-token chat
#: prompt needs ~75 s before its first token: 60 s hands a stalled model over
#: and still leaves the next one time inside CHAT_TIMEOUT_S=120.
DEFAULT_CHAT_LEG_TIMEOUT_S = 60.0


def chat_leg_timeout_s() -> float | None:
    """How long one model may take before the next local model is asked.

    Applies only while another model can still answer (`ai.gateway.client`);
    the last one always gets the whole turn. ``CHAT_LEG_TIMEOUT_S=0`` turns it
    off, leaving one deadline for the turn.
    """
    raw = (os.getenv("CHAT_LEG_TIMEOUT_S", "") or "").strip()
    if not raw:
        return DEFAULT_CHAT_LEG_TIMEOUT_S
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_CHAT_LEG_TIMEOUT_S
    return value if math.isfinite(value) and value > 0 else None


def chat_tools_enabled() -> bool:
    """Whether chat may call its read-only lookup tools. On unless switched off."""
    return os.getenv("CHAT_TOOLS_ENABLED", "true").strip().lower() not in ("0", "false", "no", "off")


def _wants_tools(message: str, images: tuple[Any, ...], caller: Any, agent: Any) -> bool:
    """Whether this turn runs the tool planner.

    Not for small talk: "hi" has no lookup to plan, and the tool protocol adds
    ~400 prompt tokens a CPU model must evaluate before its first word
    (``ai.assistant.turn_kind``). An image turn keeps the planner as before.
    """
    if caller is None or not chat_tools_enabled() or not hasattr(agent, "remember_exchange"):
        return False
    if not images:
        from ai.assistant.turn_kind import is_small_talk

        if is_small_talk(message):
            return False
        # On a local model the protocol is ~400 prompt tokens (~35 s at the
        # measured 11.8 tokens/s) and a tool turn costs a second model call; a
        # question that names no live account or platform state cannot use it.
        from ai.assistant import latency

        if latency.local_profile() and not latency.needs_lookup(message):
            return False
    return True


async def _maybe_hand_off(message: str, steps: Any, caller: Any) -> dict[str, Any] | None:
    """Run declared specialist steps for this turn, or None.

    None — with nothing imported and nothing published — unless the route
    declared steps, a signed-in caller is bound, and CHAT_ORCHESTRATOR_ENABLED
    is on. The flag is read through the handoff module only after the cheap
    checks, so a default deployment never loads it.
    """
    if not steps or caller is None:
        return None
    from ai.assistant import handoff as handoff_mod

    if not handoff_mod.chat_orchestrator_enabled():
        return None
    import asyncio

    operator = caller.subject
    budget = handoff_mod.handoff_timeout_s()
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(handoff_mod.hand_off, message[:200] or "chat turn", tuple(steps), operator=operator),
            timeout=budget + 2.0,
        )
    except Exception as exc:
        logger.warning("chat handoff did not complete (%s)", type(exc).__name__)
        return {
            "request": message[:200],
            "results": {},
            "refused": [{"task_id": "*", "why": type(exc).__name__}],
            "missing": [],
            "complete": False,
        }


def parse_images(raw: list[Any] | None) -> tuple[Any, ...]:
    """Validate attached images into gateway ``ImageRef``s, or raise ValueError.

    Accepts plain base64 or a ``data:`` URL (what a browser's FileReader
    produces). Refuses before anything is spent: too many, an unsupported type,
    bytes that are not base64, or a frame over the gateway's size ceiling.
    """
    from ai.gateway.client import ImageRef

    items = list(raw or [])
    if not items:
        return ()
    if len(items) > MAX_IMAGES:
        raise ValueError(f"at most {MAX_IMAGES} images per message; {len(items)} were attached")
    refs: list[Any] = []
    for index, item in enumerate(items, start=1):
        media_type = str(
            getattr(item, "media_type", None) or (item.get("media_type") if isinstance(item, dict) else "") or ""
        )
        data = str(getattr(item, "data_b64", None) or (item.get("data_b64") if isinstance(item, dict) else "") or "")
        match = _DATA_URL.match(data)
        if match:
            media_type = media_type or match.group("type")
            data = data[match.end() :]
        data = "".join(data.split())
        try:
            base64.b64decode(data, validate=True)
        except ValueError:
            raise ValueError(f"image {index} is not valid base64") from None
        try:
            refs.append(ImageRef(media_type=media_type.lower(), data_b64=data))
        except ValueError as exc:
            raise ValueError(f"image {index}: {exc}") from None
    return tuple(refs)


def _unseen_image_note(count: int) -> str:
    return (
        f"\n\n[The user attached {count} image(s), but no model that can see images is available on this "
        "deployment, so you cannot see them. Do not describe or guess their contents; if the question depends "
        "on the image, say plainly that you cannot see it.]"
    )


def _emit_chat_span(
    *,
    mode: str,
    provider: str | None,
    model: str | None,
    tool_count: int,
    memory_items_included: int,
    inference_mode: str,
    started_perf: float,
    success: bool,
) -> None:
    try:
        from ai.gateway.genai_semconv import emit_chat_turn_span

        emit_chat_turn_span(
            mode=mode,
            provider=provider,
            model=model,
            tool_count=tool_count,
            memory_items_included=memory_items_included,
            inference_mode=inference_mode,
            duration_ms=max(0.0, (time.perf_counter() - started_perf) * 1000.0),
            success=success,
        )
    except Exception:
        logger.debug("Chat turn OTel span emission skipped", exc_info=True)


async def converse(
    agent: Any,
    message: str,
    images: tuple[Any, ...] = (),
    *,
    extra_context: str = "",
    caller: Any = None,
    handoff_steps: Any = (),
) -> AssistantReply:
    """One turn on `agent`, routed, grounded and attributed.

    `caller` (``ai.assistant.caller.UserCaller``, bound by the route from the
    request it is serving) lets the model call the read-only chat tools as that
    user (``ai.assistant.agentic``). Without one — or with
    ``CHAT_TOOLS_ENABLED=false`` — the turn is exactly the plain chat it was.

    Never raises for a model failure: an unreachable chain becomes an offline
    reply that says so. The caller still owns the timeout and the per-turn lock.
    """
    from ai.assistant.routing import VISION_HELP, vision_leg

    started_perf = time.perf_counter()
    notice: str | None = None
    images_seen: bool | None = None
    tools: list[dict[str, Any]] = []
    agent.last_response = None
    agent.last_error = None

    handoff = await _maybe_hand_off(message, handoff_steps, caller)
    if handoff is not None:
        from ai.assistant.handoff import as_context

        extra_context = (extra_context + "\n\n" if extra_context else "") + as_context(handoff)

    memory_items_included = 0
    if caller is not None:
        from ai.assistant import user_memory

        if user_memory.memory_context_enabled():
            mem_block, mem_stats = await asyncio.to_thread(
                user_memory.assemble_user_memory_block,
                getattr(caller, "subject", None),
                message,
                workspace_id=getattr(caller, "workspace_id", None),
            )
            memory_items_included = mem_stats["included"]
            if mem_block:
                extra_context = (extra_context + "\n\n" if extra_context else "") + mem_block

    send_message, send_images = message, images
    if images:
        if vision_leg() is not None:
            images_seen = True
        else:
            send_message, send_images = message + _unseen_image_note(len(images)), ()
            images_seen = False
            notice = f"Your image was not read. {VISION_HELP}"

    from ai.assistant import enhanced_inference

    inf_cfg = enhanced_inference.inference_config()
    inference_meta: dict[str, Any] | None = None

    if _wants_tools(message, images, caller, agent):
        from ai.assistant.agentic import converse_with_tools

        text, tools = await converse_with_tools(
            agent,
            send_message,
            send_images,
            caller,
            extra_context=extra_context,
            timeout_s=max(5.0, chat_timeout_s() - 5.0),
        )
    elif send_images:
        text = await agent.chat(send_message, images=send_images, extra_context=extra_context)
    elif inf_cfg.mode != "off":
        inf_result = await enhanced_inference.run_enhanced_chat(
            agent,
            send_message,
            extra_context=extra_context,
            config=inf_cfg,
        )
        text = inf_result.text
        inference_meta = inf_result.as_dict()
    else:
        text = await agent.chat(send_message, extra_context=extra_context)

    used_inference_mode = inf_cfg.mode if inference_meta is not None else "off"
    failure = getattr(agent, "last_error", None)
    if failure:
        # The agent turns a gateway failure into a sentence rather than an
        # exception. That sentence is honest but bare; the offline path adds the
        # platform's own reference and the fix.
        reply = offline_reply(message, detail=str(failure), images_seen=False if images else None)
        _emit_chat_span(
            mode=reply.mode,
            provider=reply.provider,
            model=reply.model,
            tool_count=len(tools),
            memory_items_included=memory_items_included,
            inference_mode=used_inference_mode,
            started_perf=started_perf,
            success=False,
        )
        return reply
    response = getattr(agent, "last_response", None)
    if response is None:
        # Something answered that does not report its author (a test double,
        # an older agent). Say so rather than inventing a provider.
        _emit_chat_span(
            mode="model",
            provider=None,
            model=None,
            tool_count=len(tools),
            memory_items_included=memory_items_included,
            inference_mode=used_inference_mode,
            started_perf=started_perf,
            success=True,
        )
        return AssistantReply(
            text=text,
            mode="model",
            images_seen=images_seen,
            notice=notice,
            tools=tuple(tools),
            handoff=handoff,
            inference_meta={**inference_meta, "memory_items": memory_items_included}
            if inference_meta is not None
            else None,
        )

    downgraded = getattr(response, "downgraded_from", None)
    if downgraded and not notice:
        notice = (
            f"Answered by the fallback model ({response.provider}/{response.model}) because "
            f"{downgraded} was unavailable ({getattr(response, 'downgrade_reason', '') or 'unavailable'})."
        )
    _emit_chat_span(
        mode="model",
        provider=response.provider,
        model=response.model,
        tool_count=len(tools),
        memory_items_included=memory_items_included,
        inference_mode=used_inference_mode,
        started_perf=started_perf,
        success=True,
    )
    return AssistantReply(
        text=text,
        mode="model",
        provider=response.provider,
        model=response.model,
        grounded=getattr(agent, "_platform_context", None) is not None,
        notice=notice,
        images_seen=images_seen,
        tools=tuple(tools),
        handoff=handoff,
        inference_meta=inference_meta,
    )


async def converse_stream(
    agent: Any,
    message: str,
    images: tuple[Any, ...] = (),
    *,
    extra_context: str = "",
    caller: Any = None,
    emit: Any,
    handoff_steps: Any = (),
) -> AssistantReply:
    """Stream one turn while preserving routing, tools, history and attribution."""
    from ai.assistant.routing import VISION_HELP, vision_leg

    started_perf = time.perf_counter()
    notice: str | None = None
    images_seen: bool | None = None
    tools: list[dict[str, Any]] = []
    agent.last_response = None
    agent.last_error = None

    handoff = await _maybe_hand_off(message, handoff_steps, caller)
    if handoff is not None:
        from ai.assistant.handoff import as_context

        extra_context = (extra_context + "\n\n" if extra_context else "") + as_context(handoff)

    memory_items_included = 0
    if caller is not None:
        from ai.assistant import user_memory

        if user_memory.memory_context_enabled():
            mem_block, mem_stats = await asyncio.to_thread(
                user_memory.assemble_user_memory_block,
                getattr(caller, "subject", None),
                message,
                workspace_id=getattr(caller, "workspace_id", None),
            )
            memory_items_included = mem_stats["included"]
            if mem_block:
                extra_context = (extra_context + "\n\n" if extra_context else "") + mem_block

    send_message, send_images = message, images
    if images:
        if vision_leg() is not None:
            images_seen = True
        else:
            send_message, send_images = message + _unseen_image_note(len(images)), ()
            images_seen = False
            notice = f"Your image was not read. {VISION_HELP}"

    from ai.assistant import enhanced_inference

    inf_cfg = enhanced_inference.inference_config()

    if _wants_tools(message, images, caller, agent):
        from ai.assistant.agentic import converse_with_tools_stream

        text, tools = await converse_with_tools_stream(
            agent,
            send_message,
            send_images,
            caller,
            extra_context=extra_context,
            emit=emit,
            timeout_s=max(5.0, chat_timeout_s() - 5.0),
        )
    elif not send_images and inf_cfg.mode != "off":
        inf_result = await enhanced_inference.run_enhanced_chat(
            agent,
            send_message,
            extra_context=extra_context,
            config=inf_cfg,
        )
        text = inf_result.text
        if text:
            await emit(text)
    else:
        pieces: list[str] = []
        async for piece in agent.stream_chat(
            send_message,
            images=send_images,
            extra_context=extra_context,
            timeout_s=max(5.0, chat_timeout_s() - 5.0),
        ):
            pieces.append(piece)
            await emit(piece)
        text = "".join(pieces)

    failure = getattr(agent, "last_error", None)
    if failure:
        if text.strip():
            _emit_chat_span(
                mode="partial",
                provider=None,
                model=None,
                tool_count=len(tools),
                memory_items_included=memory_items_included,
                inference_mode="off",
                started_perf=started_perf,
                success=False,
            )
            return AssistantReply(
                text=text,
                mode="partial",
                grounded=getattr(agent, "_platform_context", None) is not None,
                notice=f"The model stream ended before a complete answer: {failure}",
                images_seen=images_seen,
                tools=tuple(tools),
                handoff=handoff,
            )
        reply = offline_reply(message, detail=str(failure), images_seen=False if images else None)
        _emit_chat_span(
            mode=reply.mode,
            provider=reply.provider,
            model=reply.model,
            tool_count=len(tools),
            memory_items_included=memory_items_included,
            inference_mode="off",
            started_perf=started_perf,
            success=False,
        )
        return reply

    response = getattr(agent, "last_response", None)
    if response is None:
        _emit_chat_span(
            mode="model",
            provider=None,
            model=None,
            tool_count=len(tools),
            memory_items_included=memory_items_included,
            inference_mode="off",
            started_perf=started_perf,
            success=True,
        )
        return AssistantReply(
            text=text,
            mode="model",
            grounded=getattr(agent, "_platform_context", None) is not None,
            notice=notice,
            images_seen=images_seen,
            tools=tuple(tools),
            handoff=handoff,
        )

    downgraded = getattr(response, "downgraded_from", None)
    if downgraded and not notice:
        notice = (
            f"Answered by the fallback model ({response.provider}/{response.model}) because "
            f"{downgraded} was unavailable ({getattr(response, 'downgrade_reason', '') or 'unavailable'})."
        )
    _emit_chat_span(
        mode="model",
        provider=response.provider,
        model=response.model,
        tool_count=len(tools),
        memory_items_included=memory_items_included,
        inference_mode="off",
        started_perf=started_perf,
        success=True,
    )
    return AssistantReply(
        text=text,
        mode="model",
        provider=response.provider,
        model=response.model,
        grounded=getattr(agent, "_platform_context", None) is not None,
        notice=notice,
        images_seen=images_seen,
        tools=tuple(tools),
        handoff=handoff,
    )


_CODE_REF = re.compile(r"\s*\[[^\]]*(?:\.py|\.ts|\.json|\.md|CLAUDE)[^\]]*\]")
#: Questions that name the training/provenance machinery the lifecycle doc
#: documents — the only messages the whole-document lifecycle answer serves.
_LIFECYCLE_TOPIC = re.compile(
    r"\b(oof|out-of-fold|rl|ppo|provenance|washover|purged|learning lifecycle|serving_state|candidate ppo)\b",
    re.IGNORECASE,
)


_SMALL_TALK_OPENERS: dict[str, str] = {
    "greeting": "Hello.",
    "thanks": "You're welcome.",
    "goodbye": "Goodbye.",
}


def _small_talk_reply(message: str) -> str | None:
    """A fixed, labelled answer to "hi" / "thanks" / "bye" when no model answers.

    Retrieval abstained on "hi" ("I could not find an answer to that ... so I
    will not guess") — true, and useless as a reply to a greeting. This says
    what the platform can do instead, and carries the same label as every
    retrieval answer: it is not a language model speaking.
    """
    from ai.assistant.retrieval import LABEL
    from ai.assistant.turn_kind import small_talk_kind

    kind = small_talk_kind(message)
    if kind is None:
        return None
    return (
        f"{_SMALL_TALK_OPENERS[kind]} I can answer questions about this platform's pages, risk controls, "
        "AI models and features from its own reference. Ask about one by name."
        f"\n\n_{LABEL}_"
    )


def offline_text(message: str) -> str:
    """The platform answering from its own reference, with no model at all.

    Replaces a rule table that pointed users at a "Risk page", a "Positions
    page" and "Markets → XAUUSD" — none of which exist in the app. Everything
    here comes from the curated facts and the derived page catalogue, so every
    page it names is a page that exists.
    """
    from ai.assistant.knowledge import facts_matching, pages_matching

    small_talk = _small_talk_reply(message)
    if small_talk is not None:
        return small_talk

    facts = facts_matching(message, limit=1)
    # The shared-learning lifecycle is a technical, code-backed fact rather
    # than a user guide excerpt — worth keeping whole when the question is
    # actually about that machinery. It is NOT a catch-all: ranked loosely it
    # surfaced in the top matches for "What is my account balance?", and the
    # hijack below dumped the whole document over an unrelated question (the
    # 2026-11-06 live screenshot's wall of text). The branch now fires only
    # when the message names the machinery.
    if _LIFECYCLE_TOPIC.search(message):
        lifecycle = next(
            (
                fact
                for fact in facts_matching(message, limit=8)
                if fact.heading == "Shared ML/RL learning lifecycle (code-backed)"
            ),
            None,
        )
        if lifecycle is not None:
            body = _CODE_REF.sub("", lifecycle.body).strip()
            return f"**{lifecycle.heading}.** {body}"

    # WP-7: a cited, extractive answer by local retrieval, or an explicit
    # abstention — never the nearest unrelated fact.
    try:
        from ai.assistant.retrieval import answer as retrieval_answer

        return retrieval_answer(message).text
    except Exception as exc:  # retrieval is the better answer, not the last resort
        logger.warning("assistant retrieval failed (%s); using the plain reference", type(exc).__name__)

    pages = pages_matching(message, limit=4)
    parts: list[str] = []
    if facts:
        body = _CODE_REF.sub("", facts[0].body).strip()
        parts.append(f"**{facts[0].heading}.** {body}")
    if pages:
        parts.append(
            "Pages that may help:\n"
            + "\n".join(f"• **{p['label']}** ({p['path']}) — {p.get('description', '')}".rstrip(" —") for p in pages)
        )
    if not parts:
        parts.append(
            "I can describe the platform's pages, risk controls, AI models and features. "
            "Try asking about a page or feature by name, or open the AI Workspace Assistant tab (/ai-workspace?tab=assistant)."
        )
    return "\n\n".join(parts)


def offline_reply(message: str, *, detail: str | None = None, images_seen: bool | None = None) -> AssistantReply:
    from ai.assistant.routing import NO_MODEL_HELP

    note = (detail or "").strip() or NO_MODEL_HELP
    return AssistantReply(
        text=offline_text(message)
        + "\n\n_(Offline answer from the platform's own reference — no AI model answered. "
        + note
        + ")_",
        mode="offline",
        grounded=True,
        notice=note,
        images_seen=images_seen,
    )


def _assistant_knowledge_sha256() -> str:
    """Fingerprint the checked-in assistant reference without hashing user input."""
    from ai.assistant import knowledge

    docs = []
    for relative in knowledge.DOC_SOURCES:
        path = knowledge._ROOT / relative
        try:
            docs.append((relative, hashlib.sha256(path.read_bytes()).hexdigest()))
        except OSError:
            docs.append((relative, "missing"))
    material = {
        "rules": knowledge.RULES,
        "facts": [
            {"source": item.source, "heading": item.heading, "body": item.body} for item in knowledge.curated_facts()
        ],
        "pages": knowledge.page_catalogue(),
        "docs": docs,
        "prompt_contract": "hopefx.assistant.chat.prompt.v1",
    }
    encoded = json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def record_component_experience_output(
    *,
    tenant_id: str,
    text: str,
    mode: str,
    provider: str | None = None,
    model: str | None = None,
    tools: tuple[dict[str, Any], ...] | list[dict[str, Any]] = (),
    images_attached: bool = False,
    request_id: str | None = None,
    store: Any = None,
    retrieval_message: str | None = None,
) -> str | None:
    """Persist only assistant provenance, safe summary fields, and transient hashes.

    Raw messages, prompts, image data, tool results, and answer text are never
    persisted. The answer digest is one-way provenance; user feedback is recorded
    separately and must explicitly label this exact output event.
    """
    if os.getenv("AI_EXPERIENCE_RECORDING_ENABLED", "true").strip().lower() in {"0", "false", "no", "off"}:
        return None
    if not isinstance(tenant_id, str) or not tenant_id.strip() or not isinstance(text, str):
        return None

    try:
        from ai.learning.component_experience import (
            ComponentExperienceBridge,
            ComponentKind,
            sha256_transient_content,
        )
        from ai.learning.experience_store import DurableExperienceStore

        if store is None:
            from database.connection import SessionLocal

            store = DurableExperienceStore(SessionLocal, tenant_id=tenant_id)
        elif not isinstance(store, DurableExperienceStore):
            raise TypeError("store must be a DurableExperienceStore")
        elif store.tenant_id != tenant_id:
            raise ValueError("assistant experience store tenant mismatch")

        now = datetime.now(timezone.utc)
        turn_id = str(uuid4())
        if request_id:
            # Callers may supply a server-generated UUID to make a retried turn
            # idempotent; invalid client strings are never admitted as IDs.
            from contextlib import suppress
            from uuid import UUID

            with suppress(ValueError, TypeError, AttributeError):
                turn_id = str(UUID(str(request_id)))
        reference_hash = _assistant_knowledge_sha256()
        prompt_template_hash = hashlib.sha256(
            ("hopefx.assistant.chat.prompt.v1:" + reference_hash).encode("utf-8")
        ).hexdigest()
        safe_mode = mode if mode in {"offline", "model"} else "model"
        engine_identity = f"{provider or 'unknown'}:{model or 'unknown'}"
        engine_hash = hashlib.sha256(engine_identity.encode("utf-8")).hexdigest()
        core = {
            "tenant_id": tenant_id,
            "manifest_schema_version": "hopefx.assistant_context.v1",
            "source": "ai.assistant.knowledge",
            "knowledge_sha256": reference_hash,
            "prompt_template_sha256": prompt_template_hash,
            "mode": safe_mode,
            "engine_identity_sha256": engine_hash,
        }
        manifest_id = hashlib.sha256(
            json.dumps(core, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        manifest = {**core, "manifest_id": manifest_id}
        store.register_manifest(manifest, manifest_type="assistant_context")

        turn = store.append(
            event_type="assistant_turn",
            idempotency_key=f"assistant-turn:v1:{turn_id}",
            occurred_at=now,
            available_at=now,
            decision_id=turn_id,
            dataset_id=manifest_id,
            payload={
                "record_type": "assistant_turn",
                "record_schema_version": "assistant_turn.v1",
                "mode": safe_mode,
                "provider": provider or "unreported",
                "model": model or "unreported",
                "images_attached": bool(images_attached),
                "tool_count": len(tools),
                "knowledge_sha256": reference_hash,
                "engine_identity_sha256": engine_hash,
                "raw_content_persisted": False,
            },
        )
        kind = (
            ComponentKind.ASSISTANT_OFFLINE
            if safe_mode == "offline"
            else ComponentKind.AGENT
            if tools
            else ComponentKind.LLM
        )
        output = ComponentExperienceBridge(store).record_output(
            component_kind=kind,
            component_name="hopefx.assistant.chat",
            component_version="chat.v1",
            schema_version="assistant_output.v1",
            model_version=f"gateway-{engine_hash[:16]}",
            prompt_template_sha256=prompt_template_hash,
            occurred_at=now,
            available_at=now,
            input_manifest_id=manifest_id,
            input_event_id=turn.event_id,
            decision_id=turn_id,
            structured_output={"status": "answered", "availability": safe_mode},
            output_sha256=sha256_transient_content(text),
        )
        if retrieval_message and safe_mode == "offline":
            # WP-8: numeric candidate features only, keyed by this output, so a
            # later feedback label can train the reranker. No text is stored.
            from ai.assistant.rerank import record_shown

            record_shown(output.event_id, retrieval_message)
        return output.event_id
    except Exception as exc:
        # Persistence is an additive learning path. It must not take a useful
        # answer offline; the explicit warning prevents a failed write looking
        # like a successful contribution.
        logger.warning("assistant experience event was not recorded (%s)", type(exc).__name__)
        return None


def record_component_experience_feedback(
    *,
    tenant_id: str,
    output_event_id: str,
    label: str,
    store: Any = None,
) -> str:
    """Attach explicit user feedback to one assistant output in this tenant."""
    from ai.learning.component_experience import ComponentExperienceBridge, ComponentKind
    from ai.learning.experience_store import DurableExperienceStore, ExperienceValidationError

    if store is None:
        from database.connection import SessionLocal

        store = DurableExperienceStore(SessionLocal, tenant_id=tenant_id)
    elif not isinstance(store, DurableExperienceStore) or store.tenant_id != tenant_id:
        raise ExperienceValidationError("feedback store tenant mismatch")
    bridge = ComponentExperienceBridge(store)
    output = bridge.get_output_event(output_event_id)
    if output is None or output.payload.get("component_kind") not in {
        ComponentKind.LLM.value,
        ComponentKind.AGENT.value,
        ComponentKind.ASSISTANT_OFFLINE.value,
    }:
        raise ExperienceValidationError("assistant output event is absent or not feedback-eligible")
    result = bridge.record_feedback(
        output_event_id=output_event_id,
        label=label,
        occurred_at=datetime.now(timezone.utc),
    )
    return result.event_id


__all__ = [
    "MAX_IMAGES",
    "AssistantReply",
    "chat_timeout_s",
    "converse",
    "offline_reply",
    "offline_text",
    "parse_images",
    "record_component_experience_feedback",
    "record_component_experience_output",
]
