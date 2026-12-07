# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Foundation-model pretraining run-plan contract (domain 46). A plan, a cost estimate, and a refusal.

Nothing is trained. ``execute`` always raises. Cost figures are ESTIMATES from caller-supplied
hardware assumptions (6*N*D FLOPs rule of thumb), not quotes.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass

from ml.training_clearance import GovernedAsset as Asset
from ml.training_clearance import can_train
from ml.distributed.plan import NO_CLUSTER_REASON, ClusterUnavailable, ComputePlan


class MixtureRefused(ValueError):
    """An asset is not cleared for training; ``refusals`` maps asset id to the reason."""

    def __init__(self, refusals: dict[str, str]) -> None:
        super().__init__("; ".join(f"{k}: {v}" for k, v in refusals.items()))
        self.refusals = refusals


@dataclass(frozen=True)
class MixtureEntry:
    asset_id: str
    sha256: str
    weight: float  # normalised, sums to 1


@dataclass(frozen=True)
class DataMixtureManifest:
    entries: tuple[MixtureEntry, ...]
    manifest_sha256: str


def build_mixture(weighted_assets: list[tuple[Asset, float]]) -> DataMixtureManifest:
    """Only assets for which ``can_train`` holds. Any other asset refuses the whole mixture."""
    if not weighted_assets:
        raise MixtureRefused({"<mixture>": "empty"})
    refusals: dict[str, str] = {}
    for asset, w in weighted_assets:
        if not math.isfinite(w) or w <= 0:
            refusals[asset.id] = "weight must be positive and finite"
        elif not can_train(asset):
            s = asset.source
            refusals[asset.id] = (
                f"not cleared for training (training_allowed={s.training_allowed}, "
                f"licence={s.licence_review_status.value}, state={asset.state.value}, personal_data={s.personal_data_present})"
            )
    if refusals:
        raise MixtureRefused(refusals)
    total = sum(w for _, w in weighted_assets)
    entries = tuple(MixtureEntry(a.id, a.sha256, w / total) for a, w in sorted(weighted_assets, key=lambda t: t[0].id))
    blob = json.dumps([[e.asset_id, e.sha256, round(e.weight, 12)] for e in entries]).encode()
    return DataMixtureManifest(entries, hashlib.sha256(blob).hexdigest())


@dataclass(frozen=True)
class TokenBudget:
    total_tokens: int
    sequence_length: int
    parameters: int

    def __post_init__(self) -> None:
        if min(self.total_tokens, self.sequence_length, self.parameters) < 1:
            raise ValueError("token budget values must be >= 1")

    @property
    def tokens_per_parameter(self) -> float:
        return self.total_tokens / self.parameters


@dataclass(frozen=True)
class CheckpointSchedule:
    every_steps: int
    keep_last: int = 3

    def __post_init__(self) -> None:
        if self.every_steps < 1 or self.keep_last < 1:
            raise ValueError("checkpoint schedule values must be >= 1")

    def steps(self, total_steps: int) -> list[int]:
        return list(range(self.every_steps, total_steps + 1, self.every_steps))


@dataclass(frozen=True)
class HardwareAssumption:
    peak_flops_per_gpu: float  # e.g. 989e12 for bf16 dense on an H100 class part; caller's number
    model_flops_utilisation: float  # 0 < mfu <= 1
    usd_per_gpu_hour: float

    def __post_init__(self) -> None:
        if self.peak_flops_per_gpu <= 0 or not 0 < self.model_flops_utilisation <= 1 or self.usd_per_gpu_hour < 0:
            raise ValueError("invalid hardware assumption")


@dataclass(frozen=True)
class CostEstimate:
    total_flops: float
    gpu_hours: float
    wall_clock_hours: float
    usd: float
    is_estimate: bool = True


@dataclass(frozen=True)
class PretrainingRunPlan:
    name: str
    mixture: DataMixtureManifest
    budget: TokenBudget
    compute: ComputePlan
    checkpoints: CheckpointSchedule
    hardware: HardwareAssumption

    def total_steps(self) -> int:
        tokens_per_step = self.compute.global_batch_size * self.budget.sequence_length
        return math.ceil(self.budget.total_tokens / tokens_per_step)

    def estimate_cost(self) -> CostEstimate:
        self.compute.validate()
        flops = 6.0 * self.budget.parameters * self.budget.total_tokens
        gpus = self.compute.world_size
        eff = self.hardware.peak_flops_per_gpu * self.hardware.model_flops_utilisation
        gpu_seconds = flops / eff
        gpu_hours = gpu_seconds / 3600.0
        return CostEstimate(flops, gpu_hours, gpu_hours / gpus, gpu_hours * self.hardware.usd_per_gpu_hour)

    def validate(self) -> PretrainingRunPlan:
        self.compute.validate()
        if not self.name.strip():
            raise ValueError("a run plan needs a name")
        if self.compute.global_batch_size * self.budget.sequence_length > self.budget.total_tokens:
            raise ValueError("one step would consume more tokens than the whole budget")
        return self


def execute(plan: PretrainingRunPlan) -> None:
    """Refuses. There is no GPU cluster and no training code behind this function."""
    plan.validate()
    raise ClusterUnavailable(NO_CLUSTER_REASON)
