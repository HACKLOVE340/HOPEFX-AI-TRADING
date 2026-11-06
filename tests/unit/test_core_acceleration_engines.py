# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Behaviour of core/acceleration: feature maths and the inference queue.

torch and cupy are not installed in CI. The inference engine is built without
its torch-dependent ``__init__``, so its queue, batching, timeout and task
logic run for real. The feature engine runs against a numpy-backed stand-in
for ``cupy``: every call it makes exists in numpy except ``asnumpy``, which is
the identity on a CPU array.
"""

from __future__ import annotations

import asyncio
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock

import numpy as np
import pytest

import core.acceleration as acc
from core.acceleration import GPUConfig, GPUFeatureEngine, GPUInferenceEngine

pytestmark = pytest.mark.unit


def _numpy_cupy() -> ModuleType:
    mod = ModuleType("cupy")
    for name in ("array", "diff", "convolve", "ones", "stack", "sqrt"):
        setattr(mod, name, getattr(np, name))
    mod.__dict__["asnumpy"] = lambda a: np.asarray(a)
    return mod


@pytest.fixture
def feature_engine(monkeypatch):
    monkeypatch.setitem(sys.modules, "cupy", _numpy_cupy())
    return GPUFeatureEngine()


def _inference(batch_size: int = 3, max_latency_ms: float = 50.0) -> GPUInferenceEngine:
    """An engine without the torch-dependent __init__."""
    engine = object.__new__(GPUInferenceEngine)
    engine.config = GPUConfig(batch_size=batch_size, max_latency_ms=max_latency_ms)
    engine.batch_queue = asyncio.Queue(maxsize=1000)
    engine.results = {}
    engine.running = False
    object.__setattr__(engine, "_process_batch", AsyncMock())
    return engine


# ── feature engine ───────────────────────────────────────────────────────────


def test_rolling_mean_matches_a_plain_sliding_average(feature_engine):
    arr = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    got = feature_engine._rolling_mean(arr, 3)
    assert np.allclose(got, [2.0, 3.0, 4.0])


def test_rolling_std_matches_numpy_on_each_window(feature_engine):
    rng = np.random.default_rng(7)
    arr = rng.normal(size=60)
    got = feature_engine._rolling_std(arr, 5)
    expected = np.array([arr[i : i + 5].std() for i in range(len(arr) - 4)])
    assert np.allclose(got, expected, atol=1e-9)


def test_compute_returns_seventeen_features_per_bar(feature_engine):
    prices = 2000.0 + np.cumsum(np.random.default_rng(1).normal(0, 1, 120))
    volumes = np.abs(np.random.default_rng(2).normal(100, 10, 120)) + 1.0
    out = feature_engine.compute(prices, volumes)
    # 4 windows x (return mean, return std, price mean, price deviation) + 1 volume ratio.
    assert out.shape[-1] == 17
    assert np.isfinite(out).all()


def test_compute_on_a_flat_market_has_no_return_volatility(feature_engine):
    prices = np.full(80, 1950.0)
    volumes = np.full(80, 10.0)
    out = feature_engine.compute(prices, volumes)
    # Column 0 is the 5-bar return mean and column 1 the 5-bar return std.
    assert np.allclose(out[:, 0], 0.0)
    assert np.allclose(out[:, 1], 0.0, atol=1e-9)
    # The price deviation from its own moving average is zero on a flat series.
    assert np.allclose(out[:, 3], 0.0)
    # Volume ratio is 1 when volume is constant.
    assert np.allclose(out[:, -1], 1.0)


# ── inference engine: the request path ───────────────────────────────────────


@pytest.mark.asyncio
async def test_infer_times_out_to_a_neutral_answer_when_nothing_is_processed():
    engine = _inference(max_latency_ms=1.0)
    result = await engine.infer(np.zeros(4), "req-1")
    assert result == {"error": "timeout", "direction": 0.5, "confidence": 0}


@pytest.mark.asyncio
async def test_infer_returns_the_result_the_batch_processor_sets():
    engine = _inference(batch_size=1, max_latency_ms=2000.0)

    async def fulfil(batch, ids):
        for rid in ids:
            engine.results[rid].set_result({"direction": 0.9, "confidence": 0.8, "request_id": rid})
            del engine.results[rid]

    engine._process_batch = AsyncMock(side_effect=fulfil)
    engine.running = True
    processor = asyncio.create_task(engine.batch_processor())
    try:
        result = await engine.infer(np.ones(4), "req-2")
    finally:
        engine.running = False
        await processor
    assert result["request_id"] == "req-2"
    assert result["direction"] == 0.9


@pytest.mark.asyncio
async def test_batch_processor_groups_queued_requests_up_to_the_batch_size():
    engine = _inference(batch_size=3)
    for i in range(5):
        engine.batch_queue.put_nowait((f"r{i}", np.full(4, float(i))))
    engine.running = True

    async def stop_after_first(batch, ids):
        engine.running = False

    engine._process_batch = AsyncMock(side_effect=stop_after_first)
    await asyncio.wait_for(engine.batch_processor(), timeout=2.0)

    engine._process_batch.assert_awaited_once()
    batch, ids = engine._process_batch.await_args.args
    assert ids == ["r0", "r1", "r2"]
    assert len(batch) == 3


@pytest.mark.asyncio
async def test_batch_processor_flushes_a_partial_batch_after_the_wait_window():
    engine = _inference(batch_size=8)
    engine.batch_queue.put_nowait(("only", np.zeros(4)))
    engine.running = True

    async def stop(batch, ids):
        engine.running = False

    engine._process_batch = AsyncMock(side_effect=stop)
    await asyncio.wait_for(engine.batch_processor(), timeout=2.0)
    _, ids = engine._process_batch.await_args.args
    assert ids == ["only"]


@pytest.mark.asyncio
async def test_batch_processor_with_an_empty_queue_processes_nothing():
    engine = _inference(batch_size=4)
    engine.running = True

    async def stop_soon():
        await asyncio.sleep(0.02)
        engine.running = False

    stopper = asyncio.create_task(stop_soon())
    await asyncio.wait_for(engine.batch_processor(), timeout=2.0)
    await stopper
    engine._process_batch.assert_not_awaited()


# ── inference engine: start and stop ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_start_runs_the_batch_processor_and_holds_its_task(monkeypatch):
    engine = _inference()
    ran = asyncio.Event()

    async def fake_processor():
        ran.set()
        while engine.running:
            await asyncio.sleep(0.005)

    engine.batch_processor = fake_processor
    engine.start()
    assert engine.running is True
    await asyncio.wait_for(ran.wait(), timeout=2.0)
    held = [t for t in acc._HELD_TASKS]
    assert len(held) == 1
    engine.stop()
    for _ in range(10):
        if not acc._HELD_TASKS:
            break
        await asyncio.sleep(0.01)
    assert not acc._HELD_TASKS


@pytest.mark.asyncio
async def test_stop_clears_the_running_flag():
    engine = _inference()
    engine.running = True
    engine.stop()
    assert engine.running is False


# ── inference engine: the torch path, with a numpy-backed fake torch ─────────


class _T:
    """Just enough of a torch tensor for the engine's buffer and result handling."""

    def __init__(self, a):
        self.a = np.asarray(a)

    def float(self):
        return _T(self.a.astype(np.float64))

    def to(self, _device):
        return self

    def cpu(self):
        return self

    def numpy(self):
        return self.a

    def __getitem__(self, key):
        return _T(self.a[key])

    def __setitem__(self, key, value):
        self.a[key] = value.a if isinstance(value, _T) else value


