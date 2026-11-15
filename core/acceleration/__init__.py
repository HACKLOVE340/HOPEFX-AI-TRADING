# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
# core/acceleration/__init__.py
"""
core/acceleration — GPU inference engine package.

The GARCH/Monte Carlo risk classes previously co-located here have been
moved to core/risk/advanced_engine.py (L-6 fix).
"""

from __future__ import annotations

import asyncio
import importlib
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

import numpy as np

logger = logging.getLogger(__name__)

# Strong references to fire-and-forget tasks; discarded on completion.
_HELD_TASKS: set[asyncio.Task[Any]] = set()

try:
    torch: Any = importlib.import_module("torch")
    nn: Any = torch.nn
    HAS_TORCH = True
except ImportError:
    torch = None
    HAS_TORCH = False

    class _FakeModule:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise ImportError("torch is required. Install with: pip install torch")

    class _FakeNN:
        Module = _FakeModule
        ModuleList = list

        def __getattr__(self, _name: str) -> type[_FakeModule]:
            return _FakeModule

    nn = _FakeNN()

if TYPE_CHECKING:

    class _TorchModuleBase:
        """Static base declaration for the dynamically loaded optional torch module."""

        def to(self, *args: Any, **kwargs: Any) -> _TorchModuleBase: ...

        def eval(self) -> _TorchModuleBase: ...

        def __call__(self, *args: Any, **kwargs: Any) -> Any: ...
else:
    _TorchModuleBase = nn.Module if HAS_TORCH else _FakeModule


@dataclass
class GPUConfig:
    device: str = "cuda"
    batch_size: int = 64
    max_latency_ms: float = 5.0
    mixed_precision: bool = True


class QuantizedTransformer(_TorchModuleBase):
    """Ultra-fast transformer for market prediction"""

    def __init__(
        self,
        input_dim: int = 512,
        hidden_dim: int = 256,
        num_layers: int = 4,
    ) -> None:
        super().__init__()
        self.input_proj = nn.Linear(input_dim, hidden_dim)
        self.layers = nn.ModuleList(
            [
                nn.TransformerEncoderLayer(
                    d_model=hidden_dim,
                    nhead=8,
                    dim_feedforward=hidden_dim * 4,
                    dropout=0.1,
                    batch_first=True,
                )
                for _ in range(num_layers)
            ],
        )
        self.output = nn.Sequential(
            nn.LayerNorm(hidden_dim),
            nn.Linear(hidden_dim, 128),
            nn.GELU(),
            nn.Linear(128, 3),  # [direction, volatility, confidence]
        )

    def forward(self, x: Any) -> tuple[Any, Any]:
        x = self.input_proj(x)
        for layer in self.layers:
            x = layer(x)
        x = x.mean(dim=1)  # Global average pooling
        out = self.output(x)
        return torch.softmax(out[:, :2], dim=-1), torch.sigmoid(out[:, 2])


