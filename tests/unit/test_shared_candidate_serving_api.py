from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ai.learning.experience_store import DurableExperienceStore
from database.models import LearningExperienceEvent, TrainingDatasetManifest
from ml.shared_candidate_serving import (
    PredictionSuggestion,
    SharedCandidateServingAdapter,
    _normalized_binary_entropy,
)

UTC = timezone.utc


def _manifest(store: DurableExperienceStore) -> str:
    core = {
        "tenant_id": store.tenant_id,
        "manifest_schema_version": "api-test.v1",
        "source": "api-test-market-data",
        "symbol": "XAU_USD",
        "timeframe": "M5",
    }
    manifest_id = hashlib.sha256(
        json.dumps(core, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
    return store.register_manifest({**core, "manifest_id": manifest_id})


# Fixed but REALISTIC digests. They used to be single-character runs ("a"*64,
# "b"*64, …), which is exactly the shape of this session's CONFIG_ENCRYPTION_KEY
# (64 a's, set in conftest): one app startup registers that value in the output
# guardrail's known-secret registry, and every later experience-store append
# carrying the fixture id was refused as credential leakage — in full-suite
# order only, and in a file that never touches the guardrail. Real SHA-256
# digests never contain such runs, so no plausible registered secret collides.
_DIGESTS = {
    name: hashlib.sha256(name.encode()).hexdigest()
    for name in ("sample", "dataset-manifest", "candidate-manifest", "activation-manifest", "signal-model", "artifact")
}


def test_live_candidate_state_and_suggestion_share_durable_decision_lineage(monkeypatch):
    from api import ml_ops

    engine = create_engine("sqlite:///:memory:")
    TrainingDatasetManifest.__table__.create(engine)
    LearningExperienceEvent.__table__.create(engine)
    try:
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        store = DurableExperienceStore(factory, tenant_id="tenant-api")
        manifest_id = _manifest(store)
        sample_id = _DIGESTS["sample"]
        signal_model_sha256 = _DIGESTS["signal-model"]
        candidate_manifest_id = _DIGESTS["candidate-manifest"]
        activation_manifest_id = _DIGESTS["activation-manifest"]
        artifact_sha256 = _DIGESTS["artifact"]
        decision_bar = datetime.now(UTC).replace(microsecond=0)
        source_bar = decision_bar - timedelta(minutes=5)
        decision = store.append(
            event_type="decision",
            idempotency_key="api-test:decision",
            occurred_at=decision_bar,
            available_at=decision_bar,
            decision_id="decision-api-test",
            dataset_id=manifest_id,
            sample_id=sample_id,
            symbol="XAU_USD",
            timeframe="M5",
            payload={"status": "evaluating"},
        )
        store.append(
            event_type="ml_prediction",
            idempotency_key="api-test:ml-prediction",
            occurred_at=source_bar,
            available_at=source_bar,
            dataset_id=manifest_id,
            sample_id=sample_id,
            symbol="XAU_USD",
            timeframe="M5",
            model_sha256=signal_model_sha256,
            payload={"probability": 0.73},
        )
        activation = SimpleNamespace(
            manifest_id=activation_manifest_id,
            candidate_manifest_id=candidate_manifest_id,
            source_manifest_id=manifest_id,
            artifact_sha256=artifact_sha256,
            source_model_sha256s=(signal_model_sha256,),
        )
        adapter = SharedCandidateServingAdapter(store, ".")
        monkeypatch.setattr(adapter, "_activation", activation)
        monkeypatch.setattr(adapter, "load_activation", lambda _activation_id: activation)
        monkeypatch.setattr(
            adapter,
            "predict_observation",
            lambda _observation: PredictionSuggestion(action=1, probability=0.81),
        )
        monkeypatch.setattr(ml_ops, "_shared_rl_adapter", lambda _tenant_id: adapter)

        body = ml_ops.SharedRLPredictionRequest(
            tenant_id="tenant-api",
            technical_features=[0.1] * 32,
            position=0.0,
            unrealized_pnl=-0.04,
            steps_held=2,
            signal={
                "source_dataset_id": manifest_id,
                "model_sha256": signal_model_sha256,
                "evidence_kind": "realized_trades",
                "sample_id": sample_id,
                "source_bar_at": source_bar.isoformat(),
                "decision_bar_at": decision_bar.isoformat(),
                "available_at": source_bar.isoformat(),
                "probability_up": 0.73,
                "normalized_entropy": _normalized_binary_entropy(0.73),
            },
            decision_id="decision-api-test",
            decision_event_id=UUID(decision.event_id),
            decision_bar_at=decision_bar,
            preceding_source_bar_at=source_bar,
        )

        response = __import__("asyncio").run(ml_ops.predict_shared_rl_candidate(activation_manifest_id, body))

        assert response["action_name"] == "buy_suggestion"
        assert response["execution"] == "not_submitted"
        state_event = store.get_event(response["state_event_id"])
        output_event = store.get_event(response["experience_event_id"])
        assert state_event is not None and state_event.event_type == "rl_state"
        assert state_event.parent_event_id == decision.event_id
        assert state_event.decision_id == decision.decision_id
        assert state_event.payload["record_schema_version"] == "hopefx.shared_rl_observation.v2"
        assert len(state_event.payload["observation"]) == 38
        assert abs(state_event.payload["observation"][-3] - 0.73) < 1e-6
        assert state_event.payload["observation"][-1] == 1.0
        assert state_event.payload["normalized_entropy"] == body.signal["normalized_entropy"]
        assert output_event is not None and output_event.event_type == "component_output"
        assert output_event.parent_event_id == state_event.event_id
        assert output_event.payload["decision_id"] == decision.decision_id
        assert output_event.payload["decision_event_id"] == decision.event_id
        assert output_event.payload["output_summary"]["action"] == "buy_suggestion"

        # A replay returns the same immutable state/output events, not duplicate rows.
        replay = __import__("asyncio").run(ml_ops.predict_shared_rl_candidate(activation_manifest_id, body))
        assert replay["state_event_id"] == response["state_event_id"]
        assert replay["experience_event_id"] == response["experience_event_id"]
        assert len(store.list_events(event_type="rl_state")) == 1
        assert len(store.list_events(event_type="component_output")) == 1
    finally:
        engine.dispose()
