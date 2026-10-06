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
    (saved / "advanced_oos_meta.json").write_text(
        json.dumps({"oos_probabilities": [0.37] * dd._MIN_REFERENCE_SAMPLES})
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
