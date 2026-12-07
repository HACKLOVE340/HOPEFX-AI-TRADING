# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Governed PEFT/LoRA fine-tuning pipeline contract (domain 47).

Validates a run config, refuses datasets whose knowledge asset is not
``can_train``, refuses with ``TrainerUnavailable`` when torch/transformers/peft
are not installed (never fakes training), records every attempted run in
``ml.experiment_tracker`` and answers promotion only via ``promotion_eligible``.
It never registers or activates a model.
"""

from __future__ import annotations

from ml.finetune.pipeline import (
    REQUIRED_PACKAGES,
    DatasetNotTrainable,
    FineTuneConfig,
    FineTuneConfigError,
    FineTuneResult,
    LoraHyperparameters,
    TrainerUnavailable,
    TrainingDataset,
    missing_trainer_packages,
    promotion_check,
    run_finetune,
)

__all__ = [
    "REQUIRED_PACKAGES",
    "DatasetNotTrainable",
    "FineTuneConfig",
    "FineTuneConfigError",
    "FineTuneResult",
    "LoraHyperparameters",
    "TrainerUnavailable",
    "TrainingDataset",
    "missing_trainer_packages",
    "promotion_check",
    "run_finetune",
]
