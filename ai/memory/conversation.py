# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Shared production writers for short-lived conversation memory.

Memory is useful context, not an availability dependency. The strict writers
raise when content cannot be safely stored; route-facing helpers catch that and
return False so a memory outage never turns into a chat outage.

## Every turn says which channel it arrived on

BOPS rows 5 and 7 ask memory to follow a person across channels. A turn reaches
this module from one surface, so the surface names it: `chat` from the assistant,
`app` by default. The workspace is whatever the caller has — the operator, today
— and is never inferred from the text of a message.

The channel is attribution, not permission. It decides what the assistant may
*say* about a recollection ("you told the chat on Tuesday"), and nothing about
what the caller may read: that stays keyed by operator in `ai/memory/tiers.py`.
"""

from __future__ import annotations

import logging

from ai.memory import tiers

logger = logging.getLogger(__name__)


def remember_user_message(
    *,
    operator: str,
    session_id: str,
    text: str,
    source: str,
    channel: str = "app",
    workspace_id: str | None = None,
) -> None:
    """Put the current user turn in working memory and the session transcript."""
    # Preflight both writes before mutating either tier. remember() repeats the
    # scan on each write; this first pass prevents a known unsafe value from
    # landing in working memory before session storage refuses it.
    from ai.guardrails.output import scan_output

    scan_output(text)
    tiers.remember(
        "working",
        operator=operator,
        session_id=session_id,
        kind="user_message",
        value=text,
        source=source,
        channel=channel,
        workspace_id=workspace_id,
    )
    try:
        tiers.remember(
            "session",
            operator=operator,
            session_id=session_id,
            kind="user_message",
            value=text,
            source=source,
            channel=channel,
            workspace_id=workspace_id,
        )
    except Exception:
        # Do not leave a half-written current turn behind.
        tiers.end_turn(operator, session_id=session_id)
        raise


def remember_assistant_reply(
    *,
    operator: str,
    session_id: str,
    text: str,
    source: str,
    channel: str = "app",
    workspace_id: str | None = None,
) -> None:
    """Persist the assistant side of the session after the answer is known."""
    tiers.remember(
        "session",
        operator=operator,
        session_id=session_id,
        kind="assistant_reply",
        value=text,
        source=source,
        channel=channel,
        workspace_id=workspace_id,
    )


def try_remember_user_message(
    *,
    operator: str,
    session_id: str,
    text: str,
    source: str,
    channel: str = "app",
    workspace_id: str | None = None,
) -> bool:
    try:
        remember_user_message(
            operator=operator,
            session_id=session_id,
            text=text,
            source=source,
            channel=channel,
            workspace_id=workspace_id,
        )
        return True
    except Exception as exc:
        logger.warning("conversation memory input not stored (%s)", type(exc).__name__)
        return False


def try_remember_assistant_reply(
    *,
    operator: str,
    session_id: str,
    text: str,
    source: str,
    channel: str = "app",
    workspace_id: str | None = None,
) -> bool:
    try:
        remember_assistant_reply(
            operator=operator,
            session_id=session_id,
            text=text,
            source=source,
            channel=channel,
            workspace_id=workspace_id,
        )
        return True
    except Exception as exc:
        logger.warning("conversation memory reply not stored (%s)", type(exc).__name__)
        return False


__all__ = [
    "remember_assistant_reply",
    "remember_user_message",
    "try_remember_assistant_reply",
    "try_remember_user_message",
]
