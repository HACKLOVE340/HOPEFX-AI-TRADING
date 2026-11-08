# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The contract between the loop and its trainers (WP-5 implements it in ``ml/trainers/``).

A trainer fits on ``dataset.train`` ONLY, writes one artifact under ``workdir``,
and returns a :class:`Candidate`. It never reads ``dataset.holdout``, never
registers, promotes or activates anything, and places no order.
"""

from __future__ import annotations

import importlib
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from ml.loop.datasets import LoopDataset

logger = logging.getLogger(__name__)

#: Rows in, P(up) (or, for rl_policy, an expected reward) per row out.
Predictor = Callable[[Sequence[Mapping[str, float]]], Sequence[float]]


@dataclass(frozen=True)
class Candidate:
    name: str
    consumer: str
    artifact_path: Path
    predict: Predictor
    feature_set_id: str
    hyperparameters: Mapping[str, Any] = field(default_factory=dict)
    seed: int = 0


@runtime_checkable
class Trainer(Protocol):
    name: str
    consumer: str  # one of ml.loop.datasets.CONSUMERS

    def fit(self, dataset: LoopDataset, *, workdir: Path, seed: int) -> Candidate: ...


def discover_trainers(module: str = "ml.trainers") -> list[Trainer]:
    """Trainers exported by ``module`` as ``TRAINERS`` or ``get_trainers()``; none if absent."""
    try:
        mod = importlib.import_module(module)
    except ModuleNotFoundError:
        return []
    found = mod.get_trainers() if hasattr(mod, "get_trainers") else getattr(mod, "TRAINERS", [])
    out = []
    for t in found:
        if isinstance(t, Trainer):
            out.append(t)
        else:
            logger.warning("discover_trainers: %r does not satisfy the Trainer protocol; skipped", t)
    return out
