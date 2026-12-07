# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Distributed-training compute plan (domain 49): a validated contract, and a refusal to launch.

No process is started and nothing is trained. ``launch`` always raises ``ClusterUnavailable``.
"""

from __future__ import annotations

from dataclasses import dataclass


class PlanInvalid(ValueError):
    """The parallelism layout is inconsistent; ``problems`` lists every inconsistency."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


class ClusterUnavailable(RuntimeError):
    """There is no GPU cluster attached to this deployment."""


NO_CLUSTER_REASON = (
    "No GPU cluster is available to HOPEFX: the platform runs on a single host without accelerators "
    "attached to a scheduler. This plan is a contract only; nothing was launched."
)


@dataclass(frozen=True)
class ComputePlan:
    nodes: int
    gpus_per_node: int
    data_parallel: int
    tensor_parallel: int
    pipeline_parallel: int
    micro_batch_size: int = 1
    global_batch_size: int = 1
    num_layers: int | None = None
    num_attention_heads: int | None = None

    @property
    def world_size(self) -> int:
        return self.nodes * self.gpus_per_node

    def problems(self) -> list[str]:
        p: list[str] = []
        for name in (
            "nodes",
            "gpus_per_node",
            "data_parallel",
            "tensor_parallel",
            "pipeline_parallel",
            "micro_batch_size",
            "global_batch_size",
        ):
            if getattr(self, name) < 1:
                p.append(f"{name} must be >= 1")
        if p:
            return p
        product = self.data_parallel * self.tensor_parallel * self.pipeline_parallel
        if product != self.world_size:
            p.append(f"data*tensor*pipeline = {product} but world size = nodes*gpus_per_node = {self.world_size}")
        if self.tensor_parallel > self.gpus_per_node or self.gpus_per_node % self.tensor_parallel:
            p.append("tensor parallel must divide gpus_per_node (keep tensor-parallel groups inside one node)")
        if self.num_layers is not None and self.num_layers % self.pipeline_parallel:
            p.append(f"num_layers={self.num_layers} not divisible by pipeline_parallel={self.pipeline_parallel}")
        if self.num_attention_heads is not None and self.num_attention_heads % self.tensor_parallel:
            p.append(
                f"num_attention_heads={self.num_attention_heads} not divisible by tensor_parallel={self.tensor_parallel}"
            )
        per_step = self.data_parallel * self.micro_batch_size
        if self.global_batch_size % per_step:
            p.append(
                f"global_batch_size={self.global_batch_size} not divisible by data_parallel*micro_batch_size={per_step}"
            )
        return p

    def validate(self) -> ComputePlan:
        problems = self.problems()
        if problems:
            raise PlanInvalid(problems)
        return self

    def gradient_accumulation_steps(self) -> int:
        self.validate()
        return self.global_batch_size // (self.data_parallel * self.micro_batch_size)


def launch(plan: ComputePlan) -> None:
    """Refuses. Validating first means the caller learns about layout errors before the cluster one."""
    plan.validate()
    raise ClusterUnavailable(NO_CLUSTER_REASON)
