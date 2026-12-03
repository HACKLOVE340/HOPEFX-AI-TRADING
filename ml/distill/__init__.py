# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Governed distillation and LoRA fine-tune PIPELINE, toy-tested only.

REAL: plan validation, dataset provenance/dedupe/contamination/secret guards,
the numpy distillation loss and a toy student trained on SYNTHETIC data.
NOT REAL: no teacher generation, no model download, no GPU training, nothing
registered or activated -- promotion stays with `ml.loop.promotion` and its
gates. `ml` may not import `ai`, so the knowledge-asset rule is asked of
`ml.training_clearance` and the secret scanner is injected by the caller.
See `docs/architecture/distillation-pipeline.md`.
"""

from ml.distill.dataset import (
    AssetNotTrainable,
    ContaminatedPrompt,
    DistillDatasetBuilder,
    DistillRecord,
    SecretInRecord,
    prompt_hash,
)
from ml.distill.lora_plan import LoraPlan, LoraPlanError, run_lora
from ml.distill.plan import ALLOWED_LICENCES, ApprovedJobSpec, DistillPlan, PlanError, TokenizerInfo, to_approved_job

__all__ = [
    "ALLOWED_LICENCES",
    "ApprovedJobSpec",
    "AssetNotTrainable",
    "ContaminatedPrompt",
    "DistillDatasetBuilder",
    "DistillPlan",
    "DistillRecord",
    "LoraPlan",
    "LoraPlanError",
    "PlanError",
    "SecretInRecord",
    "TokenizerInfo",
    "prompt_hash",
    "run_lora",
    "to_approved_job",
]
