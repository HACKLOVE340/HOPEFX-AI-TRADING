"""Symbolic / logical reasoning utilities (explanations only).

Deterministic, dependency-free. Not wired into order execution or risk
decisions; intended as an explainability aid for the AI Core.
"""

from ai.reasoning.constraints import (
    Constraint,
    all_different,
    all_equal,
    custom,
    equals_value,
    in_range,
    violated_constraints,
)
from ai.reasoning.facts import Derivation, Fact, FactBase, substitute, unify
from ai.reasoning.rules import ChainResult, ProofNode, Rule, forward_chain, prove

__all__ = [
    "ChainResult",
    "Constraint",
    "Derivation",
    "Fact",
    "FactBase",
    "ProofNode",
    "Rule",
    "all_different",
    "all_equal",
    "custom",
    "equals_value",
    "forward_chain",
    "in_range",
    "prove",
    "substitute",
    "unify",
    "violated_constraints",
]
