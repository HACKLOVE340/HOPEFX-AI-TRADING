# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Governed self-improvement ledger (spec 4.16). Records only; not wired into trading."""

from ai.improvement.detector import DetectionResult, EvalBaseline, detect
from ai.improvement.proposal import (
    ALLOWED_TRANSITIONS,
    REQUIRED_FIELDS,
    Actor,
    EvaluationEvidence,
    FieldsIncomplete,
    ForbiddenChange,
    IllegalTransition,
    ImprovementLedger,
    ImprovementProposal,
    MissingEvidence,
    SeparationOfDuties,
    State,
)

__all__ = [
    "ALLOWED_TRANSITIONS",
    "REQUIRED_FIELDS",
    "Actor",
    "DetectionResult",
    "EvalBaseline",
    "EvaluationEvidence",
    "FieldsIncomplete",
    "ForbiddenChange",
    "IllegalTransition",
    "ImprovementLedger",
    "ImprovementProposal",
    "MissingEvidence",
    "SeparationOfDuties",
    "State",
    "detect",
]