class _Ctx:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeModel:
    def __init__(self, *_a, **_k):
        pass

    def to(self, _device):
        return self

    def eval(self):
        return self

    def __call__(self, x):
        n = x.a.shape[0]
        return _T(np.tile([0.3, 0.7], (n, 1))), _T(np.full(n, 0.8))


@pytest.fixture
def fake_torch(monkeypatch):
    fake = SimpleNamespace(
        device=lambda name: name,
        zeros=lambda *shape, device=None, dtype=None: _T(np.zeros(shape, dtype=dtype or np.float32)),
        from_numpy=lambda a: _T(a),
        float16=np.float16,
        float32=np.float32,
        no_grad=lambda: _Ctx(),
        cuda=SimpleNamespace(
            is_available=lambda: False,
            get_device_name=lambda _i: "fake",
            amp=SimpleNamespace(autocast=lambda enabled: _Ctx()),
        ),
        jit=SimpleNamespace(script=lambda m: m),
    )
    monkeypatch.setattr(acc, "torch", fake)
    monkeypatch.setattr(acc, "QuantizedTransformer", _FakeModel)
    return fake


def test_the_default_constructor_builds_an_engine(fake_torch):
    # Regression: the buffer dtype read the constructor argument, so the default
    # config=None raised AttributeError before the engine could be used.
    engine = GPUInferenceEngine()
    assert engine.config.mixed_precision is True
    assert engine.input_buffer.a.dtype == np.float16
    assert engine.running is False


def test_a_full_precision_engine_uses_float32_buffers(fake_torch):
    engine = GPUInferenceEngine(GPUConfig(mixed_precision=False, batch_size=4))
    assert engine.input_buffer.a.dtype == np.float32
    assert engine.input_buffer.a.shape == (4, 100, 512)


@pytest.mark.asyncio
async def test_process_batch_pads_runs_the_model_and_answers_each_request(fake_torch):
    engine = GPUInferenceEngine(GPUConfig(batch_size=3, mixed_precision=False))
    loop = asyncio.get_running_loop()
    fut_a, fut_b = loop.create_future(), loop.create_future()
    engine.results = {"a": fut_a, "b": fut_b}

    # Two real requests in a batch of three: the third slot is padded.
    await engine._process_batch([np.ones((100, 512)), np.full((100, 512), 2.0)], ["a", "b"])

    assert fut_a.result()["request_id"] == "a"
    assert fut_b.result()["request_id"] == "b"
    assert engine.results == {}  # both answered and removed from the table


@pytest.mark.asyncio
async def test_process_batch_sets_the_direction_and_confidence(fake_torch):
    engine = GPUInferenceEngine(GPUConfig(batch_size=2, mixed_precision=False))
    future = asyncio.get_running_loop().create_future()
    engine.results = {"req": future}

    await engine._process_batch([np.ones((100, 512))], ["req"])

    result = future.result()
    assert result == {"direction": 0.7, "confidence": 0.8, "request_id": "req"}
    assert "req" not in engine.results


@pytest.mark.asyncio
async def test_a_request_that_already_timed_out_is_skipped_quietly(fake_torch):
    engine = GPUInferenceEngine(GPUConfig(batch_size=2, mixed_precision=False))
    await engine._process_batch([np.ones((100, 512))], ["gone"])  # nothing waiting: no error
    assert engine.results == {}
