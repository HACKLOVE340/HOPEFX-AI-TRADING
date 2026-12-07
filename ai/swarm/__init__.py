# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Swarm and collective-intelligence research utilities (domain 33).

Not wired to trading or risk; see ``optimisers`` for the boundary.
"""

from ai.swarm.consensus import (
    BordaResult,
    RobustEstimate,
    VoteResult,
    agreement_summary,
    borda_count,
    robust_median,
    weighted_majority,
)
from ai.swarm.optimisers import (
    OptimiseResult,
    SwarmError,
    compare_optimisers,
    differential_evolution,
    optimise_backtest_objective,
    particle_swarm,
)

__all__ = [
    "BordaResult",
    "OptimiseResult",
    "RobustEstimate",
    "SwarmError",
    "VoteResult",
    "agreement_summary",
    "borda_count",
    "compare_optimisers",
    "differential_evolution",
    "optimise_backtest_objective",
    "particle_swarm",
    "robust_median",
    "weighted_majority",
]
