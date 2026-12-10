# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The chat's card path: a card from the deterministic selector, before the model answers.

On a weak CPU a 1B model takes tens of seconds to answer and is unreliable at
choosing a tool (``docs/ai/GENERATIVE_UI.md`` has the measurements). So the
card does not wait for it: ``ai.generative_ui.intent.select`` picks the one
read-only tool the words ask for, the governed loop runs it as the signed-in
user under the chat AgentSpec (``retrieval.lookup_outcome``), and the result
becomes a card. The model still answers in words, and any tool IT calls also
becomes a card; the same tool is never shown twice.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from ai.generative_ui.builders import tool_name
from ai.generative_ui.validator import attach

logger = logging.getLogger(__name__)

PREFETCH_TIMEOUT_S = 10.0


async def prefetch(message: str, caller: Any) -> dict[str, Any] | None:
    """The deterministic lookup for this message, with its card; ``None`` when none applies."""
    if caller is None:
        return None
    try:
        from ai.assistant.retrieval import lookup_outcome

        outcome = await lookup_outcome(message, caller, timeout_s=PREFETCH_TIMEOUT_S)
    except Exception as exc:  # a card is optional; the answer is not
        logger.warning("generative_ui: prefetch failed (%s)", type(exc).__name__)
        return None
    if outcome is None:
        return None
    outcome["source"] = "selector"
    attach([outcome])
    return outcome


async def settle(task: asyncio.Task[Any] | None, timeout_s: float = PREFETCH_TIMEOUT_S + 1.0) -> dict[str, Any] | None:
    """The prefetch result if it finishes within ``timeout_s``; never raises, never cancels a done task.

    The default outlasts the lookup's own bound (``PREFETCH_TIMEOUT_S``), so a
    model that answers faster than the lookup does not cost the turn its card.
    The prefetch started with the turn, so this adds at most the lookup's
    remaining time, and only to the ``done`` frame: the text has already streamed.
    """
    if task is None:
        return None
    try:
        return await asyncio.wait_for(asyncio.shield(task), timeout=timeout_s)
    except Exception:
        return None


#: Upper bound on the one-line card note (~45 tokens at chars/4).
NOTE_MAX_CHARS = 180


def card_note(message: str) -> str:
    """One line for the model on a turn whose card is shown beside its answer; "" otherwise.

    Names the card, never its figures (the model has not seen them, and a
    figure here would be a second, unvalidated copy). Tells the model not to
    contradict the card or look it up again.
    """
    from ai.assistant.retrieval import lookup_selection
    from ai.generative_ui.builders import TOOLS

    # The same predicate as ``prefetch``: a note never claims a card that is not shown.
    selection = lookup_selection(message or "")
    tool = selection[0] if selection else None
    if tool is None or tool not in TOOLS:
        return ""
    note = (
        f"A live '{TOOLS[tool][0]}' card is already shown beside your reply. "
        "Do not contradict its figures or look them up again; refer to the card."
    )
    return note[:NOTE_MAX_CHARS]


def merge(model_tools: list[dict[str, Any]] | None, prefetched: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The model's own tool outcomes, carded, plus the prefetched one unless the model ran the same tool."""
    # Non-dict entries (none come from the tool loop today) are passed through untouched.
    tools = attach([dict(t) if isinstance(t, dict) else t for t in (model_tools or [])])
    if prefetched is not None:
        seen = {tool_name(t.get("tool", "")) for t in tools if isinstance(t, dict)}
        if tool_name(prefetched.get("tool", "")) not in seen:
            tools.insert(0, prefetched)
    return tools


__all__ = ["NOTE_MAX_CHARS", "PREFETCH_TIMEOUT_S", "card_note", "merge", "prefetch", "settle"]
