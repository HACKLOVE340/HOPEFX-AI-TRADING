# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Symmetric int8 quantisation (crosswalk 3.7.10)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class QuantizedTensor:
    values: np.ndarray  # int8
    scale: np.ndarray  # float32, scalar or per-channel (axis 0)
    shape: tuple[int, ...]

    def dequantize(self) -> np.ndarray:
        s = self.scale.reshape((-1,) + (1,) * (len(self.shape) - 1)) if self.scale.ndim else self.scale
        return self.values.astype(np.float32) * s

    @property
    def nbytes(self) -> int:
        return int(self.values.nbytes + self.scale.nbytes)


def quantize_tensor(w: np.ndarray, *, per_channel: bool = False) -> QuantizedTensor:
    a = np.asarray(w, dtype=np.float32)
    if not np.all(np.isfinite(a)):
        raise ValueError("cannot quantise non-finite weights")
    if per_channel and a.ndim >= 1:
        amax = np.abs(a.reshape(a.shape[0], -1)).max(axis=1)
        scale = np.where(amax > 0, amax / 127.0, 1.0).astype(np.float32)
        q = np.round(a / scale.reshape((-1,) + (1,) * (a.ndim - 1)))
    else:
        amax = float(np.abs(a).max()) if a.size else 0.0
        scale = np.asarray(amax / 127.0 if amax > 0 else 1.0, dtype=np.float32)
        q = np.round(a / scale)
    return QuantizedTensor(np.clip(q, -127, 127).astype(np.int8), scale, a.shape)


def quantize_weights(weights: dict[str, np.ndarray], *, per_channel: bool = False) -> dict[str, QuantizedTensor]:
    return {k: quantize_tensor(v, per_channel=per_channel) for k, v in weights.items()}


def dequantize_weights(q: dict[str, QuantizedTensor]) -> dict[str, np.ndarray]:
    return {k: v.dequantize() for k, v in q.items()}
