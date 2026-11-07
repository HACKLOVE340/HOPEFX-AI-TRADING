# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The one place a chat adapter asks what a command may do.

`notifications/telegram_bot.py` is a channel adapter and the package register
allows it to import `api`, `database` and `monitoring` — not `ai`. That is the
architecture working: an inbound chat message is an application-layer request, and
the rule it is judged by belongs to the presence (`ai/chat/policy.py`).

So the adapter calls this facade, which is the `notifications -> api -> ai` edge
the register already permits, instead of widening `notifications` to import `ai`
wholesale. The alternative — a second copy of the command table inside the adapter
— is how two answers to "may this run?" start to disagree.

Nothing here decides anything new: `decide()` returns the shared policy's verdict,
and `file_request()` writes the same operator-scoped review task the app's approval
surface reads.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ai.chat import policy


@dataclass(frozen=True)
class Decision:
    """What the adapter should do with one inbound message."""

    #: `None` when the sender is not an owner: the adapter must answer and stop.
    identity: policy.ChatIdentity | None
    command: policy.Command | None
    gate: Literal["run", "ask", "refuse"]


def decide(*, platform: str, sender_id: str, text: str, owners: dict[str, str]) -> Decision:
    """Authorise the sender, then classify the command they asked for."""
    try:
        identity = policy.authorise(platform=platform, sender_id=sender_id, owners=owners)
    except policy.ChatDenied:
        return Decision(identity=None, command=None, gate="refuse")

    name = (text or "").strip().split(" ", 1)[0].lstrip("/").split("@", 1)[0]
    command = policy.classify(name)
    if command is None:
        return Decision(identity=identity, command=None, gate="refuse")
    return Decision(identity=identity, command=command, gate=policy.gate(command))


def file_request(identity: policy.ChatIdentity, command: policy.Command) -> bool:
    """Put the request in the operator's review queue. Never runs the command.

    Returns whether the row was stored durably, so a reply can say which — a
    person told to look for an approval that was not written will not find one.
    """
    from ai.core import review_store

    try:
        result = review_store.create_task(
            identity.operator,
            title=f"Chat request: {command.name}",
            rationale=(
                f"{identity.platform} command /{command.name} from {identity.sender_id}: "
                f"{command.summary}. Asked from a chat message, which is not an approval."
            ),
            source=f"chat:{identity.platform}",
            evidence_digest=None,
        )
    except Exception:  # a queue that cannot be written must not look like one that was
        return False
    return bool(result.get("durable"))


__all__ = ["Decision", "decide", "file_request"]
