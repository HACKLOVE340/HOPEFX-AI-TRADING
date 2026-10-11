# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Unified provenance contracts for memory retrieval and deletion.

The memory tiers predate a common evidence contract.  This module is deliberately
small and dependency-free so SQL, vector, graph, cache, and summary adapters can
share one envelope without changing their storage engines.  Retrieval is
fail-closed: a source that cannot be read is *unavailable*, never an empty source.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
import hashlib
import inspect
import json
from threading import RLock
from typing import Any, Callable, Iterable, Mapping


AVAILABLE = "available"
EMPTY = "empty"
UNAVAILABLE = "unavailable"
PARTIAL = "partial"


def canonical_json(value: Any) -> str:
    """Return stable JSON used for content digests and audit evidence."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def content_digest(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class EvidenceEnvelope:
    """A source-independent, tenant-bound evidence record."""

    tenant_id: str
    scope: str
    source: str
    version: str
    digest: str
    record_id: str
    payload: Any = field(repr=False)
    deleted: bool = False
    observed_at: str = ""

    def __post_init__(self) -> None:
        for name in ("tenant_id", "scope", "source", "version", "digest", "record_id"):
            if not str(getattr(self, name)).strip():
                raise ValueError(f"evidence {name} is required")
        expected = content_digest(self.payload)
        if self.digest != expected:
            raise ValueError("evidence digest does not match payload")

    @classmethod
    def from_payload(
        cls,
        payload: Any,
        *,
        tenant_id: str,
        scope: str,
        source: str,
        version: str = "1",
        record_id: str,
        deleted: bool = False,
        observed_at: str | None = None,
    ) -> EvidenceEnvelope:
        return cls(
            tenant_id=tenant_id,
            scope=scope,
            source=source,
            version=version,
            digest=content_digest(payload),
            record_id=record_id,
            payload=payload,
            deleted=deleted,
            observed_at=observed_at or datetime.now(UTC).isoformat(),
        )

    def verify(self) -> bool:
        return self.digest == content_digest(self.payload) and not self.deleted

    def as_dict(self, *, include_payload: bool = True) -> dict[str, Any]:
        value = {
            "tenant_id": self.tenant_id,
            "scope": self.scope,
            "source": self.source,
            "version": self.version,
            "digest": self.digest,
            "record_id": self.record_id,
            "deleted": self.deleted,
            "observed_at": self.observed_at,
        }
        if include_payload:
            value["payload"] = self.payload
        return value


@dataclass(frozen=True)
class SourceRetrieval:
    source: str
    status: str
    evidence: tuple[EvidenceEnvelope, ...] = ()
    error: str | None = None

    def __post_init__(self) -> None:
        if self.status not in {AVAILABLE, EMPTY, UNAVAILABLE}:
            raise ValueError("invalid source retrieval status")
        if self.status == UNAVAILABLE and not self.error:
            raise ValueError("unavailable retrieval requires an error")
        if self.status == EMPTY and self.evidence:
            raise ValueError("empty retrieval cannot contain evidence")

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "status": self.status,
            "evidence": [item.as_dict() for item in self.evidence],
            "error": self.error,
        }


@dataclass(frozen=True)
class HybridRetrieval:
    """Combined status for SQL/vector/graph/cache/summary retrieval."""

    status: str
    sources: Mapping[str, SourceRetrieval]
    evidence: tuple[EvidenceEnvelope, ...]

    @property
    def complete(self) -> bool:
        return self.status in {AVAILABLE, EMPTY} and all(item.status != UNAVAILABLE for item in self.sources.values())

    @property
    def usable(self) -> bool:
        # Partial evidence must not be treated as a complete hybrid answer.
        return self.status == AVAILABLE and self.complete

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "complete": self.complete,
            "usable": self.usable,
            "sources": {name: value.as_dict() for name, value in self.sources.items()},
            "evidence": [item.as_dict() for item in self.evidence],
        }


def _coerce_evidence(
    item: EvidenceEnvelope | Mapping[str, Any],
    *,
    source: str,
    tenant_id: str,
    scope: str,
) -> EvidenceEnvelope:
    if isinstance(item, EvidenceEnvelope):
        envelope = item
    else:
        payload = item.get("payload", item)
        envelope = EvidenceEnvelope.from_payload(
            payload,
            tenant_id=str(item.get("tenant_id", tenant_id)),
            scope=str(item.get("scope", scope)),
            source=str(item.get("source", source)),
            version=str(item.get("version", "1")),
            record_id=str(item.get("record_id", item.get("id", ""))),
            deleted=bool(item.get("deleted", False)),
            observed_at=item.get("observed_at"),
        )
    if envelope.tenant_id != tenant_id or envelope.scope != scope:
        raise ValueError("retrieval evidence crossed tenant or scope boundary")
    if envelope.source != source:
        raise ValueError("retrieval evidence source does not match adapter")
    return envelope


def hybrid_retrieve(
    readers: Mapping[
        str,
        Callable[..., Iterable[EvidenceEnvelope | Mapping[str, Any]]] | Iterable[EvidenceEnvelope | Mapping[str, Any]],
    ],
    *,
    tenant_id: str,
    scope: str,
    tombstones: TombstoneLedger | None = None,
) -> HybridRetrieval:
    """Read each source and preserve unavailable-vs-empty semantics.

    Reader exceptions are represented as ``unavailable``.  They are not converted
    to ``[]`` and never produce a complete/usable hybrid result.
    """
    if not tenant_id.strip() or not scope.strip():
        raise ValueError("tenant_id and scope are required")
    outcomes: dict[str, SourceRetrieval] = {}
    combined: list[EvidenceEnvelope] = []
    for source, reader in readers.items():
        try:
            if isinstance(reader, SourceRetrieval):
                if reader.source != source:
                    raise ValueError("retrieval source does not match adapter")
                outcomes[source] = reader
                combined.extend(
                    item for item in reader.evidence if tombstones is None or not tombstones.is_deleted(item)
                )
                continue
            if callable(reader):
                params = inspect.signature(reader).parameters
                if "tenant_id" in params or "scope" in params:
                    raw = reader(tenant_id=tenant_id, scope=scope)
                else:
                    raw = reader()
            else:
                raw = reader
            items = []
            for candidate in raw:
                envelope = _coerce_evidence(candidate, source=source, tenant_id=tenant_id, scope=scope)
                if tombstones is None or not tombstones.is_deleted(envelope):
                    items.append(envelope)
            frozen = tuple(items)
            outcomes[source] = SourceRetrieval(source, AVAILABLE if frozen else EMPTY, frozen)
            combined.extend(frozen)
        except Exception as exc:
            outcomes[source] = SourceRetrieval(source, UNAVAILABLE, error=type(exc).__name__)
    unavailable = any(item.status == UNAVAILABLE for item in outcomes.values())
    if unavailable and combined:
        status = PARTIAL
    elif unavailable:
        status = UNAVAILABLE
    elif combined:
        status = AVAILABLE
    else:
        status = EMPTY
    return HybridRetrieval(status=status, sources=outcomes, evidence=tuple(combined))


@dataclass(frozen=True)
class Tombstone:
    tenant_id: str
    scope: str
    source: str
    record_id: str
    digest: str
    version: str
    deleted_at: str
    reason: str


class TombstoneLedger:
    """Process-local deletion index used by all adapters and tests.

    A tombstone is retained after payload deletion, so stale cache/vector/graph
    reads cannot resurrect an erased record.  Durable deployments should persist
    the same rows using ``migrations/002_memory_provenance.sql``.
    """

    def __init__(self, sources: Iterable[str] = ("sql", "vector", "graph", "cache", "summary")) -> None:
        self.sources = tuple(dict.fromkeys(str(source) for source in sources))
        self._rows: dict[tuple[str, str, str, str], Tombstone] = {}
        self._lock = RLock()

    def add(self, envelope: EvidenceEnvelope, *, reason: str = "operator_deletion") -> Tombstone:
        row = Tombstone(
            tenant_id=envelope.tenant_id,
            scope=envelope.scope,
            source=envelope.source,
            record_id=envelope.record_id,
            digest=envelope.digest,
            version=envelope.version,
            deleted_at=datetime.now(UTC).isoformat(),
            reason=reason,
        )
        with self._lock:
            self._rows[(row.tenant_id, row.scope, row.source, row.record_id)] = row
        return row

    def is_deleted(self, envelope: EvidenceEnvelope) -> bool:
        with self._lock:
            row = self._rows.get((envelope.tenant_id, envelope.scope, envelope.source, envelope.record_id))
        # Record identity is the deletion key.  Checking digest equality here
        # would allow a stale store to resurrect the same record id after its
        # payload changed, which is precisely the closure failure this ledger
        # prevents.
        return row is not None

    def closure(self, *, tenant_id: str, scope: str, record_id: str) -> dict[str, bool]:
        with self._lock:
            return {source: (tenant_id, scope, source, record_id) in self._rows for source in self.sources}

    def rows(self) -> tuple[Tombstone, ...]:
        with self._lock:
            return tuple(self._rows.values())

    def clear_for_testing(self) -> None:
        with self._lock:
            self._rows.clear()


__all__ = [
    "AVAILABLE",
    "EMPTY",
    "UNAVAILABLE",
    "PARTIAL",
    "EvidenceEnvelope",
    "HybridRetrieval",
    "SourceRetrieval",
    "Tombstone",
    "TombstoneLedger",
    "canonical_json",
    "content_digest",
    "hybrid_retrieve",
]
