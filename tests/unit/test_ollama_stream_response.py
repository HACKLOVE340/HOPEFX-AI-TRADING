"""stream_response: each backend streams its answer once, masked, and records the turn.

Found while raising coverage (2026-11-30): the GGUF branch streamed the model's
answer word by word and then fell through to the sentence streamer, so the
client received the whole answer twice; and the GGUF and LSTM branches yielded
text before `mask_sensitive` ran, so an e-mail address or card number in model
output reached the client unredacted (the non-streaming path masks it).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import ollama_server as srv

pytestmark = pytest.mark.unit

LEAK = "Contact ops at desk@example.com about it. Size from your stop."


class _Engine:
    def __init__(self, backend, text=LEAK, fail=False):
        self.status = SimpleNamespace(backend=backend)
        self._fail = fail
        self._text = text
        self._gguf_llm = object() if backend == "gguf" else None
        self._lstm_generator = SimpleNamespace(generate=self._gen) if backend == "lstm" else None

    def _gen(self, *a, **k):
        if self._fail:
            raise RuntimeError("model crashed")
        return self._text

    def generate(self, *a, **k):
        return self._gen()


@pytest.fixture
def wire(monkeypatch):
    def _wire(engine, unsupported=False):
        monkeypatch.setattr(srv, "get_engine", lambda: engine)
        monkeypatch.setattr(srv, "get_semantic_retriever", lambda: None)
        monkeypatch.setattr(srv, "detect_unsupported_question", lambda p, r: unsupported)
        monkeypatch.setattr(srv, "_is_operational_question", lambda p: False)
        monkeypatch.setattr(srv, "generate_deterministic", lambda p: "Deterministic answer. Second sentence.")

    return _wire


@pytest.mark.parametrize("backend", ["gguf", "lstm"])
def test_a_model_answer_is_streamed_exactly_once_and_masked(wire, backend):
    wire(_Engine(backend))
    out = "".join(srv.stream_response("how big a position?"))
    assert out.count("Size from your stop") == 1, out
    assert "desk@example.com" not in out and "[REDACTED_EMAIL]" in out


def test_the_deterministic_backend_streams_sentence_by_sentence(wire):
    wire(_Engine("deterministic"))
    chunks = list(srv.stream_response("what is a pip?"))
    assert chunks == ["Deterministic answer. ", "Second sentence. "]


@pytest.mark.parametrize("backend", ["gguf", "lstm"])
def test_a_failing_model_falls_back_to_the_deterministic_answer(wire, backend):
    wire(_Engine(backend, fail=True))
    assert "".join(srv.stream_response("q")).strip() == "Deterministic answer. Second sentence."


def test_a_too_short_lstm_answer_falls_back(wire):
    wire(_Engine("lstm", text="ok"))
    assert "Deterministic answer." in "".join(srv.stream_response("q"))


def test_an_unsupported_question_streams_the_abstention(wire):
    wire(_Engine("deterministic"), unsupported=True)
    out = "".join(srv.stream_response("who wins the election?"))
    assert "don't have enough reliable information" in out


@pytest.mark.parametrize("backend", ["gguf", "lstm", "deterministic"])
def test_the_streamed_turn_is_recorded_in_the_session(wire, monkeypatch, backend):
    wire(_Engine(backend))
    turns = []
    monkeypatch.setattr(
        srv, "get_session", lambda sid: SimpleNamespace(get_context=lambda: "", add_turn=lambda p, r: turns.append(r))
    )
    "".join(srv.stream_response("q", session_id="s1"))
    assert len(turns) == 1 and "desk@example.com" not in turns[0]
