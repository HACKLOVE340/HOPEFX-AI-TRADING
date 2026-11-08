# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""JAX: an array backend for pure numeric utilities.

`run_numeric(fn, *arrays)` converts inputs to `jax.numpy` arrays, runs a
jit-compiled `fn` and hands back NumPy arrays, so callers never hold JAX types.
`zscore` is the worked example. Research/numeric use only; not wired to trading.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

from ai.frameworks._core import FrameworkError, get_adapter

_MIN_VALUES = 2


def run_numeric(fn: Callable[..., Any], *arrays: Any, jit: bool = True) -> Any:
    jax = get_adapter("jax").require()
    jnp = get_adapter("jax").require("jax.numpy")
    compiled = jax.jit(fn) if jit else fn
    out = compiled(*(jnp.asarray(a) for a in arrays))
    if isinstance(out, tuple):
        return tuple(np.asarray(o) for o in out)
    return np.asarray(out)


def zscore(values: Any) -> np.ndarray:
    x = np.asarray(values, dtype=float)
    if x.size < _MIN_VALUES or not np.all(np.isfinite(x)):
        raise FrameworkError("zscore needs at least two finite values")
    jnp = get_adapter("jax").require("jax.numpy")

    def _z(a: Any) -> Any:
        return (a - jnp.mean(a)) / jnp.std(a)

    return run_numeric(_z, x)
