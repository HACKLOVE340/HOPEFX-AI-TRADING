# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Governed ingestion into the knowledge vault (raw_documents zone).

A document is ingested only if (1) its source is registered in
``ai.knowledge`` and (2) it arrives with provenance. Content is scanned with the
existing secret scanner (``ai.guardrails.output.scan_output``) and refused if it
carries a credential. Identical bytes are deduplicated by sha256.

What ingestion deliberately does NOT do:

* it never changes a source flag -- ``retrieval_allowed`` / ``training_allowed``
  stay as the owner left them (default False) and only change through
  ``update_source_flags``;
* it never moves an asset along the lifecycle -- a new asset is DISCOVERED;
* it indexes only when ``can_retrieve(asset)`` is true, which needs the flag, an
  approved licence review AND an approved-or-later asset state;
* ``can_train`` is reported separately and is never implied by retrieval.

Ingesting an irreplaceable document returns ``backup_state == "pending"``; the
document is not safe until ``Placement.backup`` has verified a copy.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ai.data_platform.placement import BoundaryApproval, Placement, sha256_of
from ai.guardrails.output import GuardrailViolation, scan_output
from ai.knowledge.registry import Asset, KnowledgeRegistry, can_retrieve, can_train

ZONE = "raw_documents"
Indexer = Callable[[str, str], None]


class IngestRefused(ValueError):
    """The document was refused; nothing was stored or registered."""


@dataclass(frozen=True)
class Provenance:
    origin: str
    retrieved_by: str
    retrieved_at: datetime

    def problems(self) -> list[str]:
        out = []
        if not self.origin.strip():
            out.append("provenance.origin is required")
        if not self.retrieved_by.strip():
            out.append("provenance.retrieved_by is required")
        if self.retrieved_at is None or self.retrieved_at.tzinfo is None:
            out.append("provenance.retrieved_at must be timezone-aware")
        return out


@dataclass(frozen=True)
class IngestResult:
    action: str  # stored | duplicate | would_store | refused | indexed | not_indexed
    dry_run: bool
    sha256: str
    size: int
    zone: str = ZONE
    asset_id: str = ""
    reasons: tuple[str, ...] = ()
    indexed: bool = False
    can_train: bool = False
    backup_state: str = "none"


def _plan_refusals(registry: KnowledgeRegistry, source_id: str, provenance: Provenance, data: bytes) -> list[str]:
    try:
        registry.get_source(source_id)
    except KeyError:
        return [f"source {source_id!r} is not registered"]
    if problems := provenance.problems():
        return [f"provenance incomplete: {'; '.join(problems)}"]
    try:
        scan_output(data.decode("utf-8", errors="replace"))
    except GuardrailViolation as exc:
        return [f"secret detected, content refused: {exc}"]
    return []


def ingest_document(
    *,
    registry: KnowledgeRegistry,
    placement: Placement,
    source_id: str,
    data: bytes,
    actor: str,
    provenance: Provenance,
    kind: str = "document",
    published_time: datetime | None = None,
    indexer: Indexer | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
    boundary_class: str | None = None,
    approval: BoundaryApproval | None = None,
) -> IngestResult:
    sha, size = sha256_of(data), len(data)
    refusals = _plan_refusals(registry, source_id, provenance, data)
    meta = {
        "source_id": source_id,
        "origin": provenance.origin,
        "retrieved_by": provenance.retrieved_by,
        "retrieved_at": provenance.retrieved_at.isoformat() if provenance.retrieved_at else "",
    }
    existing = None if refusals else registry.find_by_hash(sha)
    if (
        not refusals
        and existing is None
        and not placement.can_store(
            ZONE, sha, size, kind=kind, meta=meta, boundary_class=boundary_class, approval=approval
        )
    ):
        refusals = ["vault has no room (capacity or quota, including the required backup)"]
    if refusals:
        if dry_run:
            return IngestResult("refused", True, sha, size, reasons=tuple(refusals))
        raise IngestRefused("; ".join(refusals))
    if existing is not None:
        loc = placement.location(sha)
        return IngestResult(
            "duplicate", dry_run, sha, size, asset_id=existing.id, can_train=can_train(existing),
            reasons=(f"same content already registered under source {existing.source_id}",),
            backup_state=loc.backup if loc else "none",
        )  # fmt: skip
    if dry_run:
        return IngestResult("would_store", True, sha, size, asset_id=f"{source_id}:{sha[:16]}")
    loc = placement.put(
        data, zone=ZONE, kind=kind, actor=actor, meta=meta, boundary_class=boundary_class, approval=approval
    )
    asset = registry.add_asset(
        Asset(
            id=f"{source_id}:{sha[:16]}",
            source=registry.get_source(source_id),
            sha256=sha,
            event_time=None,
            published_time=published_time,
            ingested_time=now or datetime.now(UTC),
        )
    )
    indexed = _index_if_allowed(asset, data, indexer)
    return IngestResult(
        "stored", False, sha, size, asset_id=asset.id, indexed=indexed, can_train=can_train(asset),
        backup_state=loc.backup,
    )  # fmt: skip


def _index_if_allowed(asset: Asset, data: bytes, indexer: Indexer | None) -> bool:
    if indexer is None or not can_retrieve(asset):
        return False
    indexer(asset.id, data.decode("utf-8", errors="replace"))
    return True


def index_asset(*, registry: KnowledgeRegistry, placement: Placement, asset_id: str, indexer: Indexer) -> IngestResult:
    """Index a stored asset, only if ``can_retrieve`` says so now. Never changes a flag."""
    asset: Asset = registry.get_asset(asset_id)
    loc = placement.location(asset.sha256)
    base: dict[str, Any] = {
        "dry_run": False, "sha256": asset.sha256, "size": loc.size if loc else 0,
        "asset_id": asset_id, "can_train": can_train(asset), "backup_state": loc.backup if loc else "none",
    }  # fmt: skip
    if loc is None:
        return IngestResult("not_indexed", reasons=("asset bytes are not in the vault",), **base)
    if not can_retrieve(asset):
        return IngestResult(
            "not_indexed",
            reasons=(
                "retrieval not permitted: needs the source flag, an approved licence review and an approved asset",
            ),
            **base,
        )
    data = placement.get(asset.sha256)
    indexer(asset_id, data.decode("utf-8", errors="replace"))
    return IngestResult("indexed", indexed=True, **base)
