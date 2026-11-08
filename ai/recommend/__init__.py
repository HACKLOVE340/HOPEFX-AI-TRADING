# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Page/feature recommendation and personalisation (domain 30).

Items are platform PAGES from ``ai/assistant/platform_pages.json``. This package
never recommends a trade, a position size or an instrument, and it is not wired
to any production caller: it is a library plus an offline evaluation harness.
"""

from ai.recommend.catalogue import Item, load_catalogue
from ai.recommend.evaluation import (
    EvalReport,
    coverage,
    evaluate,
    hit_rate_at_k,
    ndcg_at_k,
    synthetic_events,
    temporal_split,
)
from ai.recommend.model import Interaction, Recommendation, Recommender
from ai.recommend.ranker import PairwiseRanker

__all__ = [
    "EvalReport",
    "Interaction",
    "Item",
    "PairwiseRanker",
    "Recommendation",
    "Recommender",
    "coverage",
    "evaluate",
    "hit_rate_at_k",
    "load_catalogue",
    "ndcg_at_k",
    "synthetic_events",
    "temporal_split",
]
