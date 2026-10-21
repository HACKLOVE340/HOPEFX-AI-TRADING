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

import base64
import binascii
import logging
import os
import re
from dataclasses import dataclass
from typing import Any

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


def chat_tools_enabled() -> bool:
    """Whether chat may call its read-only lookup tools. On unless switched off."""
    return os.getenv("CHAT_TOOLS_ENABLED", "true").strip().lower() not in ("0", "false", "no", "off")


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
        except (binascii.Error, ValueError):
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


async def converse(
    agent: Any,
    message: str,
    images: tuple[Any, ...] = (),
    *,
    extra_context: str = "",
    caller: Any = None,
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

    notice: str | None = None
    images_seen: bool | None = None
    tools: list[dict[str, Any]] = []
    agent.last_response = None
    agent.last_error = None

    send_message, send_images = message, images
    if images:
        if vision_leg() is not None:
            images_seen = True
        else:
            send_message, send_images = message + _unseen_image_note(len(images)), ()
            images_seen = False
            notice = f"Your image was not read. {VISION_HELP}"

    if caller is not None and chat_tools_enabled() and hasattr(agent, "remember_exchange"):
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
    else:
        text = await agent.chat(send_message, extra_context=extra_context)

    failure = getattr(agent, "last_error", None)
    if failure:
        # The agent turns a gateway failure into a sentence rather than an
        # exception. That sentence is honest but bare; the offline path adds the
        # platform's own reference and the fix.
        return offline_reply(message, detail=str(failure), images_seen=False if images else None)
    response = getattr(agent, "last_response", None)
    if response is None:
        # Something answered that does not report its author (a test double,
        # an older agent). Say so rather than inventing a provider.
        return AssistantReply(text=text, mode="model", images_seen=images_seen, notice=notice, tools=tuple(tools))

    downgraded = getattr(response, "downgraded_from", None)
    if downgraded and not notice:
        notice = (
            f"Answered by the fallback model ({response.provider}/{response.model}) because "
            f"{downgraded} was unavailable ({getattr(response, 'downgrade_reason', '') or 'unavailable'})."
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
    )


async def converse_stream(
    agent: Any,
    message: str,
    images: tuple[Any, ...] = (),
    *,
    extra_context: str = "",
    caller: Any = None,
    emit: Any,
) -> AssistantReply:
    """Stream one turn while preserving routing, tools, history and attribution."""
    from ai.assistant.routing import VISION_HELP, vision_leg

    notice: str | None = None
    images_seen: bool | None = None
    tools: list[dict[str, Any]] = []
    agent.last_response = None
    agent.last_error = None

    send_message, send_images = message, images
    if images:
        if vision_leg() is not None:
            images_seen = True
        else:
            send_message, send_images = message + _unseen_image_note(len(images)), ()
            images_seen = False
            notice = f"Your image was not read. {VISION_HELP}"

    if caller is not None and chat_tools_enabled() and hasattr(agent, "remember_exchange"):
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
            return AssistantReply(
                text=text,
                mode="partial",
                grounded=getattr(agent, "_platform_context", None) is not None,
                notice=f"The model stream ended before a complete answer: {failure}",
                images_seen=images_seen,
                tools=tuple(tools),
            )
        return offline_reply(message, detail=str(failure), images_seen=False if images else None)

    response = getattr(agent, "last_response", None)
    if response is None:
        return AssistantReply(
            text=text,
            mode="model",
            grounded=getattr(agent, "_platform_context", None) is not None,
            notice=notice,
            images_seen=images_seen,
            tools=tuple(tools),
        )

    downgraded = getattr(response, "downgraded_from", None)
    if downgraded and not notice:
        notice = (
            f"Answered by the fallback model ({response.provider}/{response.model}) because "
            f"{downgraded} was unavailable ({getattr(response, 'downgrade_reason', '') or 'unavailable'})."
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
    )


_CODE_REF = re.compile(r"\s*\[[^\]]*(?:\.py|\.ts|\.json|\.md|CLAUDE)[^\]]*\]")


def offline_text(message: str) -> str:
    """The platform answering from its own reference, with no model at all.

    Replaces a rule table that pointed users at a "Risk page", a "Positions
    page" and "Markets → XAUUSD" — none of which exist in the app. Everything
    here comes from the curated facts and the derived page catalogue, so every
    page it names is a page that exists.
    """
    from ai.assistant.knowledge import facts_matching, pages_matching

    facts = facts_matching(message, limit=1)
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
            "Try asking about a page or a feature by name, or open the AI Assistant (/ai-assistant)."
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


__all__ = [
    "MAX_IMAGES",
    "AssistantReply",
    "chat_timeout_s",
    "converse",
    "offline_reply",
    "offline_text",
    "parse_images",
]
