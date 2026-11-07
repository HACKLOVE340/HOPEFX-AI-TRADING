# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A chat message may read, and may not write without an approval record.

BOPS row 4. The surface that existed — `notifications/telegram_bot.py` — got both
halves wrong in the same direction, and the tests below are written against each
of those defects rather than against the code's shape:

*   **The allowlist failed open.** `if self.allowed_ids and update.effective_chat.id
    not in self.allowed_ids` skips the check when the list is empty, and the list
    is empty unless `TELEGRAM_CHAT_ID` is set. The bot answered anybody.
*   **Writing was free.** `/pause`, `/resume` and `/stop` set environment
    variables and closed positions with no tier at all. `/stop` closes every open
    position from a chat message.

Each test drives the real `_guard`, with a fake update, so the refusals are
measured rather than asserted from reading the source.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from ai.chat import policy
from notifications.telegram_bot import TelegramBot


# ── the shared policy ────────────────────────────────────────────────────────


def test_an_empty_allowlist_authorises_nobody():
    """The defect itself: no allowlist is not "everyone allowed"."""
    with pytest.raises(policy.ChatDenied):
        policy.authorise(platform="telegram", sender_id="42", owners={})


def test_a_sender_that_is_not_on_the_allowlist_is_refused():
    with pytest.raises(policy.ChatDenied):
        policy.authorise(platform="telegram", sender_id="99", owners={"telegram:42": "owner-a"})


def test_a_sender_is_attributed_to_the_operator_it_was_configured_for():
    identity = policy.authorise(
        platform="telegram", sender_id="42", owners={"telegram:42": "owner-a"}
    )
    assert identity.operator == "owner-a"
    assert identity.platform == "telegram"


def test_one_platform_cannot_borrow_another_platfors_allowlist():
    """A Slack id that happens to equal a Telegram id is a different sender."""
    with pytest.raises(policy.ChatDenied):
        policy.authorise(platform="slack", sender_id="42", owners={"telegram:42": "owner-a"})


def test_a_malformed_owner_entry_is_dropped_rather_than_guessed():
    owners = policy.parse_owner_map("telegram:42=owner-a, telegram:43 , slack:U1=owner-b, junk")
    assert owners == {"telegram:42": "owner-a", "slack:U1": "owner-b"}


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("status", "run"),
        ("positions", "run"),
        ("balance", "run"),
        ("health", "run"),
        ("pause", "run"),
        ("resume", "ask"),
        ("stop", "ask"),
    ],
)
def test_the_gate_for_each_command(name, expected):
    assert policy.gate(policy.classify(name)) == expected


def test_pause_runs_at_once_and_says_why():
    """The one write that does not ask: it only reduces exposure.

    A pause that needs an approval is a pause that does not happen at 3am, and it
    touches no market, no money and no credentials — the three things AGENTS.md
    says must fail closed.
    """
    pause = policy.classify("pause")
    assert pause is not None
    assert pause.reduces_exposure is True
    assert policy.gate(pause) == "run"


def test_an_unknown_command_is_refused_and_not_treated_as_a_read():
    assert policy.classify("withdraw") is None


def test_an_unknown_tier_is_refused():
    assert policy.gate(policy.Command("made-up", "god-mode", "?")) == "refuse"


# ── the bot itself ───────────────────────────────────────────────────────────


class _Message:
    def __init__(self, text: str) -> None:
        self.text = text
        self.replies: list[str] = []

    async def reply_text(self, text: str, **_kwargs: Any) -> None:
        self.replies.append(text)


class _Chat:
    def __init__(self, chat_id: int) -> None:
        self.id = chat_id


class _Update:
    def __init__(self, chat_id: int, text: str) -> None:
        self.effective_chat = _Chat(chat_id)
        self.message = _Message(text)


def _bot(monkeypatch, *, allowed: list[int], operator: str = "owner-a") -> TelegramBot:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    bot = TelegramBot(token="token", allowed_chat_ids=allowed, operator=operator)
    return bot


def _run(bot: TelegramBot, update: _Update, handler) -> None:
    asyncio.run(bot._guard(handler)(update, None))


def test_a_command_from_an_unlisted_chat_gets_one_line_and_no_data(monkeypatch):
    bot = _bot(monkeypatch, allowed=[42])
    update = _Update(99, "/balance")
    ran: list[bool] = []

    async def handler(_update, _context) -> None:
        ran.append(True)

    _run(bot, update, handler)

    assert ran == [], "the handler must not run for a chat that is not the owner"
    assert update.message.replies == ["⛔ Unauthorized."]


def test_a_read_command_from_the_owner_runs(monkeypatch):
    bot = _bot(monkeypatch, allowed=[42])
    update = _Update(42, "/balance")
    ran: list[bool] = []

    async def handler(_update, _context) -> None:
        ran.append(True)

    _run(bot, update, handler)
    assert ran == [True]


def test_a_restart_or_stop_from_the_owner_asks_and_does_not_run(monkeypatch):
    """`/stop` closes every open position. It must not happen from a chat reply."""
    bot = _bot(monkeypatch, allowed=[42])
    update = _Update(42, "/stop")
    ran: list[bool] = []

    async def handler(_update, _context) -> None:
        ran.append(True)

    _run(bot, update, handler)

    assert ran == [], "the write handler must not run"
    assert "Asked" in update.message.replies[0]
    assert "nothing has run" in update.message.replies[0]


def test_asking_files_a_review_task_for_that_operator(monkeypatch):
    from ai.core import review_store

    review_store.reset_for_testing()
    bot = _bot(monkeypatch, allowed=[42])
    _run(bot, _Update(42, "/resume"), lambda *_: None)

    tasks = review_store.list_tasks("owner-a")["tasks"]
    assert [task["title"] for task in tasks] == ["Chat request: resume"]
    assert "chat:telegram" == tasks[0]["source"]
    assert tasks[0]["decision"] is None
    review_store.reset_for_testing()


def test_pause_runs_because_it_only_reduces_exposure(monkeypatch):
    bot = _bot(monkeypatch, allowed=[42])
    ran: list[bool] = []

    async def handler(_update, _context) -> None:
        ran.append(True)

    _run(bot, _Update(42, "/pause"), handler)
    assert ran == [True]


def test_start_refuses_to_run_with_an_empty_allowlist(monkeypatch):
    """The fail-open defect, at the point where it can still be caught."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.delenv("TELEGRAM_ALLOWED_IDS", raising=False)
    bot = TelegramBot(token="token")

    asyncio.run(bot.start())
    assert bot._running is False
    assert bot._app is None


def test_an_allowlisted_chat_with_no_operator_cannot_act(monkeypatch):
    """An entry with nowhere to attribute the write is not an owner entry."""
    bot = _bot(monkeypatch, allowed=[42], operator="")
    ran: list[bool] = []

    async def handler(_update, _context) -> None:
        ran.append(True)

    update = _Update(42, "/balance")
    _run(bot, update, handler)
    assert ran == []
    assert update.message.replies == ["⛔ Unauthorized."]
