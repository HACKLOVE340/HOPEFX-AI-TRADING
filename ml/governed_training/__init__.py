# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Governed training contracts for capabilities that need a GPU or a pretrained model.

Crosswalk 3.7.01 pretraining, 3.7.03 instruction tuning, 3.7.06 QLoRA,
3.7.07 reinforcement fine-tuning, 3.8.03 image generation, 3.8.04 video
generation, 3.1.20 video models. CONTRACT ONLY: each validates its config,
refuses datasets whose knowledge asset is not ``can_train``, refuses with
``TrainerUnavailable`` when its packages (or CUDA) are missing, and records
every run that does start in ``ml.experiment_tracker``. Nothing is faked,
registered or activated. Same shape as ``ml/finetune``.
"""

from ml.governed_training.contract import (
    CAPABILITIES,
    Capability,
    DatasetNotTrainable,
    GovernedRunConfig,
    RunConfigError,
    RunResult,
    TrainerUnavailable,
    run_governed,
)

__all__ = [
    "CAPABILITIES",
    "Capability",
    "DatasetNotTrainable",
    "GovernedRunConfig",
    "RunConfigError",
    "RunResult",
    "TrainerUnavailable",
    "run_governed",
]
