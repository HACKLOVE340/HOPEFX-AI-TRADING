from __future__ import annotations

import hashlib
import json
from pathlib import Path
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

import numpy as np
import pytest

from ml.shared_candidate_serving import (
    ManifestValidationError,
    SignalValidationError,
    SharedCandidateServingAdapter,
)


def _digest(core):
    return hashlib.sha256(json.dumps(core, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


class Store:
    def __init__(self, tenant_id="tenant-a"):
        self.tenant_id = tenant_id
        self.records = {}
        self.registered = []
        self.events = []

    def get_manifest(self, manifest_id):
        return self.records.get(manifest_id)

    def register_manifest(self, manifest, *, manifest_type, source_manifest_id=None):
        manifest_id = manifest["manifest_id"]
        record = {
            "manifest_id": manifest_id,
            "tenant_id": self.tenant_id,
            "manifest_type": manifest_type,
            "source_manifest_id": source_manifest_id,
            "manifest_sha256": manifest_id,
            "manifest": manifest,
        }
        existing = self.records.get(manifest_id)
        if existing is not None and existing != record:
            raise ValueError("immutable conflict")
        self.records[manifest_id] = record
        self.registered.append(manifest_id)
        return manifest_id

    def list_events(self, *, dataset_id=None, event_type=None, limit=1000, **_filters):
        events = self.events
        if dataset_id is not None:
            events = [event for event in events if event.dataset_id == dataset_id]
        if event_type is not None:
            events = [event for event in events if event.event_type == event_type]
        return events[:limit]

    def append(self, **values):
        event = SimpleNamespace(
            event_id=str(uuid5(NAMESPACE_URL, values["idempotency_key"])),
            dataset_id=values.get("dataset_id"),
            event_type=values["event_type"],
            event_sha256=hashlib.sha256(values["idempotency_key"].encode()).hexdigest(),
        )
        self.events.append(event)
        return event


class Model:
    def predict(self, observation, deterministic=True):
        assert observation.shape == (38,)
        return np.asarray([1]), None


def _fixture(tmp_path: Path):
    store = Store()
    source_core = {
        "schema_version": "hopefx.shared_learning_manifest.v1",
        "tenant_id": store.tenant_id,
        "source_data_sha256": "1" * 64,
        "source_candles_sha256": "2" * 64,
        "rl_state": {"version": 2, "dimensions": 38},
        "fold_models": [{"model_sha256": "4" * 64}],
        "final_oos_model": {"model_sha256": "5" * 64},
    }
    source = {**source_core, "manifest_id": _digest(source_core)}
    store.records[source["manifest_id"]] = {
        "manifest_id": source["manifest_id"],
        "tenant_id": store.tenant_id,
        "manifest_type": "shared_ml_rl_dataset",
        "source_manifest_id": None,
        "manifest_sha256": source["manifest_id"],
        "manifest": source,
    }
    source_bar = datetime(2026, 1, 1, 1, tzinfo=UTC)
    store.events.append(
        SimpleNamespace(
            dataset_id=source["manifest_id"],
            event_type="ml_prediction",
            sample_id="3" * 64,
            model_sha256="4" * 64,
            occurred_at=source_bar,
            available_at=source_bar,
        )
    )
    artifact = tmp_path / "candidate-root" / "candidate-leaf" / "ppo.zip"
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b"stable-baselines-candidate")
    artifact_hash = hashlib.sha256(artifact.read_bytes()).hexdigest()
    candidate_core = {
        "schema_version": "hopefx.shared_rl_candidate_manifest.v1",
        "tenant_id": store.tenant_id,
        "source_manifest_id": source["manifest_id"],
        "source_data_sha256": source["source_data_sha256"],
        "source_candles_sha256": source["source_candles_sha256"],
        "rl_state": {"version": 2, "dimensions": 38},
        "training": {"training_role": "oof"},
        "evaluation": {
            "role": "final_oos",
            "evaluation_passes": 1,
            "signal_count": 20,
            "metrics": {"sharpe": 0.1, "max_drawdown": -0.2},
        },
        "artifact": {"filename": artifact.name, "sha256": artifact_hash},
        "promotion_state": "candidate_requires_review",
        "serving_state": "not_serving",
        "created_at": "2026-01-01T00:00:00+00:00",
    }
    candidate = {**candidate_core, "manifest_id": _digest(candidate_core)}
    sidecar = artifact.parent / "candidate_manifest.json"
    sidecar.write_text(json.dumps(candidate), encoding="utf-8")
    store.records[candidate["manifest_id"]] = {
        "manifest_id": candidate["manifest_id"],
        "tenant_id": store.tenant_id,
        "manifest_type": "shared_rl_candidate",
        "source_manifest_id": source["manifest_id"],
        "manifest_sha256": candidate["manifest_id"],
        "manifest": candidate,
    }
    adapter = SharedCandidateServingAdapter(
        store,
        tmp_path / "candidate-root",
        model_loader=lambda path: Model(),
    )
    return store, source, candidate, artifact, adapter


def _refs():
    return {
        "final_oos_evidence": "review://oos/42",
        "baseline_comparison": "review://baseline/42",
        "state_compatibility": "review://state/42",
    }


def test_approval_is_hash_bound_idempotent_and_prediction_is_only_a_suggestion(tmp_path):
    store, source, candidate, artifact, adapter = _fixture(tmp_path)
    identity = {"user_id": "admin-1", "role": "superadmin", "two_factor_verified": True}
    first = adapter.approve_candidate(candidate["manifest_id"], reviewer_identity=identity, review_references=_refs())
    second = adapter.approve_candidate(candidate["manifest_id"], reviewer_identity=identity, review_references=_refs())
    assert first == second
    activation = store.get_manifest(first.manifest_id)
    assert activation["manifest_type"] == "shared_rl_activation"
    assert activation["source_manifest_id"] == candidate["manifest_id"]
    assert store.records[candidate["manifest_id"]]["manifest"]["serving_state"] == "not_serving"
    source_at = "2026-01-01T01:00:00+00:00"
    decision_at = "2026-01-01T02:00:00+00:00"
    signal = {
        "source_dataset_id": source["manifest_id"],
        "model_sha256": "4" * 64,
        "evidence_kind": "realized_trades",
        "sample_id": "3" * 64,
        "source_bar_at": source_at,
        "decision_bar_at": decision_at,
        "available_at": source_at,
        "probability_up": 0.75,
        "normalized_entropy": 0.8112781244591328,
    }
    observation = adapter.build_live_observation(
        np.arange(32, dtype=float),
        position=0,
        unrealized_pnl=0.1,
        steps_held=5,
        signal=signal,
        decision_bar_at=decision_at,
        preceding_source_bar_at=source_at,
        now=decision_at,
    )
    assert observation.shape == (38,)
    assert np.isfinite(observation).all()
    assert observation[-1] == 1.0
    suggestion = adapter.predict_suggestion(
        np.arange(32, dtype=float),
        position=0,
        unrealized_pnl=0,
        steps_held=0,
        signal=signal,
        decision_bar_at=decision_at,
        preceding_source_bar_at=source_at,
        now=decision_at,
    )
    assert suggestion.action == 1
    assert suggestion.probability is None or 0.0 <= suggestion.probability <= 1.0


def test_activation_reloads_from_durable_store_and_revocation_fails_closed(tmp_path):
    store, _source, candidate, _artifact, adapter = _fixture(tmp_path)
    identity = {"user_id": "admin-1", "role": "superadmin", "two_factor_verified": True}
    activation = adapter.approve_candidate(
        candidate["manifest_id"], reviewer_identity=identity, review_references=_refs()
    )

    restarted = SharedCandidateServingAdapter(
        store,
        tmp_path / "candidate-root",
        model_loader=lambda path: Model(),
    )
    assert restarted.load_activation(activation.manifest_id) == activation
    first = restarted.revoke_activation(
        activation.manifest_id, reviewer_identity=identity, reason_code="review_withdrawn"
    )
    replay = restarted.revoke_activation(
        activation.manifest_id, reviewer_identity=identity, reason_code="review_withdrawn"
    )
    assert replay == first
    with pytest.raises(ManifestValidationError, match="revoked"):
        restarted.load_activation(activation.manifest_id)


def test_approval_refuses_role_2fa_and_tampered_artifact(tmp_path):
    _store, _source, candidate, artifact, adapter = _fixture(tmp_path)
    with pytest.raises(ManifestValidationError):
        adapter.approve_candidate(
            candidate["manifest_id"],
            reviewer_identity={"user_id": "x", "role": "admin", "two_factor_verified": True},
            review_references=_refs(),
        )
    with pytest.raises(ManifestValidationError):
        adapter.approve_candidate(
            candidate["manifest_id"],
            reviewer_identity={"user_id": "x", "role": "superadmin", "two_factor_verified": 1},
            review_references=_refs(),
        )
    artifact.write_bytes(b"tampered")
    with pytest.raises(Exception, match="SHA-256"):
        adapter.approve_candidate(
            candidate["manifest_id"],
            reviewer_identity={"user_id": "x", "role": "superadmin", "two_factor_verified": True},
            review_references=_refs(),
        )


def test_injected_symlink_and_manifest_tampering_cannot_defeat_activation_safety(tmp_path):
    store, _source, candidate, artifact, adapter = _fixture(tmp_path)
    outside = tmp_path / "outside.zip"
    outside.write_bytes(artifact.read_bytes())
    artifact.unlink()
    artifact.symlink_to(outside)
    with pytest.raises(Exception, match="absent or ambiguous"):
        adapter.approve_candidate(
            candidate["manifest_id"],
            reviewer_identity={"user_id": "x", "role": "superadmin", "two_factor_verified": True},
            review_references=_refs(),
        )

    _store, _source, candidate, _artifact, adapter = _fixture(tmp_path / "second")
    _store.records[candidate["manifest_id"]]["manifest"]["serving_state"] = "serving"
    with pytest.raises(ManifestValidationError):
        adapter.approve_candidate(
            candidate["manifest_id"],
            reviewer_identity={"user_id": "x", "role": "superadmin", "two_factor_verified": True},
            review_references=_refs(),
        )


def test_signal_rejects_missing_causal_freshness_and_mismatched_identity(tmp_path):
    store, source, candidate, artifact, adapter = _fixture(tmp_path)
    adapter.approve_candidate(
        candidate["manifest_id"],
        reviewer_identity={"user_id": "x", "role": "superadmin", "two_factor_verified": True},
        review_references=_refs(),
    )
    base = {
        "source_dataset_id": source["manifest_id"],
        "model_sha256": "4" * 64,
        "evidence_kind": "realized_trades",
        "sample_id": "3" * 64,
        "source_bar_at": "2026-01-01T01:00:00+00:00",
        "decision_bar_at": "2026-01-01T02:00:00+00:00",
        "available_at": "2026-01-01T01:00:00+00:00",
        "probability_up": 0.5,
        "normalized_entropy": 1.0,
    }
    with pytest.raises(SignalValidationError):
        adapter.validate_signal(
            {**base, "available_at": "2026-01-01T03:00:00+00:00"},
            decision_bar_at=base["decision_bar_at"],
            preceding_source_bar_at=base["source_bar_at"],
        )
    with pytest.raises(SignalValidationError):
        adapter.validate_signal(
            {**base, "source_dataset_id": "4" * 64},
            decision_bar_at=base["decision_bar_at"],
            preceding_source_bar_at=base["source_bar_at"],
        )
    with pytest.raises(SignalValidationError):
        adapter.validate_signal(
            base,
            decision_bar_at=base["decision_bar_at"],
            preceding_source_bar_at=base["source_bar_at"],
            now="2026-01-03T00:00:00+00:00",
        )


def test_observation_rejects_nonfinite_or_wrong_dimension_features(tmp_path):
    _store, _source, _candidate, _artifact, adapter = _fixture(tmp_path)
    with pytest.raises(SignalValidationError):
        adapter.build_observation([0.0] * 31, position=0, unrealized_pnl=0, steps_held=0, probability_up=0.5)
    with pytest.raises(SignalValidationError):
        adapter.build_observation([float("nan")] * 32, position=0, unrealized_pnl=0, steps_held=0, probability_up=0.5)


def test_live_signal_rejects_timestamp_provenance_probability_and_uncertainty_errors(tmp_path):
    _store, source, candidate, _artifact, adapter = _fixture(tmp_path)
    identity = {"user_id": "admin-1", "role": "superadmin", "two_factor_verified": True}
    adapter.approve_candidate(candidate["manifest_id"], reviewer_identity=identity, review_references=_refs())
    base = {
        "source_dataset_id": source["manifest_id"],
        "model_sha256": "4" * 64,
        "evidence_kind": "realized_trades",
        "sample_id": "3" * 64,
        "source_bar_at": "2026-01-01T01:00:00+00:00",
        "decision_bar_at": "2026-01-01T02:00:00+00:00",
        "available_at": "2026-01-01T01:00:00+00:00",
        "probability_up": 0.5,
        "normalized_entropy": 1.0,
    }
    cases = (
        (
            {**base, "decision_bar_at": "2026-01-01T02:01:00+00:00"},
            base["decision_bar_at"],
            base["source_bar_at"],
            None,
        ),
        ({**base, "source_bar_at": "2026-01-01T01:30:00+00:00"}, base["decision_bar_at"], base["source_bar_at"], None),
        ({**base, "source_bar_at": base["decision_bar_at"]}, base["decision_bar_at"], base["decision_bar_at"], None),
        ({**base, "available_at": "2026-01-01T01:01:00+00:00"}, base["decision_bar_at"], base["source_bar_at"], None),
        (base, base["decision_bar_at"], base["source_bar_at"], "2026-01-01T00:30:00+00:00"),
        (base, base["decision_bar_at"], base["source_bar_at"], "2026-01-03T00:00:00+00:00"),
        ({**base, "model_sha256": "6" * 64}, base["decision_bar_at"], base["source_bar_at"], None),
        ({**base, "sample_id": "7" * 64}, base["decision_bar_at"], base["source_bar_at"], None),
        ({**base, "source_dataset_id": "6" * 64}, base["decision_bar_at"], base["source_bar_at"], None),
        ({**base, "probability_up": 1.2}, base["decision_bar_at"], base["source_bar_at"], None),
        ({**base, "normalized_entropy": 0.5}, base["decision_bar_at"], base["source_bar_at"], None),
    )
    for signal, decision_at, preceding_at, now in cases:
        with pytest.raises(SignalValidationError):
            adapter.validate_signal(
                signal,
                decision_bar_at=decision_at,
                preceding_source_bar_at=preceding_at,
                now=now,
            )

    unactivated = SharedCandidateServingAdapter(_store, tmp_path / "unused")
    with pytest.raises(SignalValidationError, match="no approved"):
        unactivated.validate_signal(
            base,
            decision_bar_at=base["decision_bar_at"],
            preceding_source_bar_at=base["source_bar_at"],
        )


def test_candidate_helpers_observation_bounds_and_prediction_fail_closed(tmp_path, monkeypatch):
    import sys
    from contextlib import nullcontext
    from types import SimpleNamespace

    import ml.shared_candidate_serving as serving
    from ml.shared_candidate_serving import ArtifactIntegrityError, SharedCandidateServingError

    with pytest.raises(serving.ManifestValidationError):
        serving._canonical({"value": float("nan")})
    with pytest.raises(serving.SignalValidationError):
        serving._timestamp("not-iso", "stamp")
    with pytest.raises(serving.SignalValidationError):
        serving._timestamp(datetime(2026, 1, 1), "stamp")
    with pytest.raises(serving.SignalValidationError):
        serving._timestamp(None, "stamp")
    with pytest.raises(serving.ManifestValidationError):
        serving._hash("A" * 64, "digest")
    for empty in (None, "", " ", [], {}):
        with pytest.raises(serving.ManifestValidationError):
            serving._nonempty(empty, "field")
    for value in ("not-numeric", float("inf")):
        with pytest.raises(serving.SignalValidationError):
            serving._finite(value, "number")
    assert serving._normalized_binary_entropy(0.0) == 0.0
    assert serving._normalized_binary_entropy(0.5) == 1.0
    with pytest.raises(ValueError):
        serving._normalized_binary_entropy(1.1)
    with pytest.raises(serving.ManifestValidationError):
        serving._check_state_contract([], "state")
    with pytest.raises(serving.ManifestValidationError):
        serving._check_state_contract({"version": True, "dimensions": 38}, "state")
    assert serving.SharedCandidateServingAdapter._source_model_hashes(
        {"model_sha256": "1" * 64, "source_model_sha256": "bad", "source_model_sha256s": ["2" * 64]}
    ) == ("1" * 64, "2" * 64)

    _store, _source, candidate, artifact, adapter = _fixture(tmp_path)
    identity = {"user_id": "admin-1", "role": "superadmin", "two_factor_verified": True}
    with pytest.raises(serving.ManifestValidationError):
        adapter.approve_candidate(candidate["manifest_id"], reviewer_identity=identity, review_references={})
    with pytest.raises(serving.ManifestValidationError):
        adapter.approve_candidate(
            candidate["manifest_id"], reviewer_identity=identity, review_references=_refs(), approval_id=" "
        )
    activation = adapter.approve_candidate(
        candidate["manifest_id"], reviewer_identity=identity, review_references=_refs()
    )

    technical = [0.0] * 32
    valid = adapter.build_observation(technical, position=1.0, unrealized_pnl=2.0, steps_held=200, probability_up=0.0)
    assert valid.shape == (38,) and valid[-2] == 0.0
    invalid_observations = (
        ("not numeric", 0.0, 0.0, 0.0, 0.5),
        (technical, 2.0, 0.0, 0.0, 0.5),
        (technical, 0.0, float("inf"), 0.0, 0.5),
        (technical, 0.0, 0.0, -1.0, 0.5),
        (technical, 0.0, 0.0, 0.0, 1.1),
    )
    for features, position, pnl, held, probability in invalid_observations:
        with pytest.raises(SignalValidationError):
            adapter.build_observation(
                features,
                position=position,
                unrealized_pnl=pnl,
                steps_held=held,
                probability_up=probability,
            )
    with pytest.raises(SignalValidationError):
        adapter.predict_observation(["not numeric"] * 38)
    with pytest.raises(SignalValidationError):
        adapter.predict_observation([0.0] * 37)

    with pytest.raises(ArtifactIntegrityError):
        SharedCandidateServingAdapter(_store, tmp_path / "missing-root")._resolve_artifact(
            candidate["manifest_id"], candidate
        )

    class _Probs:
        def detach(self):
            return self

        def cpu(self):
            return self

        def numpy(self):
            return np.asarray([[0.2, 0.3, 0.5]])

    class _Policy:
        def obs_to_tensor(self, observation):
            return observation, None

        def get_distribution(self, _observation):
            return SimpleNamespace(distribution=SimpleNamespace(probs=_Probs()))

    class _ModelWithProbabilities:
        policy = _Policy()

        def predict(self, _observation, deterministic=True):
            return np.asarray([2]), None

    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(no_grad=nullcontext))
    adapter._model = _ModelWithProbabilities()
    assert adapter.predict_observation(np.zeros(38, dtype=np.float32)).probability == pytest.approx(0.5)
    adapter._model = SimpleNamespace(predict=lambda *_args, **_kwargs: (np.asarray([9]), None))
    with pytest.raises(SharedCandidateServingError, match="unbounded"):
        adapter.predict_observation(np.zeros(38, dtype=np.float32))
    adapter._model = SimpleNamespace(predict=lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("predict")))
    with pytest.raises(SharedCandidateServingError, match="prediction failed"):
        adapter.predict_observation(np.zeros(38, dtype=np.float32))
    artifact.write_bytes(b"tampered after activation")
    adapter._model = None
    adapter._activation = activation
    with pytest.raises(ArtifactIntegrityError, match="changed after approval"):
        adapter.predict_observation(np.zeros(38, dtype=np.float32))


def test_candidate_with_missing_source_manifest_id_is_rejected(tmp_path: Path) -> None:
    store, _source, candidate, _artifact, adapter = _fixture(tmp_path)
    candidate_core = {key: value for key, value in candidate.items() if key != "manifest_id"}
    candidate_core["source_manifest_id"] = None
    manifest_id = _digest(candidate_core)
    invalid_candidate = {**candidate_core, "manifest_id": manifest_id}
    store.records[manifest_id] = {
        "manifest_id": manifest_id,
        "tenant_id": store.tenant_id,
        "manifest_type": "shared_rl_candidate",
        "source_manifest_id": None,
        "manifest_sha256": manifest_id,
        "manifest": invalid_candidate,
    }

    with pytest.raises(ManifestValidationError, match="source manifest ID is missing"):
        adapter._validate_candidate(manifest_id)
