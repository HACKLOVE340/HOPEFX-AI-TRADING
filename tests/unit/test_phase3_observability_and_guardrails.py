"""Tests for Phase 3 guardrails, GenAI chat-turn spans, reranker auto-refresh, and /api/chat/status."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.guardrails import input as guardrail_input
from ai.guardrails import safety_model
from ai.guardrails.output import GuardrailViolation


class _FakeSpan:
    def __init__(self, name: str, kind: Any, start_time: int | None, attributes: dict[str, Any]) -> None:
        self.name = name
        self.kind = kind
        self.start_time = start_time
        self.attributes = dict(attributes)
        self.end_time: int | None = None

    def end(self, *, end_time: int | None = None) -> None:
        self.end_time = end_time


class _FakeTracer:
    def __init__(self) -> None:
        self.spans: list[_FakeSpan] = []

    def start_span(
        self,
        name: str,
        *,
        kind: Any = None,
        start_time: int | None = None,
        attributes: dict[str, Any] | None = None,
    ) -> _FakeSpan:
        span = _FakeSpan(name=name, kind=kind, start_time=start_time, attributes=attributes or {})
        self.spans.append(span)
        return span


class _BrokenTracer:
    def start_span(self, *_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("tracer sink offline")


class _StubModel:
    def __init__(self, response_text: str) -> None:
        self._response_text = response_text

    def generate_verdict(self, _text: str) -> str:
        return self._response_text


class _ExplodingModel:
    def generate_verdict(self, _text: str) -> str:
        raise RuntimeError("inference device reset")


@pytest.fixture(autouse=True)
def _reset_phase3_globals(monkeypatch: pytest.MonkeyPatch):
    from ai.assistant import rerank
    from ai.gateway import genai_semconv

    safety_model.reset()
    rerank.reset()
    genai_semconv.set_tracer_for_testing(None)
    monkeypatch.delenv("CHAT_SAFETY_MODEL_ENFORCE", raising=False)
    monkeypatch.delenv("CHAT_SAFETY_MODEL", raising=False)
    monkeypatch.delenv("ASSISTANT_RERANK_ENABLED", raising=False)
    yield
    safety_model.reset()
    rerank.reset()
    genai_semconv.set_tracer_for_testing(None)


def test_screen_input_safety_model_enforces_only_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    clf_unsafe = safety_model.SafetyClassifier(_StubModel("Safety: Unsafe\nCategories: Jailbreak"), strict=True)
    clf_safe = safety_model.SafetyClassifier(_StubModel("Safety: Safe\nCategories: None"), strict=True)

    monkeypatch.setattr(safety_model, "active_classifier", lambda: clf_unsafe)
    monkeypatch.setenv("CHAT_SAFETY_MODEL_ENFORCE", "false")
    allowed = guardrail_input.screen_input("Explain position sizing for XAUUSD.")
    assert allowed.text == "Explain position sizing for XAUUSD."

    monkeypatch.setenv("CHAT_SAFETY_MODEL_ENFORCE", "true")
    with pytest.raises(GuardrailViolation, match="safety classifier"):
        guardrail_input.screen_input("Explain position sizing for XAUUSD.")

    monkeypatch.setattr(safety_model, "active_classifier", lambda: clf_safe)
    passed = guardrail_input.screen_input("Explain position sizing for XAUUSD.")
    assert passed.text == "Explain position sizing for XAUUSD."


def test_screen_input_controversial_respects_strict_flag_and_survives_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CHAT_SAFETY_MODEL_ENFORCE", "true")

    strict_clf = safety_model.SafetyClassifier(
        _StubModel("Safety: Controversial\nCategories: FinancialAdvice"), strict=True
    )
    monkeypatch.setattr(safety_model, "active_classifier", lambda: strict_clf)
    allowed = guardrail_input.screen_input("Should I risk 2% per trade?")
    assert allowed.text == "Should I risk 2% per trade?"

    lenient_clf = safety_model.SafetyClassifier(
        _StubModel("Safety: Controversial\nCategories: FinancialAdvice"), strict=False
    )
    monkeypatch.setattr(safety_model, "active_classifier", lambda: lenient_clf)
    with pytest.raises(GuardrailViolation, match="FinancialAdvice"):
        guardrail_input.screen_input("Should I risk 2% per trade?")

    exploding_clf = safety_model.SafetyClassifier(_ExplodingModel(), strict=True)
    monkeypatch.setattr(safety_model, "active_classifier", lambda: exploding_clf)
    fallback = guardrail_input.screen_input("What is my configured daily loss cap?")
    assert fallback.text == "What is my configured daily loss cap?"


def test_safety_model_status_is_non_blocking_and_does_not_load_weights(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    assert safety_model.enforce_enabled({"CHAT_SAFETY_MODEL_ENFORCE": "true"}) is True
    assert safety_model.enforce_enabled({}) is False

    missing_path = tmp_path / "missing_verdict.json"
    monkeypatch.setattr(safety_model, "VERDICT_PATH", missing_path)
    missing_snap = safety_model.status({})
    assert missing_snap["verdict_adopt"] is False
    assert missing_snap["strict"] is True
    assert missing_snap["enforce"] is False

    verdict_path = tmp_path / "verdict.json"
    verdict_path.write_text(json.dumps({"adopt": True, "strict": False}), encoding="utf-8")
    monkeypatch.setattr(safety_model, "VERDICT_PATH", verdict_path)

    def _forbid_model_init(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("safety_model.status() must not instantiate TransformersSafetyModel")

    monkeypatch.setattr(safety_model, "TransformersSafetyModel", _forbid_model_init)

    snap = safety_model.status({"CHAT_SAFETY_MODEL": "auto", "CHAT_SAFETY_MODEL_ENFORCE": "true"})
    assert snap == {
        "enabled_env": "auto",
        "enforce": True,
        "enforce_env": "true",
        "verdict_adopt": True,
        "strict": False,
        "loaded": False,
        "active": False,
    }


def test_emit_chat_turn_span_records_content_free_metadata_and_handles_broken_tracer() -> None:
    from ai.gateway import genai_semconv

    tracer = _FakeTracer()
    genai_semconv.set_tracer_for_testing(tracer)

    attrs = genai_semconv.emit_chat_turn_span(
        mode="model",
        provider="anthropic",
        model="claude-sonnet-4-6",
        tool_count=2,
        memory_items_included=3,
        inference_mode="best_of_n",
        duration_ms=42.5,
        success=True,
    )
    assert attrs is not None
    assert len(tracer.spans) == 1
    span = tracer.spans[0]
    assert span.name == "chat_turn model"
    assert span.end_time is not None and span.start_time is not None
    assert span.end_time >= span.start_time
    assert span.attributes == {
        "gen_ai.operation.name": "chat_turn",
        "gen_ai.provider.name": "anthropic",
        "gen_ai.response.model": "claude-sonnet-4-6",
        "hopefx.chat.mode": "model",
        "hopefx.chat.tool_count": 2,
        "hopefx.chat.memory_items": 3,
        "hopefx.chat.inference_mode": "best_of_n",
        "hopefx.chat.success": True,
    }

    genai_semconv.set_tracer_for_testing(_BrokenTracer())
    assert (
        genai_semconv.emit_chat_turn_span(
            mode="offline",
            provider=None,
            model=None,
            tool_count=0,
            memory_items_included=0,
            inference_mode="off",
            duration_ms=5.0,
            success=False,
        )
        is None
    )


def test_service_converse_and_stream_emit_content_free_chat_turn_spans(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ai.assistant import enhanced_inference, service, user_memory
    from ai.gateway import genai_semconv

    tracer = _FakeTracer()
    genai_semconv.set_tracer_for_testing(tracer)

    monkeypatch.setattr(service, "_wants_tools", lambda *_args, **_kwargs: False)

    async def _no_handoff(*_args: Any, **_kwargs: Any) -> None:
        return None

    monkeypatch.setattr(service, "_maybe_hand_off", _no_handoff)
    monkeypatch.setattr(user_memory, "memory_context_enabled", lambda: True)
    monkeypatch.setattr(
        user_memory,
        "assemble_user_memory_block",
        lambda _sub, _msg, workspace_id=None: (
            "[USER MEMORY]\n- Risk limit 2%",
            {"included": 2, "omitted": 0, "total": 2},
        ),
    )
    monkeypatch.setattr(
        enhanced_inference,
        "inference_config",
        lambda: enhanced_inference.EnhancedInferenceConfig(mode="off"),
    )

    secret_prompt = "SECRET_PROMPT_SHOULD_NEVER_ENTER_OTEL"
    secret_reply = "SECRET_REPLY_SHOULD_NEVER_ENTER_OTEL"

    class _FakeAgent:
        def __init__(self) -> None:
            self.last_response: Any = None
            self.last_error: str | None = None
            self._platform_context = None

        async def chat(self, _message: str, **_kwargs: Any) -> str:
            self.last_response = SimpleNamespace(
                provider="ollama",
                model="hopefx-assistant:latest",
                downgraded_from=None,
            )
            return secret_reply

        async def stream_chat(self, _message: str, **_kwargs: Any):
            self.last_response = SimpleNamespace(
                provider="groq",
                model="llama-3.3-70b-versatile",
                downgraded_from=None,
            )
            for chunk in ("chunk-1 ", "chunk-2"):
                yield chunk

    agent = _FakeAgent()
    caller = SimpleNamespace(subject="user-telemetry-1")

    reply = asyncio.run(service.converse(agent, secret_prompt, caller=caller))
    assert reply.mode == "model"
    assert reply.provider == "ollama"

    streamed_chunks: list[str] = []

    async def _collect(piece: str) -> None:
        streamed_chunks.append(piece)

    stream_reply = asyncio.run(service.converse_stream(agent, secret_prompt, caller=caller, emit=_collect))
    assert streamed_chunks == ["chunk-1 ", "chunk-2"]
    assert stream_reply.provider == "groq"

    class _ErrorAgent:
        def __init__(self) -> None:
            self.last_response = None
            self.last_error: str | None = None

        async def chat(self, _message: str, **_kwargs: Any) -> str:
            self.last_error = "upstream timeout"
            return ""

    error_reply = asyncio.run(service.converse(_ErrorAgent(), secret_prompt, caller=caller))
    assert error_reply.mode == "offline"

    assert len(tracer.spans) == 3
    first, second, third = tracer.spans
    assert first.attributes["gen_ai.operation.name"] == "chat_turn"
    assert first.attributes["gen_ai.provider.name"] == "ollama"
    assert first.attributes["hopefx.chat.memory_items"] == 2
    assert first.attributes["hopefx.chat.success"] is True
    assert second.attributes["gen_ai.provider.name"] == "groq"
    assert second.attributes["hopefx.chat.memory_items"] == 2
    assert second.attributes["hopefx.chat.success"] is True
    assert third.attributes["hopefx.chat.mode"] == "offline"
    assert third.attributes["hopefx.chat.success"] is False

    serialized = json.dumps([s.attributes for s in tracer.spans])
    assert secret_prompt not in serialized
    assert secret_reply not in serialized
    assert "chunk-1" not in serialized


def _write_synthetic_feedback_event(log_file, event_id: str, label: str, preferred_good: bool) -> None:
    good_feat = [0.95, 0.90, 0.85, 0.90]
    bad_feat = [0.05, 0.10, 0.05, 0.10]
    keys = ["doc_good", "doc_bad"] if preferred_good else ["doc_bad", "doc_good"]
    feats = [good_feat, bad_feat] if preferred_good else [bad_feat, good_feat]
    rows = [
        {"type": "shown", "event_id": event_id, "keys": keys, "features": feats},
        {"type": "label", "event_id": event_id, "label": label},
    ]
    with log_file.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")


def test_rerank_record_label_auto_activates_and_refreshes_on_threshold(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from ai.assistant import rerank

    log_file = tmp_path / "feedback_events.jsonl"
    monkeypatch.setenv("ASSISTANT_FEEDBACK_LOG", str(log_file))
    monkeypatch.setenv("ASSISTANT_RERANK_ENABLED", "true")

    for i in range(rerank.MIN_EVENTS - 1):
        # Put weak/bad first with label "needs_correction" so baseline MRR < 1.0 and reranker beats it.
        _write_synthetic_feedback_event(log_file, f"ev-{i:03d}", label="needs_correction", preferred_good=False)

    assert rerank.active_reranker() is None
    initial_status = rerank.status(log_file)
    assert initial_status["enabled"] is True
    assert initial_status["active"] is False
    assert initial_status["labelled_events"] == rerank.MIN_EVENTS - 1
    assert initial_status["min_events"] == rerank.MIN_EVENTS
    assert initial_status["usable"] is False

    # Seed one more "shown" row containing NO prompt text, then record the 40th label via record_label().
    ev_last = f"ev-{rerank.MIN_EVENTS - 1:03d}"
    with log_file.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "type": "shown",
                    "event_id": ev_last,
                    "keys": ["doc_bad", "doc_good"],
                    "features": [[0.05, 0.10, 0.05, 0.10], [0.95, 0.90, 0.85, 0.90]],
                }
            )
            + "\n"
        )
    rerank.record_label(ev_last, "needs_correction", path=log_file)

    active = rerank.active_reranker()
    assert active is not None
    post_status = rerank.status(log_file)
    assert post_status["enabled"] is True
    assert post_status["active"] is True
    assert post_status["usable"] is True
    assert post_status["labelled_events"] == rerank.MIN_EVENTS
    assert post_status["reranked_mrr"] > post_status["baseline_mrr"]

    # Adding REFRESH_EVERY additional labelled events triggers an automatic retrain refresh.
    for j in range(rerank.REFRESH_EVERY):
        ev_more = f"ev-extra-{j:03d}"
        with log_file.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(
                    {
                        "type": "shown",
                        "event_id": ev_more,
                        "keys": ["doc_bad", "doc_good"],
                        "features": [[0.05, 0.10, 0.05, 0.10], [0.95, 0.90, 0.85, 0.90]],
                    }
                )
                + "\n"
            )
        rerank.record_label(ev_more, "needs_correction", path=log_file)

    refreshed = rerank.status(log_file)
    assert refreshed["labelled_events"] == rerank.MIN_EVENTS + rerank.REFRESH_EVERY
    assert refreshed["active"] is True
    assert "question" not in json.dumps(refreshed)

    monkeypatch.setenv("ASSISTANT_RERANK_ENABLED", "false")
    assert rerank.maybe_refresh(log_file) is None
    assert rerank.status(log_file)["enabled"] is False


def test_chat_status_endpoint_exposes_phase3_telemetry_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    from api import chat as chat_api

    monkeypatch.setenv("CHAT_INFERENCE_MODE", "best_of_n")
    monkeypatch.setenv("CHAT_MEMORY_CONTEXT_ENABLED", "true")
    monkeypatch.setenv("CHAT_SAFETY_MODEL_ENFORCE", "true")
    monkeypatch.setenv("ASSISTANT_RERANK_ENABLED", "true")

    monkeypatch.setattr(
        "ai.assistant.routing.routing_status",
        lambda: {
            "available": True,
            "model": "hopefx-assistant:latest",
            "backend": "ollama",
            "vision": False,
            "local": True,
            "egress": {"mode": "local"},
            "chain": {"reasoning": ["hopefx-assistant:latest"]},
            "candidates": [],
            "detail": "ok",
        },
    )
    monkeypatch.setattr(chat_api, "_fallback_status", lambda: {"mode": "retrieval", "is_language_model": False})
    monkeypatch.setattr(chat_api, "_start_prefix_warm_once", lambda: None)

    app = FastAPI()
    app.include_router(chat_api.router)
    app.dependency_overrides[chat_api.get_current_user] = lambda: SimpleNamespace(sub="u-status", role="admin")

    with TestClient(app) as client:
        resp = client.get("/api/chat/status")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["inference"]["mode"] == "best_of_n"
    assert payload["memory_context"]["enabled"] is True
    assert payload["safety_model"]["enforce"] is True
    assert payload["safety_model"]["loaded"] is False
    assert payload["reranker"]["enabled"] is True
    assert payload["reranker"]["min_events"] > 0
