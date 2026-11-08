# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Ray: distributed map of a pure function over items on an initialised cluster.

There is no silent local fallback: without Ray this raises
`FrameworkUnavailable`, and with Ray but no initialised cluster it raises
`RayNotInitialised` instead of quietly running serially and reporting it as
distributed. `ray.init` is the operator's decision (address, resources), so
this never calls it. Functions from trading packages are refused.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from ai.frameworks._core import FrameworkError, FrameworkGovernanceError, get_adapter

_BANNED_ROOTS = {"backtesting", "risk", "execution", "brokers"}


class RayNotInitialised(FrameworkError):
    """Ray is installed but no cluster is connected; nothing was run."""


def distributed_map(fn: Callable[[Any], Any], items: Iterable[Any], *, num_cpus: float = 1.0) -> list[Any]:
    root = (getattr(fn, "__module__", "") or "").split(".")[0]
    if root in _BANNED_ROOTS:
        raise FrameworkGovernanceError(f"{fn!r} comes from trading package {root!r}; refused")
    ray = get_adapter("ray").require()
    if not ray.is_initialized():
        raise RayNotInitialised("call ray.init(address=...) first; no local fallback is substituted")
    remote = ray.remote(num_cpus=num_cpus)(fn)
    return list(ray.get([remote.remote(x) for x in items]))
