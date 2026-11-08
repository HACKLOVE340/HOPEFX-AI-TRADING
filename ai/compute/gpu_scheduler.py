# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""GPU job scheduling as a bin-packing plan (3.11.09). Plans only; executes nothing.

Jobs are placed by priority (high first) then memory (largest first), each
on the device that leaves the least free memory (best-fit). A job no single
device can hold is refused with a reason, never split silently. A job that
fits a device but not the current free memory is queued, not dropped.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field


class SchedulingError(ValueError):
    pass


@dataclass(frozen=True)
class Gpu:
    gpu_id: str
    memory_gb: float

    def __post_init__(self) -> None:
        if not self.gpu_id or self.memory_gb <= 0:
            raise SchedulingError("gpu needs an id and positive memory")


@dataclass(frozen=True)
class GpuJob:
    job_id: str
    memory_gb: float
    priority: int = 0

    def __post_init__(self) -> None:
        if not self.job_id or self.memory_gb <= 0:
            raise SchedulingError("job needs an id and positive memory")


@dataclass
class SchedulePlan:
    placements: dict[str, str] = field(default_factory=dict)  # job -> gpu
    queued: list[str] = field(default_factory=list)
    refused: dict[str, str] = field(default_factory=dict)
    free_gb: dict[str, float] = field(default_factory=dict)
    executed: bool = False  # a plan is never execution

    def utilisation(self, gpus: Sequence[Gpu]) -> float:
        total = sum(g.memory_gb for g in gpus)
        return (total - sum(self.free_gb.values())) / total


def plan(gpus: Sequence[Gpu], jobs: Sequence[GpuJob]) -> SchedulePlan:
    if not gpus:
        raise SchedulingError("no GPUs declared; nothing can be planned")
    ids = [j.job_id for j in jobs]
    if len(set(ids)) != len(ids):
        raise SchedulingError("job ids must be unique")
    biggest = max(g.memory_gb for g in gpus)
    p = SchedulePlan(free_gb={g.gpu_id: g.memory_gb for g in gpus})
    for j in sorted(jobs, key=lambda j: (-j.priority, -j.memory_gb, j.job_id)):
        if j.memory_gb > biggest:
            p.refused[j.job_id] = f"needs {j.memory_gb} GB; largest device has {biggest} GB"
            continue
        fits = [(free - j.memory_gb, gid) for gid, free in p.free_gb.items() if free >= j.memory_gb]
        if not fits:
            p.queued.append(j.job_id)
            continue
        _, gid = min(fits)
        p.placements[j.job_id] = gid
        p.free_gb[gid] -= j.memory_gb
    return p
