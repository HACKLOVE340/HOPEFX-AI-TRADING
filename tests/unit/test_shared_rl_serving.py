from __future__ import annotations

import hashlib
import importlib
import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _sha(value: bytes | str) -> str:
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


def _store(tmp_path: Path):
    models = importlib.import_module("database.models")
    engine = create_engine("sqlite:///:memory:")
    models.TrainingDatasetManifest.__table__.create(engine)
    models.LearningExperienceEvent.__table__.create(engine)
    models.SharedRLServingPointer.__table__.create(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    from ai.learning import experience_store as module

    return engine, module.DurableExperienceStore(factory, tenant_id="tenant-alpha")


def _candidate(tmp_path: Path, store):
    root = tmp_path / "candidates"
    candidate_dir = root / "dataset-id" / "candidate-1"
    candidate_dir.mkdir(parents=True)
    (candidate_dir / "hopefx_shared_ppo_candidate.zip").write_bytes(b"ppo-candidate")
    (candidate_dir / "shared_ml_final_oos.joblib").write_bytes(b"serialized-classifier")
    artifact_hash = _sha((candidate_dir / "hopefx_shared_ppo_candidate.zip").read_bytes())
    signal_hash = _sha((candidate_dir / "shared_ml_final_oos.joblib").read_bytes())
    names = [f"f{i}" for i in range(4)]
    dataset_core = {
        "schema_version": "hopefx.shared_learning_manifest.v1",
        "tenant_id": "tenant-alpha",
        "symbol": "XAU_USD",
        "timeframe": "H1",
        "source_candles_sha256": "c" * 64,
        "feature_set_version": "test-features-v1",
        "feature_names_sha256": _sha(_canonical(names)),
        "horizon_bars": 1,
        "target_definition": {"min_move_atr": 0.25},
        "final_oos_model": {"model_sha256": "e" * 64},
    }
    dataset_id = _sha(_canonical(dataset_core))
    dataset = {**dataset_core, "manifest_id": dataset_id}
    store.register_manifest(dataset)
    candidate_core = {
        "schema_version": "hopefx.shared_rl_candidate_manifest.v1",
        "tenant_id": "tenant-alpha",
        "created_at": "2026-10-21T12:00:00+00:00",
        "source_manifest_id": dataset_id,
        "source_data_sha256": "d" * 64,
        "source_candles_sha256": "c" * 64,
        "symbol": "XAU_USD",
        "timeframe": "H1",
        "code_revision": "a" * 40,
        "rl_state": {"version": 2, "dimensions": 38},
        "training": {"algorithm": "stable_baselines3.PPO", "training_role": "oof", "oof_transitions_persisted": 100},
        "evaluation": {
            "role": "final_oos",
            "evaluation_passes": 1,
            "metrics": {"sharpe": 0.1, "total_return": 0.02, "max_drawdown": -0.03, "win_rate": 0.55, "trades": 10.0},
        },
        "artifact": {
            "filename": "hopefx_shared_ppo_candidate.zip",
            "relative_path": "dataset-id/candidate-1/hopefx_shared_ppo_candidate.zip",
            "sha256": artifact_hash,
        },
        "signal_model": {
            "filename": "shared_ml_final_oos.joblib",
            "relative_path": "dataset-id/candidate-1/shared_ml_final_oos.joblib",
            "sha256": signal_hash,
            "source_model_sha256": "e" * 64,
            "feature_names": names,
            "feature_names_sha256": _sha(_canonical(names)),
            "feature_set_version": "test-features-v1",
            "horizon_bars": 1,
            "min_move_atr": 0.25,
        },
        "promotion_state": "candidate_requires_review",
        "serving_state": "not_serving",
    }
    candidate_id = _sha(_canonical(candidate_core))
    manifest = {**candidate_core, "manifest_id": candidate_id}
    store.register_manifest(manifest, manifest_type="shared_rl_candidate", source_manifest_id=dataset_id)
    (candidate_dir / "candidate_manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
    (candidate_dir / "model_checksums.json").write_text(
        json.dumps(
            {
                "hopefx_shared_ppo_candidate.zip": artifact_hash,
                "shared_ml_final_oos.joblib": signal_hash,
            }
        )
    )
    return root, candidate_id, manifest


def _review(**overrides):
    from ml.shared_serving import ActivationReview

    values = {
        "expected_active_manifest_id": None,
        "idempotency_key": "activation-test-1",
        "approval_note": "Reviewed holdout, leakage, costs, and live-feed compatibility.",
        "reviewed_leakage": True,
        "reviewed_oos": True,
        "reviewed_costs_and_risk": True,
        "reviewed_live_feed": True,
    }
    values.update(overrides)
    return ActivationReview(**values)


class _Classifier:
    def predict_proba(self, matrix):
        assert list(matrix.columns) == ["f0", "f1", "f2", "f3"]
        return np.asarray([[0.25, 0.75]])


class _PPO:
    observation_space = SimpleNamespace(shape=(38,))
    action_space = SimpleNamespace(n=3)

    def predict(self, observation, deterministic=True):
        assert observation.shape == (38,)
        assert deterministic is True
        return 1, None


def _candles(count=100):
    rows = []
    previous = 2000.0
    for i in range(count):
        close = 2000 + 0.1 * i + 7 * math.sin(i / 2.3)
        opened = previous
        rows.append(
            {
                "timestamp": (pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(hours=i)).isoformat(),
                "open": opened,
                "high": max(opened, close) + 1,
                "low": min(opened, close) - 1,
                "close": close,
                "volume": 10 + i,
            }
        )
        previous = close
    return rows


def test_activation_requires_full_human_review_and_compare_and_swap(tmp_path, monkeypatch):
    from ml.shared_serving import ActivationConflict, activate_shared_candidate

    engine, store = _store(tmp_path)
    root, candidate_id, _ = _candidate(tmp_path, store)
    monkeypatch.setenv("HOPEFX_RL_CANDIDATE_ROOT", str(root))
    try:
        with pytest.raises(ValueError, match="leakage"):
            activate_shared_candidate(
                store,
                candidate_id,
                actor_id="superadmin-1",
                review=_review(reviewed_leakage=False),
            )
        active = activate_shared_candidate(
            store,
            candidate_id,
            actor_id="superadmin-1",
            review=_review(),
        )
        assert active.active_manifest_id == candidate_id
        assert active.revision == 1
        assert store.get_active_rl_candidate("XAU_USD", "H1") == candidate_id
        activation_replay = activate_shared_candidate(
            store,
            candidate_id,
            actor_id="superadmin-1",
            review=_review(),
        )
        assert activation_replay.revision == 1
        with pytest.raises(ActivationConflict):
            activate_shared_candidate(
                store,
                candidate_id,
                actor_id="superadmin-2",
                review=_review(idempotency_key="activation-test-2"),
            )
        assert len(store.list_events(event_type="rl_policy_activation")) == 1
        from ml.shared_serving import deactivate_shared_policy

        deactivated = deactivate_shared_policy(
            store,
            "XAU_USD",
            "H1",
            expected_active_manifest_id=candidate_id,
            actor_id="superadmin-1",
            idempotency_key="deactivation-test-1",
            approval_note="Disabling the policy after an operator safety review.",
        )
        assert deactivated.active_manifest_id is None
        assert deactivated.revision == 2
        assert store.get_active_rl_candidate("XAU_USD", "H1") is None
        replay = deactivate_shared_policy(
            store,
            "XAU_USD",
            "H1",
            expected_active_manifest_id=candidate_id,
            actor_id="superadmin-1",
            idempotency_key="deactivation-test-1",
            approval_note="Disabling the policy after an operator safety review.",
        )
        assert replay.revision == 2
        assert replay.active_manifest_id is None
        assert len(store.list_events(event_type="rl_policy_activation")) == 2
    finally:
        engine.dispose()


def test_activation_refuses_cross_tenant_candidates_and_tampered_artifacts(tmp_path, monkeypatch):
    from ml.shared_serving import activate_shared_candidate

    engine, store = _store(tmp_path)
    root, candidate_id, _ = _candidate(tmp_path, store)
    monkeypatch.setenv("HOPEFX_RL_CANDIDATE_ROOT", str(root))
    try:
        other_tenant = importlib.import_module("ai.learning.experience_store").DurableExperienceStore(
            store._session_factory, tenant_id="tenant-beta"
        )
        with pytest.raises(ValueError, match="not found"):
            activate_shared_candidate(
                other_tenant,
                candidate_id,
                actor_id="superadmin-1",
                review=_review(),
            )
        candidate_path = root / "dataset-id/candidate-1/hopefx_shared_ppo_candidate.zip"
        candidate_path.write_bytes(b"tampered")
        with pytest.raises(ValueError, match="checksum"):
            activate_shared_candidate(
                store,
                candidate_id,
                actor_id="superadmin-1",
                review=_review(),
            )
    finally:
        engine.dispose()


def test_serving_builds_causal_38d_state_and_records_ml_and_rl_lineage(tmp_path, monkeypatch):
    from ml.shared_serving import SharedRLServingAdapter, activate_shared_candidate

    engine, store = _store(tmp_path)
    root, candidate_id, manifest = _candidate(tmp_path, store)
    monkeypatch.setenv("HOPEFX_RL_CANDIDATE_ROOT", str(root))
    feature_at = pd.Timestamp(_candles()[-1]["timestamp"])
    decision_at = feature_at + pd.Timedelta(hours=1)
    monkeypatch.setattr(
        "ml.shared_serving._build_latest_signal_features",
        lambda *_args, **_kwargs: (pd.DataFrame([[1.0, 2.0, 3.0, 4.0]], columns=["f0", "f1", "f2", "f3"]), feature_at),
    )
    monkeypatch.setattr(
        "ml.shared_serving._market_features",
        lambda _bars: np.arange(32, dtype=np.float32),
    )
    activation = activate_shared_candidate(
        store,
        candidate_id,
        actor_id="superadmin-1",
        review=_review(),
    )
    adapter = SharedRLServingAdapter(
        store,
        symbol="XAU_USD",
        timeframe="H1",
        ppo_loader=lambda _path, _sha: _PPO(),
        classifier_loader=lambda _path, _sha: _Classifier(),
    )
    try:
        with pytest.raises(ValueError, match="at least 100 closed OHLCV bars"):
            adapter.predict(
                _candles()[-99:],
                decision_at=decision_at,
                position=1,
                unrealized_return=0.125,
                steps_held=7,
            )
        with pytest.raises(ValueError, match="close availability"):
            adapter.predict(
                _candles(),
                decision_at=decision_at - pd.Timedelta(minutes=1),
                position=1,
                unrealized_return=0.125,
                steps_held=7,
            )
        decision = adapter.predict(
            _candles(),
            decision_at=decision_at,
            position=1,
            unrealized_return=0.125,
            steps_held=7,
        )
        assert decision.action == 1
        assert decision.action_name == "BUY"
        assert decision.observation.shape == (38,)
        assert decision.source_available_at == feature_at + pd.Timedelta(hours=1)
        np.testing.assert_array_equal(decision.observation[:32], np.arange(32, dtype=np.float32))
        np.testing.assert_allclose(decision.observation[32:], [1.0, 0.125, 0.07, 0.75, 0.811278, 1.0], atol=1e-5)
        events = store.list_events(event_type="rl_serving_decision")
        assert len(events) == 1
        assert events[0].parent_event_id
        assert events[0].model_sha256 == manifest["artifact"]["sha256"]
        assert events[0].dataset_id == manifest["source_manifest_id"]
        assert events[0].payload["observation_dimensions"] == 38
        assert events[0].payload["state"][33] == pytest.approx(0.125)
        prediction = store.list_events(event_type="live_ml_prediction")
        assert len(prediction) == 1
        assert prediction[0].model_sha256 == manifest["signal_model"]["sha256"]
        assert prediction[0].payload["source_available_at"] == decision.source_available_at.isoformat()
        assert events[0].parent_event_id == prediction[0].event_id
        assert activation.revision == 1
        repeated = adapter.predict(
            _candles(),
            decision_at=decision_at + pd.Timedelta(minutes=1),
            position=1,
            unrealized_return=0.125,
            steps_held=7,
        )
        assert repeated.prediction_event_id == decision.prediction_event_id
        assert len(store.list_events(event_type="live_ml_prediction")) == 1
        assert len(store.list_events(event_type="rl_serving_decision")) == 2
        from ml.shared_serving import NoActiveSharedPolicy, deactivate_shared_policy

        deactivate_shared_policy(
            store,
            "XAU_USD",
            "H1",
            expected_active_manifest_id=candidate_id,
            actor_id="superadmin-1",
            idempotency_key="deactivation-after-inference",
            approval_note="Disable after the adapter cache invalidation regression.",
        )
        with pytest.raises(NoActiveSharedPolicy):
            adapter.predict(
                _candles(),
                decision_at=decision_at + pd.Timedelta(hours=1),
                position=1,
                unrealized_return=0.125,
                steps_held=8,
            )
    finally:
        engine.dispose()


def test_serving_refuses_missing_active_candidate_and_bad_decision_timing(tmp_path):
    from ml.shared_serving import NoActiveSharedPolicy, SharedRLServingAdapter

    engine, store = _store(tmp_path)
    adapter = SharedRLServingAdapter(store, symbol="XAU_USD", timeframe="H1")
    try:
        with pytest.raises(NoActiveSharedPolicy):
            adapter.predict(
                _candles(), decision_at="2026-01-01T06:00:00Z", position=0, unrealized_return=0, steps_held=0
            )
    finally:
        engine.dispose()


def test_offline_and_online_assistant_know_shared_rl_is_review_gated_and_advisory_only():
    from ai.assistant.knowledge import platform_brief
    from ai.assistant.service import offline_text

    query = "How does shared PPO candidate activation and live RL serving work?"
    offline = offline_text(query)
    online = platform_brief(query)
    for content in (offline, online):
        assert "superadmin" in content.lower()
        assert "2FA" in content
        assert "38" in content
        assert "risk" in content.lower()
        assert "advisory" in content.lower()
