# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Assets, temporal integrity, retrieval/training guards, and the registry."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

from ml.training_clearance import register_training_policy
from ai.knowledge.lifecycle import (
    ALLOWED_TRANSITIONS,
    APPROVED_OR_LATER,
    AssetState,
    IllegalTransition,
    Transition,
)
from ai.knowledge.sources import FlagChange, LicenceReview, Source, apply_flag_changes

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_TIME_FIELDS = (
    "event_time",
    "published_time",
    "ingested_time",
    "available_time",
    "revision_time",
)


class TemporalIntegrityError(ValueError):
    """Asset timestamps violate spec 7.4."""


class DuplicateAsset(ValueError):
    """An asset with this content hash is already registered."""


@dataclass
class Asset:
    id: str
    source: Source
    sha256: str
    event_time: datetime | None
    published_time: datetime | None
    ingested_time: datetime
    available_time: datetime | None = None
    revision_time: datetime | None = None
    state: AssetState = AssetState.DISCOVERED
    audit: list[Transition] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not _SHA256.match(self.sha256):
            raise ValueError("sha256 must be 64 lowercase hex chars")
        if self.ingested_time is None:
            raise TemporalIntegrityError("ingested_time is required")
        for name in _TIME_FIELDS:
            value = getattr(self, name)
            if value is not None and value.tzinfo is None:
                raise TemporalIntegrityError(f"{name} must be timezone-aware")
        if self.available_time is None:
            # Never earlier than when we actually had it.
            self.available_time = self.ingested_time
        published = self.published_time
        if published is not None and self.available_time < published:
            raise TemporalIntegrityError("available_time must be >= published_time")
        if published is not None and self.revision_time is not None and self.revision_time < published:
            raise TemporalIntegrityError("revision_time must be >= published_time")

    @property
    def source_id(self) -> str:
        return self.source.id

    def transition(self, to: AssetState, *, reason: str, actor: str, at: datetime | None = None) -> Transition:
        if not reason.strip() or not actor.strip():
            raise IllegalTransition("reason and actor are required")
        to = AssetState(to)
        if to not in ALLOWED_TRANSITIONS[self.state]:
            raise IllegalTransition(f"{self.state.value} -> {to.value} is not allowed")
        entry = Transition(self.state, to, reason, actor, at or datetime.now(UTC))
        self.audit.append(entry)
        self.state = to
        return entry


def can_retrieve(asset: Asset) -> bool:
    s = asset.source
    return (
        s.retrieval_allowed and s.licence_review_status is LicenceReview.APPROVED and asset.state in APPROVED_OR_LATER
    )


def can_train(asset: Asset) -> bool:
    """Training needs its own permission; retrieval permission never implies it."""
    return can_retrieve(asset) and asset.source.training_allowed and not asset.source.personal_data_present


# ``ml`` may not import ``ai``; it asks ml.training_clearance, which delegates here.
register_training_policy(can_train)


class KnowledgeRegistry:
    def __init__(self) -> None:
        self._sources: dict[str, Source] = {}
        self._assets: dict[str, Asset] = {}
        self._by_hash: dict[str, str] = {}
        self._flag_audit: list[FlagChange] = []

    def add_source(self, source: Source) -> Source:
        if source.id in self._sources:
            raise ValueError(f"source {source.id} already registered")
        self._sources[source.id] = source
        return source

    def get_source(self, source_id: str) -> Source:
        return self._sources[source_id]

    def add_asset(self, asset: Asset) -> Asset:
        if self._sources.get(asset.source.id) is not asset.source:
            raise ValueError(f"unknown source {asset.source.id}")
        if asset.id in self._assets:
            raise ValueError(f"asset {asset.id} already registered")
        if asset.sha256 in self._by_hash:
            raise DuplicateAsset(f"content hash already registered as {self._by_hash[asset.sha256]}")
        self._assets[asset.id] = asset
        self._by_hash[asset.sha256] = asset.id
        return asset

    def get_asset(self, asset_id: str) -> Asset:
        return self._assets[asset_id]

    def find_by_hash(self, sha256: str) -> Asset | None:
        aid = self._by_hash.get(sha256)
        return self._assets[aid] if aid else None

    def update_source_flags(self, source_id: str, actor: str, reason: str, **flags: object) -> list[FlagChange]:
        """Change source permission flags, recording who, when, field, old, new and why."""
        entries = apply_flag_changes(self._sources[source_id], actor=actor, reason=reason, **flags)  # type: ignore[arg-type]
        self._flag_audit.extend(entries)
        return entries

    def flag_history(self, source_id: str) -> list[FlagChange]:
        return [e for e in self._flag_audit if e.source_id == source_id]
