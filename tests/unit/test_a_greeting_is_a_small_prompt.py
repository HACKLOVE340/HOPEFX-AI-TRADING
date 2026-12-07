"""A greeting must not cost a CPU model thousands of prompt tokens.

Measured 2026-12-07, Llama 3.2 3B Q4_K_M on llama.cpp behind an Ollama-API
shim, 4 shared cores: "hi" went out with the full platform brief (13.7k
characters, 3,743 tokens) and the first token arrived after 278 s. With only
the system prompt and the rules it is a few hundred tokens. With no model at
all, retrieval answered "hi" with "I could not find an answer to that ... so I
will not guess", which is true and useless.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from ai.assistant import knowledge


@pytest.mark.parametrize(
    "message",
    ["hi", "Hi!", "hello there", "Good morning", "thanks", "Thank you so much!", "bye", "hey 👋", "how are you?"],
)
def test_greetings_get_only_the_rules(message):
    from brain.llm_agent import make_chat_agent

    agent = make_chat_agent(operator="u1")
    brief = agent._platform_context_for(message)
    rules = "# HOPEFX platform reference\n\n" + knowledge.RULES
    assert brief == rules, f"{len(brief)} characters of brief for {message!r}"


@pytest.mark.parametrize(
    "message",
    [
        "hi, what is my balance?",
        "hello how do I set a stop loss",
        "what is the kill switch",
        "thanks, and what does the drift guard measure?",
    ],
)
def test_questions_still_get_the_full_brief(message, monkeypatch):
    # The full brief is what a hosted first leg is sent; a local one gets the
    # compact brief (test_chat_is_fast_on_a_slow_local_model.py). Forced here so
    # the test does not depend on which model the test environment resolves.
    monkeypatch.setenv("CHAT_LOCAL_PROFILE", "0")
    from brain.llm_agent import make_chat_agent

    brief = make_chat_agent(operator="u1")._platform_context_for(message)
    assert len(brief) > 2 * len(knowledge.RULES)
    assert "## Platform facts" in brief


@pytest.mark.parametrize("message", ["what is the kill switch", "hello how do I set a stop loss"])
def test_questions_get_more_than_the_rules_even_on_the_compact_local_brief(message, monkeypatch):
    monkeypatch.setenv("CHAT_LOCAL_PROFILE", "1")
    brief = knowledge.chat_brief(message)
    assert brief.startswith(knowledge.rules_block())
    assert len(brief) > len(knowledge.rules_block()) + 200, "a question was sent the rules only"
    assert len(brief) <= 2_400


def test_the_operator_can_lower_the_brief_but_never_below_the_rules(monkeypatch):
    monkeypatch.setenv("CHAT_BRIEF_MAX_CHARS", "4000")
    assert knowledge.brief_max_chars() == 4000
    assert len(knowledge.chat_brief("what is the kill switch")) <= 4000
    monkeypatch.setenv("CHAT_BRIEF_MAX_CHARS", "10")
    assert knowledge.brief_max_chars() == len(knowledge.rules_block())
    monkeypatch.setenv("CHAT_BRIEF_MAX_CHARS", "999999")
    assert knowledge.brief_max_chars() == knowledge.MAX_BRIEF_CHARS
    monkeypatch.setenv("CHAT_BRIEF_MAX_CHARS", "lots")
    assert knowledge.brief_max_chars() == knowledge.MAX_BRIEF_CHARS


class _Agent:
    """Records which path a turn took; answers like a model that names itself."""

    def __init__(self):
        self.calls: list[str] = []
        self.last_response = None
        self.last_error = None
        self._platform_context = object()

    async def chat(self, message, images=(), *, extra_context=""):
        self.calls.append("chat")
        self.last_response = SimpleNamespace(provider="ollama", model="llama3", downgraded_from=None)
        return "Hello!"

    async def stream_chat(self, message, images=(), *, extra_context="", timeout_s=None):
        self.calls.append("stream_chat")
        self.last_response = SimpleNamespace(provider="ollama", model="llama3", downgraded_from=None)
        yield "Hello!"

    def remember_exchange(self, *a, **k):
        self.calls.append("remember")


def test_a_greeting_skips_the_tool_planner(monkeypatch):
    from ai.assistant import agentic, service

    async def planner_must_not_run(*_a, **_k):
        raise AssertionError("the tool planner ran for a greeting")

    monkeypatch.setattr(agentic, "converse_with_tools", planner_must_not_run)
    monkeypatch.setattr(agentic, "converse_with_tools_stream", planner_must_not_run)
    caller = SimpleNamespace(subject="u1")

    agent = _Agent()
    reply = asyncio.run(service.converse(agent, "hi", caller=caller))
    assert agent.calls == ["chat"]
    assert (reply.provider, reply.model, reply.mode) == ("ollama", "llama3", "model")

    agent = _Agent()
    emitted: list[str] = []

    async def emit(piece):
        emitted.append(piece)

    reply = asyncio.run(service.converse_stream(agent, "thanks!", caller=caller, emit=emit))
    assert agent.calls == ["stream_chat"]
    assert emitted == ["Hello!"]
    assert reply.provider == "ollama"


def test_a_question_still_runs_the_tool_planner(monkeypatch):
    from ai.assistant import agentic, service

    seen: list[str] = []

    async def planner(agent, message, images, caller, **_k):
        seen.append(message)
        return "Your balance is unavailable.", []

    monkeypatch.setattr(agentic, "converse_with_tools", planner)
    asyncio.run(service.converse(_Agent(), "what is my balance?", caller=SimpleNamespace(subject="u1")))
    assert seen == ["what is my balance?"]


@pytest.mark.parametrize(("message", "opener"), [("hi", "Hello."), ("thanks!", "You're welcome."), ("bye", "Goodbye.")])
def test_offline_small_talk_is_answered_and_labelled(message, opener):
    from ai.assistant import service
    from ai.assistant.retrieval import LABEL

    text = service.offline_text(message)
    assert text.startswith(opener)
    assert "could not find an answer" not in text
    assert text.rstrip().endswith(f"_{LABEL}_")


def test_offline_questions_still_go_to_retrieval():
    from ai.assistant import service

    text = service.offline_text("what is the weather on mars")
    assert "could not find an answer" in text
