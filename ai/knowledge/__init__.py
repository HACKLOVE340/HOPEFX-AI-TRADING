# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Governed knowledge-source registry and asset ingestion lifecycle (domains 28, 43).

Control layer only: no network access, no fetching, no embedding.
"""

from __future__ import annotations

from ai.knowledge.lifecycle import (
    ALLOWED_TRANSITIONS,
    APPROVED_OR_LATER,
    AssetState,
    IllegalTransition,
    Transition,
)
from ai.knowledge.registry import (
    Asset,
    DuplicateAsset,
    KnowledgeRegistry,
    TemporalIntegrityError,
    can_retrieve,
    can_train,
)
from ai.knowledge.sources import FLAG_FIELDS, FlagChange, LicenceReview, Source, SourceType, TrustStatus

# The durable registry lives in ai.knowledge.sql_registry (SqlKnowledgeRegistry);
# it is not imported here so the control layer stays free of SQLAlchemy.

__all__ = [
    "ALLOWED_TRANSITIONS",
    "APPROVED_OR_LATER",
    "FLAG_FIELDS",
    "Asset",
    "AssetState",
    "DuplicateAsset",
    "FlagChange",
    "IllegalTransition",
    "KnowledgeRegistry",
    "LicenceReview",
    "Source",
    "SourceType",
    "TemporalIntegrityError",
    "Transition",
    "TrustStatus",
    "can_retrieve",
    "can_train",
]
