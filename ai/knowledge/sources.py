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
from datetime import UTC, datetime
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


#: Fields that change what a source permits. Every change to one of these goes
#: through ``apply_flag_changes`` so it carries who, when, why, old and new.
FLAG_FIELDS: frozenset[str] = frozenset(
    {
        "retrieval_allowed",
        "training_allowed",
        "commercial_use_allowed",
        "redistribution_allowed",
        "personal_data_present",
        "attribution_required",
        "licence_review_status",
        "trust_status",
        "retention_days",
    }
)
_BOOL_FLAGS = FLAG_FIELDS - {"licence_review_status", "trust_status", "retention_days"}


@dataclass(frozen=True)
class FlagChange:
    """One append-only audit entry for a source permission change."""

    source_id: str
    field: str
    old: str
    new: str
    actor: str
    reason: str
    at: datetime


def encode_flag(value: object) -> str:
    """Stable text form of a flag value, as stored in the audit."""
    if isinstance(value, Enum):
        return str(value.value)
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def plan_flag_changes(source: Source, flags: dict[str, object]) -> dict[str, object]:
    """Validate and coerce ``flags``; return only the fields whose value changes.

    Shared by the in-memory and SQL registries so validation is never duplicated.
    """
    if not flags:
        raise ValueError("no flags given")
    unknown = set(flags) - FLAG_FIELDS
    if unknown:
        raise ValueError(f"not a source flag: {sorted(unknown)}")
    planned: dict[str, object] = {}
    for name, raw in flags.items():
        value: object
        if name in _BOOL_FLAGS:
            if not isinstance(raw, bool):
                raise ValueError(f"{name} must be a bool")
            value = raw
        elif name == "licence_review_status":
            value = LicenceReview(raw)
        elif name == "trust_status":
            value = TrustStatus(raw)
        else:
            if raw is not None and (not isinstance(raw, int) or isinstance(raw, bool) or raw < 0):
                raise ValueError("retention_days must be a non-negative int or None")
            value = raw
        if getattr(source, name) != value:
            planned[name] = value
    return planned


def apply_flag_changes(
    source: Source, *, actor: str, reason: str, at: datetime | None = None, **flags: object
) -> list[FlagChange]:
    """Apply validated flag changes to ``source`` and return their audit entries."""
    if not actor.strip() or not reason.strip():
        raise ValueError("actor and reason are required")
    when = at or datetime.now(UTC)
    if when.tzinfo is None:
        raise ValueError("at must be timezone-aware")
    planned = plan_flag_changes(source, flags)
    entries = [
        FlagChange(source.id, name, encode_flag(getattr(source, name)), encode_flag(value), actor, reason, when)
        for name, value in sorted(planned.items())
    ]
    for name, value in planned.items():
        setattr(source, name, value)
    return entries
