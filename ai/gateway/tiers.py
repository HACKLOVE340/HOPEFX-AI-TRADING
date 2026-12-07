"""Model tiers S < M < L < XL and a registry that records every state change.

Design-only, additive: nothing here loads, downloads, trains or runs a model,
and nothing in the live chat or trading path imports it. See
``docs/architecture/model-tiers.md``.

``measured`` on a model is empty until ``TierRegistry.record_eval`` fills it
with scores and a named source; it can never be supplied at registration.
"""

from __future__ import annotations

import dataclasses
import enum
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone


class ModelTier(enum.IntEnum):
    S = 1
    M = 2
    L = 3
    XL = 4


class ModelState(enum.Enum):
    REGISTERED = "registered"
    SERVABLE = "servable"
    ACTIVE = "active"
    RETIRED = "retired"


@dataclass(frozen=True)
class HardwareNeed:
    kind: str  # "cpu" or "gpu"
    min_vram_gb: float = 0.0


CPU = HardwareNeed("cpu")


def gpu(min_vram_gb: float) -> HardwareNeed:
    return HardwareNeed("gpu", float(min_vram_gb))


class TierTransitionRefused(Exception):
    """A state change was refused; the model's state is unchanged."""


@dataclass(frozen=True)
class TierModel:
    id: str
    tier: ModelTier
    version: tuple[int, ...]
    base_model: str
    licence: str
    sha256: str | None
    hardware_need: HardwareNeed
    state: ModelState = ModelState.REGISTERED
    measured: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class TransitionRecord:
    model_id: str
    old: ModelState
    new: ModelState
    proposer: str
    approver: str
    reason: str
    at: str


_ALLOWED: dict[ModelState, frozenset[ModelState]] = {
    ModelState.REGISTERED: frozenset({ModelState.SERVABLE, ModelState.RETIRED}),
    ModelState.SERVABLE: frozenset({ModelState.ACTIVE, ModelState.RETIRED}),
    ModelState.ACTIVE: frozenset({ModelState.SERVABLE, ModelState.RETIRED}),
    ModelState.RETIRED: frozenset(),
}


class TierRegistry:
    """In-memory registry. No delete: retiring is the only way out."""

    def __init__(self) -> None:
        self._models: dict[str, TierModel] = {}
        self.audit: list[TransitionRecord] = []

    def register(self, model: TierModel) -> None:
        if model.id in self._models:
            raise ValueError(f"model {model.id!r} already registered")
        if model.state is not ModelState.REGISTERED:
            raise ValueError("a model enters the registry in state 'registered'")
        if model.measured:
            raise ValueError("measured must be empty at registration; an eval fills it")
        self._models[model.id] = model

    def get(self, model_id: str) -> TierModel:
        return self._models[model_id]

    def list(self, include_retired: bool = False) -> list[TierModel]:
        return [m for m in self._models.values() if include_retired or m.state is not ModelState.RETIRED]

    @staticmethod
    def _key(m: TierModel) -> tuple[int, tuple[int, ...]]:
        return (int(m.tier), m.version)

    def ranked(self, include_retired: bool = False) -> list[TierModel]:
        """Highest rank first: higher tier, then higher version."""
        return sorted(self.list(include_retired), key=self._key, reverse=True)

    def outranks(self, a_id: str, b_id: str) -> bool:
        return self._key(self._models[a_id]) > self._key(self._models[b_id])

    def transition(self, model_id: str, new: ModelState, *, proposer: str, approver: str, reason: str) -> TierModel:
        old_model = self._models[model_id]
        old = old_model.state
        if new not in _ALLOWED[old]:
            raise TierTransitionRefused(f"{old.value} -> {new.value} is not allowed")
        if not (reason or "").strip():
            raise TierTransitionRefused("a reason is required")
        if not (proposer or "").strip() or not (approver or "").strip():
            raise TierTransitionRefused("proposer and approver are required")
        if proposer == approver:
            raise TierTransitionRefused("approver must differ from proposer")
        self._models[model_id] = dataclasses.replace(old_model, state=new)
        self.audit.append(
            TransitionRecord(
                model_id,
                old,
                new,
                proposer,
                approver,
                reason.strip(),
                datetime.now(timezone.utc).isoformat(),
            )
        )
        return self._models[model_id]

    def record_eval(self, model_id: str, scores: Mapping[str, float], *, source: str) -> TierModel:
        """Fill ``measured`` from a named eval. Scores must be finite, in [0, 1]."""
        if not (source or "").strip():
            raise ValueError("an eval source is required")
        for task, score in scores.items():
            if not isinstance(score, (int, float)) or not math.isfinite(score) or not 0 <= score <= 1:
                raise ValueError(f"score for {task!r} must be a finite number in [0, 1]")
        old = self._models[model_id]
        merged = {**old.measured, **{k: float(v) for k, v in scores.items()}}
        self._models[model_id] = dataclasses.replace(old, measured=merged)
        return self._models[model_id]