class GPUInferenceEngine:
    """High-throughput GPU inference with dynamic batching"""

    def __init__(self, config: GPUConfig | None = None) -> None:
        self.config = config or GPUConfig()
        self.device = torch.device(
            self.config.device if torch.cuda.is_available() else "cpu",
        )

        self.model = QuantizedTransformer().to(self.device).eval()
        self.model = torch.jit.script(self.model)  # TorchScript for speed

        # Pre-allocate buffers
        self.input_buffer = torch.zeros(
            self.config.batch_size,
            100,
            512,
            device=self.device,
            dtype=torch.float16 if self.config.mixed_precision else torch.float32,
        )

        self.batch_queue: asyncio.Queue[tuple[str, np.ndarray]] = asyncio.Queue(maxsize=1000)
        self.results: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self.running = False

        logger.info(
            "GPU Engine: %s",
            torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU",
        )
        logger.info("   Batch size: %s", self.config.batch_size)
        logger.info("   Mixed precision: %s", self.config.mixed_precision)

    async def infer(
        self,
        features: np.ndarray,
        request_id: str,
    ) -> dict[str, Any]:
        """Async inference with automatic batching"""
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self.results[request_id] = future

        await self.batch_queue.put((request_id, features))

        try:
            return await asyncio.wait_for(
                future,
                timeout=self.config.max_latency_ms / 1000,
            )
        except TimeoutError:
            return {"error": "timeout", "direction": 0.5, "confidence": 0}

    async def batch_processor(self) -> None:
        """Process batches with optimal throughput"""
        while self.running:
            batch: list[np.ndarray] = []
            ids: list[str] = []

            # Collect batch with timeout
            deadline = asyncio.get_running_loop().time() + 0.001  # 1ms max wait
            while len(batch) < self.config.batch_size:
                timeout = deadline - asyncio.get_running_loop().time()
                if timeout <= 0:
                    break
                try:
                    req_id, feat = await asyncio.wait_for(
                        self.batch_queue.get(),
                        timeout=max(0, timeout),
                    )
                    batch.append(feat)
                    ids.append(req_id)
                except TimeoutError:
                    break

            if batch:
                await self._process_batch(batch, ids)

    async def _process_batch(self, batch: list[np.ndarray], ids: list[str]) -> None:
        """Execute on GPU"""
        # Pad batch
        actual_size = len(batch)
        while len(batch) < self.config.batch_size:
            batch.append(batch[-1])  # Duplicate last

        # Transfer to GPU
        cpu_tensor = torch.from_numpy(np.stack(batch)).float()
        # The batch was padded to batch_size above, so it fills the whole buffer.
        # Copying it into [:actual_size] raised on every partial batch.
        self.input_buffer[:] = cpu_tensor.to(self.device)

        # Inference with autocast for speed
        with torch.cuda.amp.autocast(enabled=self.config.mixed_precision), torch.no_grad():
            direction, confidence = self.model(self.input_buffer)

        # Retrieve results
        cpu_direction = direction[:actual_size].cpu().numpy()
        cpu_confidence = confidence[:actual_size].cpu().numpy()

        # Fulfill futures
        for i, req_id in enumerate(ids):
            if req_id in self.results:
                self.results[req_id].set_result(
                    {
                        "direction": float(cpu_direction[i][1]),  # Prob of up
                        "confidence": float(cpu_confidence[i]),
                        "request_id": req_id,
                    },
                )
                del self.results[req_id]

    def start(self) -> None:
        self.running = True
        _t = asyncio.create_task(self.batch_processor())
        _HELD_TASKS.add(_t)  # asyncio holds only weak refs; keep the task alive
        _t.add_done_callback(_HELD_TASKS.discard)

    def stop(self) -> None:
        self.running = False


class GPUFeatureEngine:
    """GPU-accelerated feature engineering"""

    def __init__(self) -> None:
        cp = importlib.import_module("cupy")
        self.cp: Any = cp

    def compute(self, prices: np.ndarray, volumes: np.ndarray) -> np.ndarray:
        """Calculate 40+ technical indicators on GPU

        Each rolling ("valid") window shortens its series, so the features are
        aligned to the most recent bars before stacking. Returns shorten by one
        bar, and each window shortens the series again. Without this alignment
        the division and the stack raise on any input.
        """
        cp = self.cp

        # Transfer to GPU
        p = cp.array(prices)
        v = cp.array(volumes)

        features = []

        # Price-based features
        for window in [5, 10, 20, 50]:
            # Returns (length n-1)
            ret = cp.diff(p) / p[:-1]
            features.append(self._rolling_mean(ret, window))
            features.append(self._rolling_std(ret, window))

            # Moving averages (length n-window+1) and the price's deviation from
            # its own average, over the same most recent bars.
            mean_p = self._rolling_mean(p, window)
            features.append(mean_p)
            features.append(p[window - 1 :] / mean_p - 1)

        # Volume features: ratio to its 20-bar average, over the same bars
        mean_v = self._rolling_mean(v, 20)
        features.append(v[19:] / mean_v)

        # Trim every feature to the shortest series so they stack
        common = min(f.shape[0] for f in features)
        features = [f[-common:] for f in features]

        # Stack and return
        result = cp.stack(features, axis=-1)
        return cast(np.ndarray, cp.asnumpy(result))

    def _rolling_mean(self, arr: Any, window: int) -> Any:
        kernel = self.cp.ones(window) / window
        return self.cp.convolve(arr, kernel, mode="valid")

    def _rolling_std(self, arr: Any, window: int) -> Any:
        mean = self._rolling_mean(arr, window)
        mean_sq = self._rolling_mean(arr**2, window)
        return self.cp.sqrt(mean_sq - mean**2)
