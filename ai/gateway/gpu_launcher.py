"""Queue of approved GPU jobs. Emits launch INTENTS only; it executes nothing.

Starts nothing unless ``TIER_LAUNCHER_ENABLED`` is exactly "true" (default off),
the job has an approver different from its proposer, a plan digest, a finite
positive budget cap, and its model is registered or servable and fits the host.
"""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass

from ai.gateway.hardware import HostReport, host_satisfies
from ai.gateway.tiers import ModelState, TierRegistry

ENV_FLAG = "TIER_LAUNCHER_ENABLED"


@dataclass(frozen=True)
class ApprovedJob:
    job_id: str
    model_id: str
    kind: str
    plan_digest: str
    proposer: str
    approver: str
    budget_cap: float


@dataclass(frozen=True)
class LaunchIntent:
    job_id: str
    model_id: str
    kind: str
    plan_digest: str
    budget_cap: float


@dataclass(frozen=True)
class SkipRecord:
    job_id: str
    reason: str


class GpuLauncher:
    def __init__(self, registry: TierRegistry, env: Mapping[str, str] | None = None) -> None:
        self._registry = registry
        self._env = os.environ if env is None else env
        self._queue: list[ApprovedJob] = []
        self._launched: set[str] = set()
        self.intents: list[LaunchIntent] = []
        self.skips: list[SkipRecord] = []

    def submit(self, job: ApprovedJob) -> None:
        self._queue.append(job)

    def _refusal(self, job: ApprovedJob, host: HostReport) -> str | None:
        approver = (job.approver or "").strip()
        if not approver or approver == job.proposer:
            return "not approved by someone other than the proposer"
        if not (job.plan_digest or "").strip():
            return "no plan digest"
        cap = job.budget_cap
        if not isinstance(cap, (int, float)) or not math.isfinite(cap) or cap <= 0:
            return "budget cap missing or not a finite positive number"
        try:
            model = self._registry.get(job.model_id)
        except KeyError:
            return f"unknown model {job.model_id!r}"
        if model.state not in (ModelState.REGISTERED, ModelState.SERVABLE):
            return f"model state {model.state.value} cannot be launched"
        if not host_satisfies(model.hardware_need, host):
            return "hardware need not met by host"
        return None

    def tick(self, host: HostReport) -> list[LaunchIntent]:
        if self._env.get(ENV_FLAG) != "true":
            self.skips.extend(SkipRecord(j.job_id, f"launcher disabled ({ENV_FLAG}!=true)") for j in self._queue)
            return []
        out: list[LaunchIntent] = []
        for job in self._queue:
            if job.job_id in self._launched:
                continue
            why = self._refusal(job, host)
            if why:
                self.skips.append(SkipRecord(job.job_id, why))
                continue
            intent = LaunchIntent(job.job_id, job.model_id, job.kind, job.plan_digest, job.budget_cap)
            self._launched.add(job.job_id)
            out.append(intent)
        self.intents.extend(out)
        return out
