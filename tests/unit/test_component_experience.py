from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ai.learning.component_experience import (
    ComponentExperienceBridge,
    ComponentKind,
    ExperienceValidationError,
    sha256_transient_content,
)
from ai.learning.experience_store import DurableExperienceStore
from database.models import LearningExperienceEvent, TrainingDatasetManifest


BASE = datetime(2026, 1, 2, 3, tzinfo=UTC)


def _factory():
    engine = create_engine("sqlite:///:memory:")
    TrainingDatasetManifest.__table__.create(engine)
    LearningExperienceEvent.__table__.create(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def _manifest(store: DurableExperienceStore, *, suffix: str = "") -> str:
    core = {
        "tenant_id": store.tenant_id,
        "manifest_schema_version": "test.v1",
        "source": f"bars-{suffix or 'shared'}",
        "symbol": "XAU_USD",
        "timeframe": "H1",
    }
    manifest_id = hashlib.sha256(
        json.dumps(core, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
    return store.register_manifest({**core, "manifest_id": manifest_id})


def _decision(store: DurableExperienceStore, manifest_id: str, decision_id: str):
    return store.append(
        event_type="decision",
        idempotency_key=f"decision:{decision_id}",
        occurred_at=BASE,
        available_at=BASE,
        decision_id=decision_id,
        dataset_id=manifest_id,
        sample_id="a" * 64,
        symbol="XAU_USD",
        timeframe="H1",
        payload={"decision": "buy"},
    )


def _output(
    bridge: ComponentExperienceBridge,
    decision,
    *,
    kind: ComponentKind,
    at=BASE,
    value="buy",
    output_sha256=None,
):
    kwargs = {
        "component_kind": kind,
        "component_name": f"{kind.value}.component",
        "component_version": "2026.1",
        "occurred_at": at,
        "available_at": at,
        "input_manifest_id": decision.dataset_id,
        "input_sample_id": decision.sample_id,
        "input_event_id": decision.event_id,
        "decision_id": decision.decision_id,
        "structured_output": {"prediction": value, "confidence": 0.91},
        "output_sha256": output_sha256,
        "schema_version": "component_output.v1",
        "model_version": "model.1",
        "symbol": "XAU_USD",
        "timeframe": "H1",
    }
    if kind in {ComponentKind.LLM, ComponentKind.AGENT, ComponentKind.ASSISTANT_OFFLINE}:
        kwargs["prompt_template_sha256"] = "b" * 64
    return bridge.record_output(**kwargs)


def test_ml_rl_llm_agent_and_offline_assistant_share_one_provenance_lineage():
    engine, factory = _factory()
    try:
        store = DurableExperienceStore(factory, tenant_id="tenant-alpha")
        manifest_id = _manifest(store)
        decision = _decision(store, manifest_id, "decision-shared")
        bridge = ComponentExperienceBridge(store)
        outputs = [
            _output(bridge, decision, kind=ComponentKind.ML),
            _output(bridge, decision, kind=ComponentKind.RL),
            _output(bridge, decision, kind=ComponentKind.LLM),
            _output(bridge, decision, kind=ComponentKind.AGENT),
            _output(bridge, decision, kind=ComponentKind.ASSISTANT_OFFLINE),
        ]
        assert len({item.event_id for item in outputs}) == 5
        events = store.list_events(decision_id=decision.decision_id)
        assert all(event.dataset_id == manifest_id for event in events)
        output_events = [event for event in events if event.event_type == "component_output"]
        assert all(event.payload["input_manifest_id"] == manifest_id for event in output_events)
        assert all(
            event.payload["provenance_contract"] == "shared_data_labels_not_optimizer_state" for event in output_events
        )
    finally:
        engine.dispose()


def test_feedback_links_to_exact_output_and_projection_requires_explicit_label_and_cutoff():
    engine, factory = _factory()
    try:
        store = DurableExperienceStore(factory, tenant_id="tenant-alpha")
        manifest_id = _manifest(store)
        decision = _decision(store, manifest_id, "decision-labeled")
        bridge = ComponentExperienceBridge(store)
        labeled = _output(bridge, decision, kind=ComponentKind.ML)
        unlabeled = _output(
            bridge,
            decision,
            kind=ComponentKind.RL,
            at=BASE + timedelta(minutes=1),
        )
        feedback = bridge.record_feedback(
            output_event_id=labeled.event_id,
            label="correct",
            occurred_at=BASE + timedelta(hours=1),
            available_at=BASE + timedelta(hours=2),
        )
        bridge.record_feedback(
            output_event_id=unlabeled.event_id,
            label="too-late",
            occurred_at=BASE + timedelta(hours=3),
            available_at=BASE + timedelta(hours=4),
        )
        stored_feedback = store.list_events(event_type="component_outcome")
        assert stored_feedback[0].parent_event_id == labeled.event_id
        assert stored_feedback[0].payload["output_event_sha256"] == labeled.event_sha256
        examples = list(bridge.iter_labeled_examples(available_by=BASE + timedelta(hours=2, minutes=1)))
        assert len(examples) == 1
        example = examples[0]
        assert example.output_event_id == labeled.event_id
        assert example.outcome_event_id == feedback.event_id
        assert example.decision_id == decision.decision_id
        assert example.label == "correct"
        assert "raw" not in example.as_dict()
        assert "prediction" not in example.as_dict()
        assert example.input_manifest_id == manifest_id
    finally:
        engine.dispose()


def test_raw_text_secrets_and_unknown_content_keys_never_enter_persistence():
    engine, factory = _factory()
    try:
        store = DurableExperienceStore(factory, tenant_id="tenant-alpha")
        manifest_id = _manifest(store)
        decision = _decision(store, manifest_id, "decision-private")
        bridge = ComponentExperienceBridge(store)
        with pytest.raises(ExperienceValidationError):
            _output(bridge, decision, kind=ComponentKind.ML, value="this contains free text")
        with pytest.raises(ExperienceValidationError):
            bridge.record_output(
                component_kind=ComponentKind.ML,
                component_name="ml.component",
                component_version="1",
                occurred_at=BASE,
                input_manifest_id=manifest_id,
                input_event_id=decision.event_id,
                decision_id=decision.decision_id,
                structured_output={"api_key": "sk-secret"},  # pragma: allowlist secret
            )
        with pytest.raises(ExperienceValidationError):
            bridge.record_output(
                component_kind=ComponentKind.ML,
                component_name="ml.component",
                component_version="1",
                occurred_at=BASE,
                input_manifest_id=manifest_id,
                input_event_id=decision.event_id,
                decision_id=decision.decision_id,
                structured_output={"explanation": "private user response"},
            )
        assert sha256_transient_content("private raw prompt") == hashlib.sha256(b"private raw prompt").hexdigest()
        raw_digest = sha256_transient_content("private raw response")
        persisted = _output(
            bridge,
            decision,
            kind=ComponentKind.ML,
            output_sha256=raw_digest,
        )
        stored = store.list_events(event_type="component_output")
        assert len(stored) == 1
        assert persisted.event_id == stored[0].event_id
        persisted_payload = json.dumps(stored[0].payload)
        assert "private raw prompt" not in persisted_payload
        assert "private raw response" not in persisted_payload
        assert raw_digest in persisted_payload
        assert "sk-secret" not in persisted_payload
        assert "response" not in persisted_payload
        assert "weights" not in persisted_payload
    finally:
        engine.dispose()


def test_canonical_replay_and_tenant_isolation():
    engine, factory = _factory()
    try:
        store = DurableExperienceStore(factory, tenant_id="tenant-alpha")
        manifest_id = _manifest(store)
        decision = _decision(store, manifest_id, "decision-replay")
        bridge = ComponentExperienceBridge(store)
        first = _output(bridge, decision, kind=ComponentKind.ML)
        replay = _output(
            bridge,
            decision,
            kind=ComponentKind.ML,
            at=BASE + timedelta(minutes=2),
        )
        assert replay.event_id == first.event_id
        feedback = bridge.record_feedback(
            output_event_id=first.event_id,
            label="correct",
            occurred_at=BASE + timedelta(hours=1),
            available_at=BASE + timedelta(hours=1),
        )
        assert (
            bridge.record_feedback(
                output_event_id=first.event_id,
                label="correct",
                occurred_at=BASE + timedelta(hours=2),
                available_at=BASE + timedelta(hours=2),
            ).event_id
            == feedback.event_id
        )

        other = DurableExperienceStore(factory, tenant_id="tenant-beta")
        other_bridge = ComponentExperienceBridge(other)
        assert other.list_events() == []
        with pytest.raises(ExperienceValidationError):
            other_bridge.record_output(
                component_kind=ComponentKind.ML,
                component_name="ml.component",
                component_version="1",
                occurred_at=BASE,
                input_manifest_id=manifest_id,
                decision_id="decision-replay",
                structured_output={"prediction": "buy"},
            )
    finally:
        engine.dispose()


def test_assistant_output_is_provenance_linked_without_persisting_chat_content():
    from ai.assistant.service import (
        record_component_experience_feedback,
        record_component_experience_output,
    )

    engine, factory = _factory()
    try:
        store = DurableExperienceStore(factory, tenant_id="tenant-assistant")
        event_id = record_component_experience_output(
            tenant_id="tenant-assistant",
            text="A private assistant response that must not be retained.",
            mode="offline",
            provider=None,
            model=None,
            request_id="11111111-1111-4111-8111-111111111111",
            store=store,
        )
        assert event_id is not None
        events = store.list_events(limit=20)
        turn = next(event for event in events if event.event_type == "assistant_turn")
        output = store.get_event(event_id)
        assert output is not None
        assert output.event_type == "component_output"
        assert output.payload["component_kind"] == ComponentKind.ASSISTANT_OFFLINE.value
        assert output.payload["input_event_id"] == turn.event_id
        assert output.payload["decision_id"] == turn.decision_id
        persisted = json.dumps([event.payload for event in events], sort_keys=True)
        assert "A private assistant response" not in persisted
        assert "raw_content_persisted" in persisted

        feedback_id = record_component_experience_feedback(
            tenant_id="tenant-assistant",
            output_event_id=event_id,
            label="helpful",
            store=store,
        )
        feedback = store.get_event(feedback_id)
        assert feedback is not None
        assert feedback.event_type == "component_outcome"
        assert feedback.parent_event_id == event_id

        other = DurableExperienceStore(factory, tenant_id="tenant-other")
        with pytest.raises(ExperienceValidationError):
            record_component_experience_feedback(
                tenant_id="tenant-other",
                output_event_id=event_id,
                label="helpful",
                store=other,
            )
    finally:
        engine.dispose()


def test_component_bridge_rejects_invalid_metadata_provenance_and_feedback():
    engine, factory = _factory()
    try:
        store = DurableExperienceStore(factory, tenant_id="tenant-alpha")
        manifest_id = _manifest(store)
        other_manifest_id = _manifest(store, suffix="other")
        decision = _decision(store, manifest_id, "decision-validation")
        bridge = ComponentExperienceBridge(store)
        base = {
            "component_kind": ComponentKind.ML,
            "component_name": "ml.component",
            "component_version": "1",
            "occurred_at": BASE,
            "input_manifest_id": manifest_id,
            "input_event_id": decision.event_id,
            "decision_id": decision.decision_id,
            "structured_output": {"prediction": "buy"},
        }
        invalid_outputs = (
            {"component_kind": "unknown"},
            {"component_name": "not a bounded identifier"},
            {"component_version": "not a version"},
            {"schema_version": "invalid schema"},
            {"structured_output": "raw response"},
            {"structured_output": {"untrusted_text": "not allowlisted"}},
            {"structured_output": {"confidence": float("inf")}},
            {"output_sha256": "not-a-digest"},
            {"prompt_template_sha256": "not-a-digest", "component_kind": ComponentKind.LLM},
            {"component_kind": ComponentKind.LLM},
            {"occurred_at": datetime(2026, 1, 2, 3)},
            {"available_at": BASE - timedelta(seconds=1)},
            {"input_event_id": "missing-event"},
            {"input_manifest_id": other_manifest_id},
            {"decision_id": "different-decision"},
        )
        for override in invalid_outputs:
            with pytest.raises(ExperienceValidationError):
                bridge.record_output(**{**base, **override})

        output = _output(bridge, decision, kind=ComponentKind.ML)
        for output_event_id, label, occurred_at, available_at, outcome_value in (
            ("missing-event", "correct", BASE, None, None),
            (output.event_id, "free text label", BASE, None, None),
            (output.event_id, "correct", datetime(2026, 1, 2, 3), None, None),
            (output.event_id, "correct", BASE, BASE - timedelta(seconds=1), None),
            (output.event_id, "correct", BASE, None, True),
            (output.event_id, "correct", BASE, None, float("nan")),
        ):
            with pytest.raises(ExperienceValidationError):
                bridge.record_feedback(
                    output_event_id=output_event_id,
                    label=label,
                    occurred_at=occurred_at,
                    available_at=available_at,
                    outcome_value=outcome_value,
                )
        assert bridge.get_output_event("missing-event") is None
        with pytest.raises(ValueError):
            list(bridge.iter_labeled_examples(available_by=BASE, limit=0))
        with pytest.raises(ExperienceValidationError):
            list(bridge.iter_labeled_examples(available_by=datetime(2026, 1, 2, 3)))
    finally:
        engine.dispose()


def test_component_bridge_bounds_construction_and_rejects_manifest_lineage_cycles():
    engine, factory = _factory()
    try:
        store = DurableExperienceStore(factory, tenant_id="tenant-alpha")
        with pytest.raises(TypeError):
            ComponentExperienceBridge(object())
        with pytest.raises(ValueError):
            ComponentExperienceBridge(store, max_examples=0)
        with pytest.raises(ValueError):
            ComponentExperienceBridge(store, max_examples=100_001)

        bridge = ComponentExperienceBridge(store)
        cyclic_id = "c" * 64
        store.get_manifest = lambda manifest_id: {
            "manifest_id": manifest_id,
            "source_manifest_id": cyclic_id,
            "manifest_sha256": manifest_id,
        }
        with pytest.raises(ExperienceValidationError, match="cyclic"):
            bridge._manifest_with_lineage(cyclic_id)
    finally:
        engine.dispose()


def test_assistant_service_helpers_conversation_and_stream_fallbacks(monkeypatch):
    import asyncio
    import base64
    from types import SimpleNamespace

    from ai.assistant import agentic, routing, service

    monkeypatch.setenv("CHAT_TIMEOUT_S", "invalid")
    assert service.chat_timeout_s() == 90.0
    monkeypatch.setenv("CHAT_TIMEOUT_S", "2")
    assert service.chat_timeout_s() == 5.0
    monkeypatch.setenv("CHAT_TOOLS_ENABLED", "off")
    assert service.chat_tools_enabled() is False
    monkeypatch.setenv("CHAT_TOOLS_ENABLED", "true")
    assert service.chat_tools_enabled() is True
    assert service.parse_images(None) == ()
    image_data = base64.b64encode(b"png-frame").decode("ascii")
    [image] = service.parse_images([{"media_type": "IMAGE/PNG", "data_b64": image_data}])
    assert image.media_type == "image/png"
    [data_url_image] = service.parse_images([{"data_b64": f"data:image/jpeg;base64,{image_data}"}])
    assert data_url_image.media_type == "image/jpeg"
    with pytest.raises(ValueError, match="at most"):
        service.parse_images([{}] * (service.MAX_IMAGES + 1))
    with pytest.raises(ValueError, match="base64"):
        service.parse_images([{"media_type": "image/png", "data_b64": "not-base64"}])
    with pytest.raises(ValueError, match="unsupported image type"):
        service.parse_images([{"media_type": "image/svg+xml", "data_b64": image_data}])
    assert "cannot see them" in service._unseen_image_note(2)
    lifecycle_answer = service.offline_text("How do OOF predictions connect PPO and RL training?")
    assert "Shared ML/RL learning lifecycle" in lifecycle_answer
    generic_answer = service.offline_reply("unmatched phrase zzyzx", detail="model unavailable")
    assert generic_answer.mode == "offline" and "model unavailable" in generic_answer.text

    class Agent:
        def __init__(self, *, response=None, error=None, chunks=(), stream_error=None):
            self.response = response
            self.error = error
            self.chunks = chunks
            self.stream_error = stream_error
            self.last_response = None
            self.last_error = None
            self._platform_context = {"source": "curated-reference"}
            self.calls = []

        async def chat(self, message, **kwargs):
            self.calls.append((message, kwargs))
            self.last_response = self.response
            self.last_error = self.error
            return "assistant answer"

        async def stream_chat(self, message, *, images, extra_context, timeout_s):
            self.calls.append((message, images, extra_context, timeout_s))
            for chunk in self.chunks:
                yield chunk
            self.last_error = self.stream_error
            self.last_response = self.response

    monkeypatch.setattr(routing, "vision_leg", lambda: None)
    plain = asyncio.run(service.converse(Agent(), "hello"))
    assert plain.text == "assistant answer"
    hidden_image_agent = Agent()
    hidden_image = asyncio.run(service.converse(hidden_image_agent, "read this", images=(image,)))
    assert hidden_image.images_seen is False and "not read" in hidden_image.notice
    assert "cannot see them" in hidden_image_agent.calls[0][0]

    monkeypatch.setattr(routing, "vision_leg", lambda: object())
    visible_image = asyncio.run(service.converse(Agent(), "read this", images=(image,)))
    assert visible_image.images_seen is True
    failure = asyncio.run(service.converse(Agent(error="gateway down"), "how do I connect OOF and PPO?"))
    assert failure.mode == "offline" and "gateway down" in failure.text
    downgraded_response = SimpleNamespace(
        provider="local", model="small-model", downgraded_from="primary", downgrade_reason="timeout"
    )
    downgraded = asyncio.run(service.converse(Agent(response=downgraded_response), "hello"))
    assert downgraded.provider == "local" and "fallback model" in downgraded.notice

    tool_agent = Agent()
    tool_agent.remember_exchange = lambda *_args, **_kwargs: None

    async def fake_tools(_agent, _message, _images, _caller, **_kwargs):
        return "tool grounded answer", [{"tool": "lookup", "ok": True}]

    monkeypatch.setattr(agentic, "converse_with_tools", fake_tools)
    tooled = asyncio.run(service.converse(tool_agent, "status", caller=object()))
    assert tooled.tools == ({"tool": "lookup", "ok": True},)

    emitted = []

    async def emit(piece):
        emitted.append(piece)

    monkeypatch.setattr(routing, "vision_leg", lambda: None)
    streamed_agent = Agent(chunks=("first ", "second"))
    streamed = asyncio.run(service.converse_stream(streamed_agent, "stream", images=(image,), emit=emit))
    assert streamed.text == "first second" and emitted == ["first ", "second"]
    assert streamed.images_seen is False
    partial_emitted = []

    async def emit_partial(piece):
        partial_emitted.append(piece)

    partial = asyncio.run(
        service.converse_stream(Agent(chunks=("partial",), stream_error="timeout"), "stream", emit=emit_partial)
    )
    assert partial.mode == "partial" and partial.text == "partial"
    empty_failure = asyncio.run(
        service.converse_stream(Agent(stream_error="timeout"), "how does shared PPO work?", emit=emit)
    )
    assert empty_failure.mode == "offline"

    async def fake_tool_stream(_agent, _message, _images, _caller, *, emit, **_kwargs):
        await emit("tool answer")
        return "tool answer", [{"tool": "platform_status", "ok": True}]

    monkeypatch.setattr(agentic, "converse_with_tools_stream", fake_tool_stream)
    tool_stream_agent = Agent()
    tool_stream_agent.remember_exchange = lambda *_args, **_kwargs: None
    tooled_stream = asyncio.run(service.converse_stream(tool_stream_agent, "status", caller=object(), emit=emit))
    assert tooled_stream.tools == ({"tool": "platform_status", "ok": True},)
    assert emitted[-1] == "tool answer"


def test_assistant_service_provenance_fails_open_for_answers_and_fail_closed_for_feedback(
    monkeypatch,
):
    from ai.assistant import knowledge, service
    from ai.learning.experience_store import DurableExperienceStore, ExperienceValidationError

    monkeypatch.setenv("AI_EXPERIENCE_RECORDING_ENABLED", "false")
    assert service.record_component_experience_output(tenant_id="tenant", text="answer", mode="offline") is None
    monkeypatch.setenv("AI_EXPERIENCE_RECORDING_ENABLED", "true")
    assert service.record_component_experience_output(tenant_id=" ", text="answer", mode="offline") is None
    assert service.record_component_experience_output(tenant_id="tenant", text=None, mode="offline") is None

    engine, factory = _factory()
    try:
        store = DurableExperienceStore(factory, tenant_id="tenant-alpha")
        assert (
            service.record_component_experience_output(
                tenant_id="tenant-alpha", text="answer", mode="offline", store=object()
            )
            is None
        )
        other_store = DurableExperienceStore(factory, tenant_id="tenant-beta")
        assert (
            service.record_component_experience_output(
                tenant_id="tenant-alpha", text="answer", mode="offline", store=other_store
            )
            is None
        )
        with pytest.raises(ExperienceValidationError, match="tenant mismatch"):
            service.record_component_experience_feedback(
                tenant_id="tenant-alpha", output_event_id="missing", label="helpful", store=other_store
            )
        with pytest.raises(ExperienceValidationError, match="absent"):
            service.record_component_experience_feedback(
                tenant_id="tenant-alpha", output_event_id="missing", label="helpful", store=store
            )
    finally:
        engine.dispose()

    monkeypatch.setattr(knowledge, "DOC_SOURCES", (*knowledge.DOC_SOURCES, "absent-for-test.md"))
    assert len(service._assistant_knowledge_sha256()) == 64


def test_offline_answer_serves_the_question_not_the_nearest_document():
    """The lifecycle document is for lifecycle questions only.

    Regression (2026-11-06 live screenshot): the lifecycle hijack fired
    whenever the doc ranked in the top matches, so "What is my account
    balance?" returned the whole ML/RL training document as a wall of text
    over the presence stage. A balance question now gets an on-topic
    platform answer; a lifecycle question still gets the full document.
    """
    from ai.assistant.service import offline_text

    balance = offline_text("What is my account balance?")
    assert "Shared ML/RL" not in balance
    assert len(balance) < 4_000

    lifecycle = offline_text("Explain the OOF washover and the PPO promotion path")
    assert "Shared ML/RL learning lifecycle" in lifecycle
