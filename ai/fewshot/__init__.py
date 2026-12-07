# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Few-shot and zero-shot learning (crosswalk 3.2.16, 3.2.17). No production caller."""

from ai.fewshot.fewshot import (
    EpisodeReport,
    Example,
    Prediction,
    PrototypeClassifier,
    build_prompt,
    evaluate_episodes,
    select_examples,
)
from ai.fewshot.zeroshot import ZeroShotClassifier, ZeroShotReport, ZeroShotResult, evaluate

__all__ = [
    "EpisodeReport",
    "Example",
    "Prediction",
    "PrototypeClassifier",
    "ZeroShotClassifier",
    "ZeroShotReport",
    "ZeroShotResult",
    "build_prompt",
    "evaluate",
    "evaluate_episodes",
    "select_examples",
]
