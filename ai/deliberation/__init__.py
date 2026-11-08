# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Deliberate search over reasoning steps (crosswalk 3.4.02, 3.4.03, 3.4.13, 3.4.17).

* ``mcts``        -- UCT Monte Carlo Tree Search over any deterministic ``Environment``.
* ``thoughts``    -- Tree of Thoughts (beam search over proposed steps) and a
                     Graph of Thoughts (thoughts may merge several parents).
* ``correction``  -- generate -> verify -> revise loop that only accepts an
                     answer an independent verifier passes.

Every proposer, evaluator and verifier is a caller-supplied function: nothing
here calls a model or the network. Not wired into trading, risk or execution
(an AST test enforces it).
"""

from ai.deliberation.correction import CorrectionResult, self_correct
from ai.deliberation.mcts import Environment, MCTSResult, mcts
from ai.deliberation.thoughts import ThoughtGraph, ThoughtResult, tree_of_thoughts

__all__ = [
    "CorrectionResult",
    "Environment",
    "MCTSResult",
    "ThoughtGraph",
    "ThoughtResult",
    "mcts",
    "self_correct",
    "tree_of_thoughts",
]
