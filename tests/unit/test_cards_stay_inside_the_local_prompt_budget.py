"""A ui/1.0 card costs the local model's prompt one short line, and no figures.

The card path (ai/generative_ui/chat_cards.py) reads the user's own GET route
beside the model and streams the result as a `card` frame. Nothing it reads is
added to what the model is sent; the only addition is ``card_note``, one line
naming the card and telling the model not to contradict or re-look-up it: on the compact local profile
(ai/assistant/latency.py) the prompt budget is ~1,600 estimated tokens, and a
CPU model prefills ~8-12 tokens/s. Real HTTP stub (tests/support/fake_ollama.py)
behind the real route, gateway and adapter; only the model is replaced.
"""

from __future__ import annotations

import difflib
import json
import uuid
from typing import Any

import pytest

from tests.support.fake_ollama import FakeOllama
from tests.unit.test_chat_is_fast_on_a_slow_local_model import (
    LOCAL_PROMPT_TOKEN_CEILING,
    _client,
    _local_chat_env,  # noqa: F401  (autouse fixture, re-used)
)

CARD_QUESTIONS = [
    "is the platform up?",
    "show me the gold chart",
    "what is my drawdown?",
    "is the prediction model healthy?",
]


def _turn(client, message: str, session: str) -> list[dict[str, Any]]:
    body = {"message": message, "session_id": session}
    response = client.post("/api/chat/stream", json=body, headers={"Authorization": "Bearer test-token"})
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def _prompts(monkeypatch, message: str, *, cards: bool) -> tuple[list[dict[str, Any]], list[Any]]:
    if not cards:

        async def _no_card(_message, _caller):
            return None

        monkeypatch.setattr("ai.generative_ui.chat_cards.prefetch", _no_card)
        monkeypatch.setattr("ai.generative_ui.chat_cards.card_note", lambda _message: "")
    with FakeOllama(models=("llama3.2:1b",)) as server:
        monkeypatch.setenv("OLLAMA_BASE_URL", server.url)
        # A fresh session per turn: a reused one carries the earlier turn as history.
        frames = _turn(_client(), message, session=f"{'c' if cards else 'n'}-{uuid.uuid4().hex}")
        return frames, list(server.calls)


@pytest.mark.parametrize("message", CARD_QUESTIONS)
def test_a_card_question_stays_inside_the_local_budget_and_still_gets_its_card(message, monkeypatch):
    frames, calls = _prompts(monkeypatch, message, cards=True)
    assert frames[-1]["type"] == "done", frames[-1]
    assert calls, "the model was never called"
    biggest = max(c.prompt_tokens for c in calls)
    assert biggest <= LOCAL_PROMPT_TOKEN_CEILING, f"{biggest} estimated prompt tokens for {message!r}"
    done_tools = frames[-1].get("tools") or []
    assert any(isinstance(t, dict) and t.get("ui") for t in done_tools), "the card was lost from the done frame"


@pytest.mark.parametrize("message", CARD_QUESTIONS)
def test_the_card_adds_only_its_one_line_note_to_what_the_model_is_sent(message, monkeypatch):
    from ai.assistant.latency import estimate_tokens
    from ai.generative_ui.chat_cards import card_note

    note = card_note(message)
    assert note
    _frames, with_card = _prompts(monkeypatch, message, cards=True)
    with pytest.MonkeyPatch.context() as mp:
        _frames, without_card = _prompts(mp, message, cards=False)
    a, b = without_card[0].prompt, with_card[0].prompt
    assert note in b and note not in a
    diff = "\n".join(difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm="", n=0))
    added = b.replace(note, "", 1)
    assert len(added.replace("\n", "")) == len(a.replace("\n", "")), f"more than the note was added:\n{diff[:3000]}"
    assert with_card[0].prompt_tokens - without_card[0].prompt_tokens <= estimate_tokens(note) + 1


def test_a_status_question_gets_the_lookup_protocol_and_the_note(monkeypatch):
    """c19 went out with no protocol beside a status card (2026-12-08)."""
    from ai.generative_ui.chat_cards import card_note

    _frames, calls = _prompts(monkeypatch, "Is the platform up?", cards=True)
    assert "<tool_call>" in calls[0].prompt
    assert card_note("Is the platform up?") in calls[0].prompt
    assert max(c.prompt_tokens for c in calls) <= LOCAL_PROMPT_TOKEN_CEILING
