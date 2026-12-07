# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Neuro-symbolic utilities (domain 20): a learned scorer combined with ``ai.reasoning`` rules.

Domain-agnostic. Not wired into trading, order execution or risk decisions.

* ``constrained_decision`` — a model probability is accepted only when no hard
  rule is provable; the result carries every fired rule and its proof tree.
* ``rule_features`` + ``LogisticCombiner`` — soft rules become 0/1 logic
  features whose weights are learned from data.
* ``explain`` — proof trees plus the top feature contributions.
"""

from __future__ import annotations

from ai.neurosymbolic.core import (
    ConstrainedDecision,
    Contribution,
    Explanation,
    FiredRule,
    HardRule,
    LogisticCombiner,
    SoftRule,
    constrained_decision,
    explain,
    rule_features,
)

__all__ = [
    "ConstrainedDecision",
    "Contribution",
    "Explanation",
    "FiredRule",
    "HardRule",
    "LogisticCombiner",
    "SoftRule",
    "constrained_decision",
    "explain",
    "rule_features",
]
