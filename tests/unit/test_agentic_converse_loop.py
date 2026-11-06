"""converse_with_tools: one tool-capable chat turn, end to end with a scripted model.

Pinned behaviour:

* a model that answers directly is recorded once, with no tool outcomes;
* a permitted read-only lookup runs through the bus and its outcome is kept,
  fenced for the model, and the answer is then produced;
* a tool outside the chat set is refused, the refusal is recorded as a failed
  outcome, and the turn still ends with an answer;
* a model that keeps asking for tools is stopped at MAX_TOOL_CALLS, and any
  leftover tool tag is removed from what the user sees;
* a model error is returned as-is for the route to report, not as an answer.

The model and the tool bus are fakes; the loop itself is real.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ai.agent import loop as loop_module
from ai.assistant import agentic


class ScriptedAgent:
    def __init__(self, replies, *, error=None):
        self.replies = list(replies)
        self.last_error = error
        self.prompts: list[str] = []
        self.remembered: list[tuple[str, str]] = []

    async def chat(self, message, images, *, extra_context="", scratch=(), persist=True):
        self.prompts.append(extra_context)
        if self.replies:
            return self.replies.pop(0)
        return "fallback reply"

    def remember_exchange(self, message, reply, images=0):
        self.remembered.append((message, reply))


class FakeBus:
    def __init__(self, values=None):
        self.values = values or {}
        self.calls: list[dict] = []

    def invoke(self, action, *, operator, allowed_actions, **params):
        self.calls.append({"action": action, "operator": operator, "allowed": set(allowed_actions), "params": params})
        return SimpleNamespace(value=self.values.get(action, {"available": True, "equity": 100.0}))


@pytest.fixture(autouse=True)
def _isolated_loop(monkeypatch):
    monkeypatch.setattr(loop_module, "_platform_context", lambda goal: "")
    monkeypatch.setattr(loop_module, "_remember", lambda run: None)


CALLER = SimpleNamespace(subject="alice")


@pytest.mark.asyncio
async def test_a_direct_answer_is_recorded_once_with_no_tool_outcomes():
    agent = ScriptedAgent(["Your drawdown is 2%."])
    text, outcomes = await agentic.converse_with_tools(agent, "how am I doing?", (), CALLER, bus=FakeBus())
    assert text == "Your drawdown is 2%."
    assert outcomes == []
    assert agent.remembered == [("how am I doing?", "Your drawdown is 2%.")]


@pytest.mark.asyncio
async def test_a_permitted_lookup_runs_through_the_bus_and_the_answer_follows():
    agent = ScriptedAgent(
        [
            '<tool_call>{"tool": "risk_status", "params": {}}</tool_call>',
            "Equity is 100.",
        ]
    )
    bus = FakeBus()
    text, outcomes = await agentic.converse_with_tools(agent, "risk?", (), CALLER, bus=bus)

    assert text == "Equity is 100."
    assert [c["action"] for c in bus.calls] == ["assistant.risk_status"]
    assert bus.calls[0]["allowed"] == {"assistant.risk_status"}
    assert bus.calls[0]["operator"] == "alice"
    assert outcomes == [
        {"tool": "assistant.risk_status", "ok": True, "data": {"available": True, "equity": 100.0}, "error": None}
    ]
    # The model was offered the tools before the lookup and told to answer after it.
    assert agentic._FINAL not in agent.prompts[0]
    assert agent.remembered == [("risk?", "Equity is 100.")]


@pytest.mark.asyncio
async def test_an_unknown_tool_is_refused_and_the_turn_still_answers():
    agent = ScriptedAgent(
        [
            '<tool_call>{"tool": "place_order", "params": {}}</tool_call>',
            "I cannot place orders from chat.",
        ]
    )
    bus = FakeBus()
    text, outcomes = await agentic.converse_with_tools(agent, "buy gold", (), CALLER, bus=bus)

    assert bus.calls == []  # nothing reached the bus
    assert text == "I cannot place orders from chat."
    assert len(outcomes) == 1
    assert outcomes[0]["ok"] is False
    assert outcomes[0]["tool"] == "place_order"
    assert "only" in outcomes[0]["error"]


@pytest.mark.asyncio
async def test_a_model_that_never_stops_asking_is_cut_off_and_its_tool_tags_are_removed():
    looping = '<tool_call>{"tool": "risk_status", "params": {}}</tool_call>'
    agent = ScriptedAgent([looping] * (agentic.MAX_TOOL_CALLS + 2))
    bus = FakeBus()
    text, outcomes = await agentic.converse_with_tools(agent, "loop", (), CALLER, bus=bus)

    assert len(bus.calls) == agentic.MAX_TOOL_CALLS
    assert "<tool_call>" not in text
    assert text == ("I looked up what I could (shown below) but could not finish an answer from it.")
    assert len(outcomes) == agentic.MAX_TOOL_CALLS


@pytest.mark.asyncio
async def test_a_model_error_is_returned_for_the_route_to_report_not_dressed_as_an_answer():
    agent = ScriptedAgent(["partial"], error="upstream 503")
    text, outcomes = await agentic.converse_with_tools(agent, "hi", (), CALLER, bus=FakeBus())
    assert text == "partial"
    assert outcomes == []
    assert agent.remembered == []  # a failed turn is not remembered as a reply


# ── Streaming variant ─────────────────────────────────────────────────────


class StreamingAgent:
    """Yields each scripted reply as a sequence of pieces, the way a model streams."""

    def __init__(self, replies, *, error=None):
        self.replies = list(replies)
        self.last_error = error
        self.remembered: list[tuple[str, str]] = []

    async def stream_chat(self, message, images, *, extra_context="", scratch=(), persist=True, timeout_s=None):
        reply = self.replies.pop(0) if self.replies else ""
        for piece in reply:
            yield piece

    def remember_exchange(self, message, reply, images=0):
        self.remembered.append((message, reply))


@pytest.mark.asyncio
async def test_stream_emits_a_direct_answer_as_it_arrives():
    agent = StreamingAgent([])
    emitted: list[str] = []

    async def emit(piece):
        emitted.append(piece)

    # One chunk per piece, so the order of emission is observable.
    async def two_pieces(message, images, **_):
        yield "Your drawdown "
        yield "is 2%."

    agent.stream_chat = two_pieces
    text, outcomes = await agentic.converse_with_tools_stream(agent, "drawdown?", (), CALLER, emit=emit, bus=FakeBus())
    assert emitted == ["Your drawdown ", "is 2%."]
    assert text == "Your drawdown is 2%."
    assert outcomes == []
    assert agent.remembered == [("drawdown?", "Your drawdown is 2%.")]


@pytest.mark.asyncio
async def test_stream_holds_a_tool_call_back_from_the_user_and_answers_after_the_lookup():
    call = '<tool_call>{"tool": "risk_status", "params": {}}</tool_call>'
    agent = StreamingAgent([call, "Equity is 100."])
    emitted: list[str] = []

    async def emit(piece):
        emitted.append(piece)

    bus = FakeBus()
    text, outcomes = await agentic.converse_with_tools_stream(agent, "risk?", (), CALLER, emit=emit, bus=bus)
    assert "".join(emitted) == "Equity is 100."
    assert "<tool_call>" not in "".join(emitted)  # tool JSON never reaches the UI
    assert [c["action"] for c in bus.calls] == ["assistant.risk_status"]
    assert text == "Equity is 100."
    assert outcomes[0]["ok"] is True


@pytest.mark.asyncio
async def test_stream_refuses_an_unknown_tool_and_still_answers():
    agent = StreamingAgent(['<tool_call>{"tool": "place_order", "params": {}}</tool_call>', "I cannot place orders."])
    emitted: list[str] = []

    async def emit(piece):
        emitted.append(piece)

    bus = FakeBus()
    text, outcomes = await agentic.converse_with_tools_stream(agent, "buy", (), CALLER, emit=emit, bus=bus)
    assert bus.calls == []
    assert text == "I cannot place orders."
    assert outcomes[0]["ok"] is False


@pytest.mark.asyncio
async def test_stream_forces_an_answer_after_the_tool_limit_and_strips_leftover_tags():
    looping = '<tool_call>{"tool": "risk_status", "params": {}}</tool_call>'
    agent = StreamingAgent([looping] * (agentic.MAX_TOOL_CALLS + 2))
    emitted: list[str] = []

    async def emit(piece):
        emitted.append(piece)

    bus = FakeBus()
    text, outcomes = await agentic.converse_with_tools_stream(agent, "loop", (), CALLER, emit=emit, bus=bus)
    assert len(bus.calls) == agentic.MAX_TOOL_CALLS
    assert "<tool_call>" not in text
    assert text == "I looked up what I could (shown below) but could not finish an answer from it."
    assert "".join(emitted) == text
    assert len(outcomes) == agentic.MAX_TOOL_CALLS


@pytest.mark.asyncio
async def test_stream_model_error_is_returned_for_the_route_and_not_remembered():
    agent = StreamingAgent(["partial"], error="upstream 503")
    emitted: list[str] = []

    async def emit(piece):
        emitted.append(piece)

    text, outcomes = await agentic.converse_with_tools_stream(agent, "hi", (), CALLER, emit=emit, bus=FakeBus())
    assert text == "partial"
    assert outcomes == []
    assert agent.remembered == []


@pytest.mark.asyncio
async def test_stream_of_silence_is_recorded_as_an_empty_answer_without_emitting():
    agent = StreamingAgent([""])
    emitted: list[str] = []

    async def emit(piece):
        emitted.append(piece)

    text, outcomes = await agentic.converse_with_tools_stream(agent, "hi", (), CALLER, emit=emit, bus=FakeBus())
    assert text == ""
    assert emitted == []
    assert outcomes == []


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.asyncio
async def test_permitted_lookup_records_model_decision_and_metadata_only_feedback(monkeypatch, streaming):
    from ai.ledger import decisions, outcomes

    recorded = []
    observed = []

    def record(**kwargs):
        recorded.append(kwargs)
        return SimpleNamespace(id="decision-1")

    def observe(decision_id, **kwargs):
        observed.append((decision_id, kwargs))

    monkeypatch.setattr(decisions, "record", record)
    monkeypatch.setattr(outcomes, "observe", observe)
    agent = (
        StreamingAgent(['<tool_call>{"tool": "risk_status", "params": {}}</tool_call>', "Equity is available."])
        if streaming
        else ScriptedAgent(['<tool_call>{"tool": "risk_status", "params": {}}</tool_call>', "Equity is available."])
    )
    agent.last_response = SimpleNamespace(provider="test-provider", model="test-model")
    bus = FakeBus({"assistant.risk_status": {"available": True, "equity": "PRIVATE TOOL VALUE"}})

    if streaming:

        async def emit(_piece):
            return None

        await agentic.converse_with_tools_stream(agent, "PRIVATE USER MESSAGE", (), CALLER, emit=emit, bus=bus)
    else:
        await agentic.converse_with_tools(agent, "PRIVATE USER MESSAGE", (), CALLER, bus=bus)

    assert recorded[0]["actor"] == "test-provider/test-model"
    assert recorded[0]["actor_kind"] == "agent"
    assert recorded[0]["authority_tier"] == "view"
    assert recorded[0]["context"] == "assistant.chat.tool_plan"
    assert recorded[0]["options"] == ("assistant.risk_status",)
    assert recorded[0]["chosen"] == "assistant.risk_status"
    assert recorded[0]["provenance"] == {
        "kind": "llm",
        "provider": "test-provider",
        "model": "test-model",
    }
    assert observed == [
        (
            "decision-1",
            {"observed": "tool:assistant.risk_status:available=True", "held": True},
        )
    ]
    serialized = repr(recorded + observed)
    assert "PRIVATE USER MESSAGE" not in serialized
    assert "PRIVATE TOOL VALUE" not in serialized
