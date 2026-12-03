# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""LoRA / QLoRA fine-tune PLAN: contract and validation only. It never runs.

`run_lora` validates and then raises `TrainerUnavailable` (the same class as
`ml.governed_training`) unconditionally: no training happens here, none is
simulated, and nothing is recorded as a run. Real runs are GPU-gated, approved
via `ai.gateway.gpu_launcher`, and happen later.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from ml.governed_training.contract import DatasetNotTrainable, TrainerUnavailable
from ml.training_clearance import can_train

QUANT_TYPES = ("nf4", "fp4")
_MODULE = re.compile(r"[A-Za-z0-9_.]+")
MAX_RANK = 256


class LoraPlanError(ValueError):
    pass


@dataclass(frozen=True)
class LoraPlan:
    base_model_id: str
    rank: int
    alpha: float
    target_modules: tuple[str, ...]
    datasets: tuple[tuple[str, Any], ...]  # (dataset id, ai.knowledge Asset)
    author: str
    git_commit: str
    dropout: float = 0.0
    load_in_4bit: bool = False
    quant_type: str = "nf4"
    double_quant: bool = True

    @property
    def kind(self) -> str:
        return "qlora" if self.load_in_4bit else "lora"

    def validate(self) -> None:
        if not self.base_model_id.strip():
            raise LoraPlanError("base_model_id is required")
        if isinstance(self.rank, bool) or not isinstance(self.rank, int) or not 1 <= self.rank <= MAX_RANK:
            raise LoraPlanError(f"rank must be an int in [1, {MAX_RANK}]")
        a = self.alpha
        if isinstance(a, bool) or not isinstance(a, (int, float)) or not math.isfinite(a) or not 0 < a <= 4096:
            raise LoraPlanError("alpha must be a finite number in (0, 4096]")
        mods = tuple(self.target_modules)
        if not mods or len(set(mods)) != len(mods) or any(not _MODULE.fullmatch(m or "") for m in mods):
            raise LoraPlanError("target_modules must be a non-empty set of unique module names")
        d = self.dropout
        if isinstance(d, bool) or not isinstance(d, (int, float)) or not 0.0 <= d < 1.0:
            raise LoraPlanError("dropout must be in [0, 1)")
        if not isinstance(self.load_in_4bit, bool) or not isinstance(self.double_quant, bool):
            raise LoraPlanError("load_in_4bit and double_quant must be bools")
        if self.load_in_4bit and self.quant_type not in QUANT_TYPES:
            raise LoraPlanError(f"quant_type must be one of {QUANT_TYPES} for QLoRA")
        if not self.author.strip() or not self.git_commit.strip():
            raise LoraPlanError("author and git_commit are required")
        if not self.datasets:
            raise LoraPlanError("at least one dataset is required")
        ids = [i for i, _ in self.datasets]
        if any(not i.strip() for i in ids) or len(set(ids)) != len(ids):
            raise LoraPlanError("dataset ids must be non-empty and unique")
        refused = [i for i, asset in self.datasets if not can_train(asset)]
        if refused:
            raise DatasetNotTrainable(f"not permitted for training (can_train is False): {', '.join(refused)}")


def run_lora(plan: LoraPlan) -> None:
    """Validate, then refuse. Always raises; nothing was trained."""
    plan.validate()
    raise TrainerUnavailable(
        f"{plan.kind} on {plan.base_model_id} cannot run here: ml.distill.lora_plan is plan/validate only "
        "(real runs are GPU-gated and approved through ai.gateway.gpu_launcher). Nothing was trained."
    )
