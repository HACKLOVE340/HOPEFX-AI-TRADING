# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""What a chat message from the owner may do, by tier. BOPS row 4.

The reference behaviour is: add the bot to a channel, mention it, it answers —
**and it takes requests only from the owner**. Reading runs at once; anything
that writes asks first.

## The two defects this exists to close

`notifications/telegram_bot.py` was the only inbound chat surface and it got both
halves wrong in the same direction:

*   **The allowlist failed open.**

    ```python
    if self.allowed_ids and update.effective_chat.id not in self.allowed_ids:
    ```

    With `TELEGRAM_CHAT_ID` unset — which is the default — `allowed_ids` is empty,
    the first clause is false, and *every* chat that can find the bot is
    authorised. The check is written as a guard and behaves as a pass-through,
    which is the "control that cannot fail" shape this repository keeps finding.

*   **Writing was free.** `/pause`, `/resume` and `/stop` set environment
    variables and closed positions with no tier at all. `/stop` closes every open
    position: that is a trade, from a chat message, with no approval record.

## The tiers

The vocabulary is the server's own (`ai/policy/roles.py`: `view`, `propose`,
`approve`, `execute`), and it is the same one the frontend's
`hub/actionPolicy.ts` presents. A command is classified once, here, so the three
platforms cannot drift from each other or from the app.

`pause` is the one command that runs at once despite writing, and the reason is
written down rather than implied: it only ever *reduces* exposure — it flips the
auto-trade flag off and touches no market — so requiring an approval would mean
the emergency lever is the one control that does not work when it is needed. The
invariant it is checked against is AGENTS.md's "fail closed on anything that
spends, trades or exposes": a pause does none of the three. `stop` closes
positions, so it does trade, and it asks. `resume` increases exposure, so it asks.

## What "asks" means

`ask` never runs the command. It files a review task for the operator (the same
queue the app's approval surface reads) and replies with what will happen and
where the approval lives. A chat reply is not an approval: the approval has to be
a durable record bound to the exact action, and that is issued in the app.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

#: The server's tiers (`ai/policy/roles.py`), not a new vocabulary.
VIEW: Final = "view"
PROPOSE: Final = "propose"
APPROVE: Final = "approve"
EXECUTE: Final = "execute"

Gate = Literal["run", "ask", "refuse"]


@dataclass(frozen=True)
class Command:
    """One chat command, and what it is allowed to do."""

    name: str
    tier: str
    summary: str
    #: True for the one class of write that only reduces exposure (see module doc).
    reduces_exposure: bool = False


COMMANDS: Final[dict[str, Command]] = {
    "start": Command("start", VIEW, "What this bot is and what it may do"),
    "help": Command("help", VIEW, "The command list"),
    "status": Command("status", VIEW, "Balance, equity and whether auto-trade is running"),
    "positions": Command("positions", VIEW, "Open positions"),
    "balance": Command("balance", VIEW, "Balance, equity and margin used"),
    "signals": Command("signals", VIEW, "The last few strategy signals"),
    "health": Command("health", VIEW, "Whether the API, database and brain are up"),
    "pause": Command(
        "pause",
        EXECUTE,
        "Stop auto-trading. Runs at once: it only reduces exposure",
        reduces_exposure=True,
    ),
    "resume": Command("resume", EXECUTE, "Start auto-trading again. Asks first"),
    "stop": Command("stop", EXECUTE, "Close every open position and pause. Asks first"),
}


def classify(name: str) -> Command | None:
    """The command for `name`, or None when it is not one of ours."""
    return COMMANDS.get((name or "").strip().lower())


#: Who put a command forward: the owner typing it, or a model's reply suggesting it.
Origin = Literal["owner", "model"]


def gate(command: Command, *, origin: Origin = "owner") -> Gate:
    """Whether this command runs, asks, or is refused.

    Unknown tiers are refused rather than guessed, which is the same rule the
    frontend applies (`actionPolicy.ts` `gateFor` default branch): a tier nobody
    classified is not safe to treat as a read.

    The answer never depends on WHICH model answered. There is deliberately no
    model, provider or "local mode" argument: the owner's fine-tuned local model
    (`hopefx-assistant`, `docs/ai/ASSISTANT_LOCAL_MODEL.md`), llama3 and a hosted
    vendor get the same gate, so swapping the model that answers cannot change
    what runs. And when a model's reply is the thing proposing a command
    (`origin="model"`), anything above a read asks the owner, even `pause`: the
    one-tap exemption exists for the owner's own emergency lever, and a model's
    suggestion is not the owner pulling it.
    """
    if command.tier == VIEW:
        return "run"
    if command.tier in {PROPOSE, APPROVE, EXECUTE}:
        if origin != "owner":
            return "ask"
        return "run" if command.reduces_exposure else "ask"
    return "refuse"


@dataclass(frozen=True)
class ChatIdentity:
    """Who sent a message, and whether they are the owner it may act for."""

    platform: str
    sender_id: str
    operator: str


class ChatDenied(PermissionError):
    """The sender is not on the allowlist. Nothing was read and nothing ran."""


def authorise(
    *,
    platform: str,
    sender_id: str,
    owners: dict[str, str],
) -> ChatIdentity:
    """Return the identity behind a sender, or raise `ChatDenied`.

    `owners` maps `"<platform>:<sender id>"` to the operator that sender acts
    for. It **fails closed**: an empty map authorises nobody, and there is no
    branch that treats "no allowlist configured" as "everyone allowed". That is
    the defect the Telegram bot shipped with.

    The operator is looked up rather than derived, so one chat account can only
    ever act for the one operator it was configured for.
    """
    if not owners:
        raise ChatDenied("no chat owner is configured; this bot answers nobody")
    key = f"{platform}:{sender_id}".strip()
    operator = owners.get(key)
    if not operator:
        raise ChatDenied(f"{platform}:{sender_id} is not an owner")
    return ChatIdentity(platform=platform, sender_id=sender_id, operator=operator)


def parse_owner_map(raw: str) -> dict[str, str]:
    """Read `CHAT_OWNERS` — `"telegram:123=owner-a,slack:U024=owner-b"`.

    A malformed entry is dropped rather than guessed at: an allowlist that
    accepts `telegram:123` with no operator has nowhere to attribute the action,
    and inventing one is how a chat account acquires somebody else's authority.
    """
    owners: dict[str, str] = {}
    for entry in (raw or "").split(","):
        key, _, operator = entry.strip().partition("=")
        key, operator = key.strip(), operator.strip()
        if not key or not operator or ":" not in key:
            continue
        owners[key] = operator
    return owners


__all__ = [
    "APPROVE",
    "COMMANDS",
    "EXECUTE",
    "PROPOSE",
    "VIEW",
    "ChatDenied",
    "ChatIdentity",
    "Command",
    "Origin",
    "authorise",
    "classify",
    "gate",
    "parse_owner_map",
]
