# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Knowledge source records.

Every purpose flag defaults to the most restrictive value: a source that
nobody has reviewed permits nothing. "Knowledge is not training data" -- the
retrieval and training permissions are separate flags and never imply each
other.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class SourceType(str, Enum):
    DATASET_HUB = "dataset_hub"
    REPOSITORY = "repository"
    RESEARCH = "research"
    WEB_CORPUS = "web_corpus"
    DOCUMENTATION = "documentation"
    ECONOMIC_DATA = "economic_data"
    MARKET_DATA = "market_data"
    INTERNAL_EXPERIENCE = "internal_experience"


class LicenceReview(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class TrustStatus(str, Enum):
    UNTRUSTED = "untrusted"
    PROVISIONAL = "provisional"
    TRUSTED = "trusted"


@dataclass
class Source:
    id: str
    provider: str
    canonical_url: str
    source_type: SourceType
    owner: str
    terms_url: str = ""
    licence: str = ""
    trust_status: TrustStatus = TrustStatus.UNTRUSTED
    retrieval_allowed: bool = False
    training_allowed: bool = False
    commercial_use_allowed: bool = False
    redistribution_allowed: bool = False
    personal_data_present: bool = False
    attribution_required: bool = False
    licence_review_status: LicenceReview = LicenceReview.PENDING
    retention_days: int | None = None

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("source id is required")
        if not self.owner.strip():
            raise ValueError("source owner is required")
        self.source_type = SourceType(self.source_type)
        self.trust_status = TrustStatus(self.trust_status)
        self.licence_review_status = LicenceReview(self.licence_review_status)
        if self.retention_days is not None and self.retention_days < 0:
            raise ValueError("retention_days must be >= 0")
