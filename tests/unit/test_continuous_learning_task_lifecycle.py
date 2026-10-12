"""Continuous-learning background tasks must recover and stop coherently."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_cancelled_retraining_releases_local_busy_state():
    import ml.continuous_learning as cl

    entered = asyncio.Event()

    async def collecting():
        entered.set()
        await asyncio.Event().wait()

    retrainer = cl.RetrainingOrchestrator()
    # The production environment requires the active model's serving contract
    # before retraining starts. Keep that safety gate exercised rather than
    # making the cancellation fixture rely on a development-only fallback.
    retrainer._model_registry = SimpleNamespace(
        active_version=lambda: {"target_horizon_bars": 1},
    )
    retrainer._collect_training_data = collecting
    task = asyncio.create_task(retrainer._trigger_retraining_locked(None, SimpleNamespace()))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert retrainer.state is cl.RetrainingState.IDLE


@pytest.mark.asyncio
async def test_shutdown_cleans_subscriber_and_lease_after_monitor_failed():
    import ml.continuous_learning as cl

    async def crashed():
        raise RuntimeError("monitor crashed")

    pipe = cl.ContinuousLearningPipeline()
    pipe._running = True
    pipe._monitor_task = asyncio.create_task(crashed())
    subscriber = asyncio.create_task(asyncio.Event().wait())
    pipe._prediction_task = subscriber
    pipe._evidence_lease = SimpleNamespace(release=AsyncMock())
    await asyncio.sleep(0)
    try:
        await pipe.stop()
        assert subscriber.cancelled()
        assert pipe._monitor_task is None
        assert pipe._prediction_task is None
        pipe._evidence_lease.release.assert_awaited_once()
    finally:
        subscriber.cancel()
        await asyncio.gather(subscriber, return_exceptions=True)


@pytest.mark.asyncio
async def test_start_recovers_failed_monitor_task():
    import ml.continuous_learning as cl

    async def crashed():
        raise RuntimeError("monitor crashed")

    pipe = cl.ContinuousLearningPipeline()
    pipe._running = True
    old_task = asyncio.create_task(crashed())
    await asyncio.sleep(0)
    pipe._monitor_task = old_task
    pipe._initialize_reference_distributions = AsyncMock()
    entered = asyncio.Event()

    async def monitor():
        entered.set()
        await asyncio.Event().wait()

    pipe._monitoring_loop = monitor
    try:
        await pipe.start()
        await asyncio.sleep(0)
        assert entered.is_set()
        assert pipe._monitor_task is not old_task
    finally:
        await pipe.stop()


@pytest.mark.asyncio
async def test_concurrent_start_creates_only_one_monitor():
    import ml.continuous_learning as cl

    pipe = cl.ContinuousLearningPipeline()
    monitors = []

    async def initialize():
        await asyncio.sleep(0)

    async def monitor():
        monitors.append(asyncio.current_task())
        await asyncio.Event().wait()

    pipe._initialize_reference_distributions = AsyncMock(side_effect=initialize)
    pipe._monitoring_loop = monitor
    try:
        await asyncio.gather(pipe.start(), pipe.start())
        await asyncio.sleep(0)
        pipe._initialize_reference_distributions.assert_awaited_once()
        assert len(monitors) == 1
    finally:
        await pipe.stop()
        for task in monitors:
            task.cancel()
        await asyncio.gather(*monitors, return_exceptions=True)
