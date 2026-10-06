from __future__ import annotations

from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


class _FakeRedis:
    def __init__(self):
        self.values = {}

    async def set(self, key, value, *, nx=False, ex=None):
        if nx and key in self.values:
            return False
        self.values[key] = value
        return True

    async def get(self, key):
        return self.values.get(key)

    async def exists(self, key):
        return int(key in self.values)

    async def eval(self, script, _nkeys, key, token, *args):
        if self.values.get(key) != token:
            return 0
        if "del" in script:
            self.values.pop(key, None)
            return 1
        return 1


@pytest.mark.asyncio
async def test_multiworker_mutation_lease_allows_only_one_owner(monkeypatch):
    import ml.continuous_learning as cl

    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    monkeypatch.setenv("APP_ENV", "development")
    redis = _FakeRedis()
    bus = SimpleNamespace(_redis=redis, _degraded=False)

    first = cl._MLMutationLease(bus)
    second = cl._MLMutationLease(bus)
    assert await first.acquire() is True
    assert await second.acquire() is False
    await first.release()
    assert await second.acquire() is True
    await second.release()


@pytest.mark.asyncio
async def test_multiworker_retrain_refuses_without_shared_redis(monkeypatch):
    import ml.continuous_learning as cl

    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    monkeypatch.setenv("APP_ENV", "development")
    retrainer = cl.RetrainingOrchestrator()
    called = False

    async def _collect():
        nonlocal called
        called = True
        return None

    monkeypatch.setattr(retrainer, "_collect_training_data", _collect)

    class _Registry:
        def register(self, **kwargs):
            return kwargs

    report = cl.DriftReport(
        timestamp=cl.datetime.now(cl.UTC),
        drift_type=cl.DriftType.PERFORMANCE_DRIFT,
        score=1.0,
        threshold=0.0,
        is_drifted=True,
    )
    bus = SimpleNamespace(_redis=None, _degraded=True)

    result = await retrainer.trigger_retraining(
        report,
        model_registry=_Registry(),
        data_store=object(),
        event_bus=bus,
    )

    assert result is None
    assert called is False


@pytest.mark.asyncio
async def test_multiworker_promotion_refuses_without_shared_redis(monkeypatch):
    import ml.continuous_learning as cl

    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    monkeypatch.setenv("APP_ENV", "development")
    n = cl._SHADOW_MIN_PREDICTIONS + 100
    shadow = cl.ShadowDeployment()
    shadow.deploy_shadow("candidate", object())
    shadow._shadows["candidate"] = cl.ShadowResult(
        model_version="candidate",
        predictions=n,
        correct_predictions=int(n * 0.75),
        champion_correct_predictions=int(n * 0.55),
        challenger_only_wins=int(n * 0.25),
        champion_only_wins=int(n * 0.05),
        ties=int(n * 0.70),
        total_pnl=150.0,
        champion_pnl=100.0,
    )

    class _Registry:
        def __init__(self):
            self.called = False

        def promote(self, version):
            self.called = True

    registry = _Registry()
    gate = cl.ChampionChallenger(
        registry,
        SimpleNamespace(_redis=None, _degraded=True),
    )

    assert await gate.promote_if_ready(shadow, "candidate") is False
    assert registry.called is False


@pytest.mark.asyncio
async def test_shared_success_cooldown_is_owner_safe(monkeypatch):
    import ml.continuous_learning as cl

    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    monkeypatch.setenv("APP_ENV", "development")
    redis = _FakeRedis()
    bus = SimpleNamespace(_redis=redis, _degraded=False)

    assert await cl._shared_retrain_cooldown_active(bus) is False
    assert await cl._claim_shared_retrain_cooldown(bus, "owner-a") is True
    assert await cl._shared_retrain_cooldown_active(bus) is True
    assert await cl._claim_shared_retrain_cooldown(bus, "owner-b") is False
    await cl._release_shared_retrain_cooldown(bus, "owner-b")
    assert await cl._shared_retrain_cooldown_active(bus) is True
    await cl._release_shared_retrain_cooldown(bus, "owner-a")
    assert await cl._shared_retrain_cooldown_active(bus) is False

@pytest.mark.asyncio
async def test_multiworker_prediction_evidence_has_single_leader(monkeypatch):
    import ml.continuous_learning as cl

    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    monkeypatch.setenv("APP_ENV", "development")
    redis = _FakeRedis()
    bus = SimpleNamespace(_redis=redis, _degraded=False)
    first = cl.ContinuousLearningPipeline()
    second = cl.ContinuousLearningPipeline()
    first._event_bus = bus
    second._event_bus = bus

    message = {
        "type": "prediction",
        "scored": True,
        "model_version": "champion-v1",
        "decision_id": "decision-a",
        "symbol": "XAU_USD",
        "timeframe_s": 86400,
        "bar_close": 2500.0,
        "probability": 0.61,
        "bar_timestamp": "2026-10-05T00:00:00+00:00",
        "features": {"rsi": 52.0},
    }

    await first._on_prediction(message)
    await second._on_prediction(message)

    assert len(first._drift_bar_keys) + len(second._drift_bar_keys) == 1
    assert first.health()["distributed_evidence_leader"] is True
    assert second.health()["distributed_evidence_leader"] is False

    await first._evidence_lease.release()
    await second._evidence_lease.release()


@pytest.mark.asyncio
async def test_multiworker_evidence_fails_closed_without_shared_redis(monkeypatch):
    import ml.continuous_learning as cl

    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    monkeypatch.setenv("APP_ENV", "development")
    pipeline = cl.ContinuousLearningPipeline()
    pipeline._event_bus = SimpleNamespace(_redis=None, _degraded=True)

    await pipeline._on_prediction(
        {
            "type": "prediction",
            "scored": True,
            "model_version": "champion-v1",
            "decision_id": "decision-a",
            "symbol": "XAU_USD",
            "timeframe_s": 86400,
            "bar_close": 2500.0,
            "probability": 0.61,
            "bar_timestamp": "2026-10-05T00:00:00+00:00",
            "features": {"rsi": 52.0},
        }
    )

    assert pipeline._drift_bar_keys == {}
    health = pipeline.health()
    assert health["distributed_evidence_leader"] is False
    assert health["distributed_evidence_leadership_error"]


@pytest.mark.asyncio
async def test_evidence_leadership_can_fail_over_after_release(monkeypatch):
    import ml.continuous_learning as cl

    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    monkeypatch.setenv("APP_ENV", "development")
    redis = _FakeRedis()
    bus = SimpleNamespace(_redis=redis, _degraded=False)
    first = cl.ContinuousLearningPipeline()
    second = cl.ContinuousLearningPipeline()
    first._event_bus = bus
    second._event_bus = bus

    assert await first._ensure_evidence_leadership() is True
    assert await second._ensure_evidence_leadership() is False
    await first._evidence_lease.release()
    assert await second._ensure_evidence_leadership() is True

    await second._evidence_lease.release()

