# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Edge packaging (3.11.04): int8 weights checked against a device budget.

``package_for_edge`` quantises numpy weights with ``ml.compression``,
measures packaged size, reconstruction error and the latency of a supplied
forward function on the dequantised weights, and REFUSES (``BudgetExceeded``)
when any budget is broken. ``export_onnx`` needs the ``onnx`` package, which
is not installed here, so it raises ``EdgeExportUnavailable``; running an
existing .onnx file goes through ``ai.frameworks.onnxruntime_bridge`` (which
requires a signed manifest). No device is targeted or deployed to.
"""

from __future__ import annotations

import importlib.util
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from ml.compression.quantize import dequantize_weights
from ml.compression.report import compress


class BudgetExceeded(RuntimeError):
    def __init__(self, breaches: dict[str, str]) -> None:
        super().__init__("; ".join(f"{k}: {v}" for k, v in breaches.items()))
        self.breaches = breaches


class EdgeExportUnavailable(RuntimeError):
    """The export toolchain is not installed. Nothing was exported."""


@dataclass(frozen=True)
class EdgeBudget:
    max_bytes: int
    max_latency_ms: float
    max_rel_error: float = 0.05


@dataclass(frozen=True)
class EdgePackage:
    quantized: dict
    size_bytes: int
    original_bytes: int
    rel_l2_error: float
    latency_ms: float


Forward = Callable[[dict[str, np.ndarray], np.ndarray], np.ndarray]


def package_for_edge(
    weights: dict[str, np.ndarray],
    forward: Forward,
    sample: np.ndarray,
    budget: EdgeBudget,
    *,
    repeats: int = 20,
) -> EdgePackage:
    q, rep = compress(weights, per_channel=True)
    restored = dequantize_weights(q)
    forward(restored, sample)  # warm-up
    t0 = time.perf_counter()
    for _ in range(repeats):
        forward(restored, sample)
    latency_ms = (time.perf_counter() - t0) / repeats * 1000
    breaches: dict[str, str] = {}
    if rep.compressed_bytes > budget.max_bytes:
        breaches["size"] = f"{rep.compressed_bytes} B > {budget.max_bytes} B"
    if latency_ms > budget.max_latency_ms:
        breaches["latency"] = f"{latency_ms:.3f} ms > {budget.max_latency_ms} ms (measured on this host)"
    if rep.rel_l2_error > budget.max_rel_error:
        breaches["error"] = f"{rep.rel_l2_error:.4f} > {budget.max_rel_error}"
    if breaches:
        raise BudgetExceeded(breaches)
    return EdgePackage(q, rep.compressed_bytes, rep.original_bytes, rep.rel_l2_error, latency_ms)


def export_onnx(*_args, **_kwargs):
    if importlib.util.find_spec("onnx") is None:
        raise EdgeExportUnavailable("ONNX export needs the 'onnx' package, which is not installed. Nothing exported.")
    raise EdgeExportUnavailable("ONNX graph construction for numpy weight dicts is not implemented.")
