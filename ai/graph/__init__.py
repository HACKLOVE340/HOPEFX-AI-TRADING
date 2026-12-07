# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Graph intelligence over the memory graph: scoring, resolution, communities, evaluation.

Pure Python, read-only with respect to `ai.memory.graph`. Every output is a
proposal or a measurement; none is written back. Not wired into trading.
"""

from ai.graph.community import label_propagation
from ai.graph.evaluation import auc, evaluate_scorers
from ai.graph.link_prediction import (
    SCORERS,
    LinkSuggestion,
    adamic_adar,
    common_neighbours,
    jaccard,
    preferential_attachment,
    suggest_links,
)
from ai.graph.resolution import MergeProposal, normalise, propose_merges
from ai.graph.view import GraphEdge, TypedGraph, from_memory

__all__ = [
    "SCORERS",
    "GraphEdge",
    "LinkSuggestion",
    "MergeProposal",
    "TypedGraph",
    "adamic_adar",
    "auc",
    "common_neighbours",
    "evaluate_scorers",
    "from_memory",
    "jaccard",
    "label_propagation",
    "normalise",
    "preferential_attachment",
    "propose_merges",
    "suggest_links",
]
