from __future__ import annotations

import json

import pytest

import ml.drift_detector as dd

pytestmark = pytest.mark.unit


class _AsyncRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    async def set(self, key, value, *, ex=None):
        self.values[key] = value
        return True

    async def get(self, key):
        return self.values.get(key)


@pytest.mark.asyncio
async def test_versioned_advanced_model_uses_measured_advanced_oos_sidecar(tmp_path, monkeypatch):
    saved = tmp_path / "models"
    saved.mkdir()
    # This test is about ALIAS RESOLUTION (`advanced_oos_v1` -> the sidecar that
    # belongs to `advanced_oos`), so the fixture must be a sidecar the detector
    # would actually accept. A bare `{"oos_probabilities": [...]}` no longer is:
    # the reference is now bound to the artifact at runtime, and a file that
    # declares no digest cannot be bound to anything. Filling the identity in
    # keeps this test about routing the alias rather than about the
    # (separately tested) refusal of unbindable references.
    import hashlib

    from ml.drift_detector import DriftDetectorService as _Service

    # The digest the detector binds against is the SERVED artifact's, resolved
    # through the registry — not a file this fixture invents. Asking the service
    # for it keeps the fixture honest: if the served model changes, this test
    # follows it instead of asserting on a digest that stopped being true.
    # The tracker under test is `advanced_oos_v1`; that is the name the alias
    # table keys on, and the name the detector binds identity against.
    service = _Service()
    served_digest = service._serving_artifact_sha256("advanced_oos_v1")
    served_features = service._serving_feature_count("advanced_oos_v1")
    assert served_digest, "the alias target must have a servable artifact"
    assert served_features, "the alias target must declare its feature count"

    (saved / "advanced_oos_meta.json").write_text(
        json.dumps(
            {
                "oos_probabilities": [0.37] * dd._MIN_REFERENCE_SAMPLES,
                "model_sha256": served_digest,
                "feature_count": served_features,
            }
        )
    )
    detector = dd.DriftDetectorService(saved_model_dir=saved)
    monkeypatch.setattr(dd, "_detector", detector)
    redis = _AsyncRedis()

    report = await dd.record_deployment_prediction("advanced_oos_v1", 0.61, redis_client=redis)

    tracker = detector._trackers["advanced_oos_v1"]
    assert tracker._reference is not None
    assert float(tracker._reference.mean()) == pytest.approx(0.37)
    assert list(tracker._window) == [0.61]
    assert report["scope"] == "deployment_shared"
    assert report["last_observed_model"] == "advanced_oos_v1"
    assert dd._SHARED_REPORT_KEY in redis.values


@pytest.mark.asyncio
async def test_deployment_report_reads_the_shared_leader_snapshot(monkeypatch):
    redis = _AsyncRedis()
    expected = {
        "overall_status": "warming_up",
        "scope": "deployment_shared",
        "shared_state_available": True,
        "last_observation_at": "2026-10-06T08:00:00+00:00",
    }
    redis.values[dd._SHARED_REPORT_KEY] = json.dumps(expected)

    async def _redis():
        return redis

    import cache.redis_client as rc

    monkeypatch.setattr(rc, "get_redis", _redis)

    assert await dd.get_deployment_drift_report() == expected


@pytest.mark.asyncio
async def test_distributed_api_refuses_to_label_process_local_state_as_deployment_state(
    tmp_path,
    monkeypatch,
):
    detector = dd.DriftDetectorService(saved_model_dir=tmp_path / "models")
    monkeypatch.setattr(dd, "_detector", detector)
    monkeypatch.setenv("APP_ENV", "production")

    async def _no_redis():
        return None

    import cache.redis_client as rc

    monkeypatch.setattr(rc, "get_redis", _no_redis)

    report = await dd.get_deployment_drift_report()

    assert report["scope"] == "process_local"
    assert report["shared_state_available"] is False
    assert report["overall_status"] == "shared_state_unavailable"
    assert report["local_overall_status"] == "reference_insufficient"
