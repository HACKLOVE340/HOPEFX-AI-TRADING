# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Which sources the assistant may quote, and the gate that enforces it.

The assistant's reference (``ai.assistant.knowledge``) and its keyless
retrieval fallback (``ai.assistant.retrieval``) draw on four kinds of
first-party text: the curated facts, the derived page catalogue, the
allow-listed user guides and the authoritative entries of the document
registry. Until 2026-11-24 nothing checked an ``ai.knowledge`` flag before that
text was quoted.

This module is the explicit, reviewable registration of that corpus:

* ``MANIFEST`` (below, committed) names every source, its owner, licence and
  purpose flags: **retrieval allowed, training NOT allowed**. Adding a source to
  the assistant means adding a line here, in a reviewed diff.
* ``CorpusGate.register`` records each source in an ``ai.knowledge`` registry
  (in-memory ``KnowledgeRegistry`` or the durable ``SqlKnowledgeRegistry``) and
  walks the asset for its current content DISCOVERED → APPROVED, each step with
  an actor and a reason, so the approval is in the audit trail rather than
  assumed.
* ``CorpusGate.admit`` is the gate: a section is admitted only if it maps to a
  manifest source AND the registry holds an asset for that source whose sha256
  matches the section text now AND ``can_retrieve(asset)`` passes. A revoked
  flag, a pending licence review, a blocked asset or edited text that was never
  re-approved each keep that source out.

**The registry is a gate, never a content source.** Content is enumerated only
from the manifest's files; nothing is ever read *out of* the registry. A
foreign source registered in the same registry — another tenant's notes, say,
however permissive its flags — therefore cannot enter the platform corpus.

The default gate (``default_gate``) registers the bundled manifest into a
process-local in-memory registry the first time the corpus is read, from the
same cached sections the corpus is built from, so on a stock deployment it
admits exactly what was quoted before. A deployment that wants the approvals
durable injects a gate over ``SqlKnowledgeRegistry`` with ``set_gate``.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from ai.assistant.knowledge import DOC_SOURCES, Section
from ai.knowledge.lifecycle import AssetState
from ai.knowledge.registry import Asset, DuplicateAsset, can_retrieve
from ai.knowledge.sources import LicenceReview, Source, SourceType, TrustStatus

logger = logging.getLogger(__name__)

OWNER: Final = "platform:assistant"
REGISTRAR: Final = "platform:assistant-corpus-manifest"
REASON: Final = (
    "first-party platform reference bundled with the release; retrieval only, "
    "registered from the committed manifest ai/assistant/corpus_sources.py"
)
LICENCE: Final = "AGPL-3.0-only (first-party HOPEFX text)"

FACTS_SOURCE_ID: Final = "hopefx.assistant:platform_facts"
CODE_FACTS_SOURCE_ID: Final = "hopefx.assistant:code_backed_facts"
PAGES_SOURCE_ID: Final = "hopefx.assistant:page_catalogue"
REGISTRY_SOURCE_ID: Final = "hopefx.assistant:document_registry"


def doc_source_id(rel: str) -> str:
    return f"hopefx.assistant:{rel}"


@dataclass(frozen=True)
class CorpusSource:
    source_id: str
    path: str
    description: str


#: The committed registration. Every entry is retrieval-only: training is
#: deliberately never allowed here (that is a separate, owner-reviewed flag).
MANIFEST: Final[tuple[CorpusSource, ...]] = (
    CorpusSource(FACTS_SOURCE_ID, "ai/assistant/platform_facts.md", "curated platform facts"),
    CorpusSource(
        CODE_FACTS_SOURCE_ID,
        "ai/assistant/knowledge.py#_SHARED_LEARNING_FACTS",
        "code-backed facts maintained beside the code they describe",
    ),
    CorpusSource(PAGES_SOURCE_ID, "ai/assistant/platform_pages.json", "page catalogue derived from navConfig"),
    *(CorpusSource(doc_source_id(rel), rel, "allow-listed user guide") for rel in DOC_SOURCES),
    CorpusSource(REGISTRY_SOURCE_ID, "docs/REGISTRY.toml", "authoritative (T0/T1) document registry entries"),
)
_MANIFEST_IDS: Final = frozenset(s.source_id for s in MANIFEST)


def source_id_for(kind: str, section: Section) -> str | None:
    """The manifest source a corpus item belongs to, by KIND first.

    Guide sections and registry entries can both carry a ``docs/...`` path, so
    the path alone cannot say which source vouches for a section.
    """
    if kind == "fact":
        return FACTS_SOURCE_ID if section.source == "platform_facts" else CODE_FACTS_SOURCE_ID
    if kind == "page":
        return PAGES_SOURCE_ID
    if kind == "doc":
        sid = doc_source_id(section.source)
        return sid if sid in _MANIFEST_IDS else None
    if kind == "registry":
        return REGISTRY_SOURCE_ID
    return None


def content_sha256(sections: Iterable[Section]) -> str:
    h = hashlib.sha256()
    for s in sections:
        for part in (s.source, s.heading, s.body):
            h.update(part.encode("utf-8"))
            h.update(b"\x00")
        h.update(b"\x01")
    return h.hexdigest()


def _group(pool: Iterable[tuple[str, Section]]) -> dict[str, list[Section]]:
    units: dict[str, list[Section]] = {}
    for kind, section in pool:
        sid = source_id_for(kind, section)
        if sid is not None:
            units.setdefault(sid, []).append(section)
    return units


class CorpusGate:
    """``can_retrieve`` over the manifest's sources, against one registry."""

    def __init__(self, registry: Any) -> None:
        self.registry = registry
        #: source id -> asset id registered by THIS gate (for reporting).
        self.registered: dict[str, str] = {}

    # ── registration (explicit, audited) ─────────────────────────────────
    def register(self, pool: Iterable[tuple[str, Section]], *, actor: str = REGISTRAR, reason: str = REASON) -> None:
        if not actor.strip() or not reason.strip():
            raise ValueError("actor and reason are required")
        manifest = {s.source_id: s for s in MANIFEST}
        for sid, sections in _group(pool).items():
            entry = manifest[sid]
            self._ensure_source(entry)
            sha = content_sha256(sections)
            asset = self.registry.find_by_hash(sha)
            if asset is None:
                asset = self._new_asset(sid, sha, actor=actor, reason=reason)
            elif asset.source.id != sid:
                raise DuplicateAsset(f"content of {sid} is already registered under {asset.source.id}")
            self.registered[sid] = asset.id

    def _ensure_source(self, entry: CorpusSource) -> None:
        try:
            self.registry.get_source(entry.source_id)
            return
        except KeyError:
            pass
        self.registry.add_source(
            Source(
                id=entry.source_id,
                provider="hopefx",
                canonical_url=f"repo:{entry.path}",
                source_type=SourceType.DOCUMENTATION,
                owner=OWNER,
                licence=LICENCE,
                trust_status=TrustStatus.TRUSTED,
                retrieval_allowed=True,
                training_allowed=False,
                licence_review_status=LicenceReview.APPROVED,
            )
        )

    def _new_asset(self, sid: str, sha: str, *, actor: str, reason: str) -> Asset:
        source = self.registry.get_source(sid)
        now = datetime.now(UTC)
        asset = Asset(
            id=f"{sid}@{sha[:16]}",
            source=source,
            sha256=sha,
            event_time=None,
            published_time=None,
            ingested_time=now,
        )
        self.registry.add_asset(asset)
        for state in (AssetState.REVIEWED, AssetState.QUARANTINED, AssetState.VALIDATED, AssetState.APPROVED):
            step = f"{reason} [{state.value}]"
            if hasattr(self.registry, "transition"):  # durable registry: state + audit row commit together
                self.registry.transition(asset.id, state, reason=step, actor=actor)
            else:  # in-memory registry holds the Asset object itself
                asset.transition(state, reason=step, actor=actor)
        return self.registry.get_asset(asset.id)

    # ── the gate ─────────────────────────────────────────────────────────
    def admitted_sources(self, pool: Sequence[tuple[str, Section]]) -> frozenset[str]:
        """Manifest sources in `pool` whose CURRENT content passes ``can_retrieve``."""
        ok = set()
        for sid, sections in _group(pool).items():
            try:
                asset = self.registry.find_by_hash(content_sha256(sections))
            except Exception as exc:  # a registry that cannot answer admits nothing
                logger.error("assistant corpus gate: registry lookup failed for %s (%s)", sid, type(exc).__name__)
                continue
            if asset is not None and asset.source.id == sid and can_retrieve(asset):
                ok.add(sid)
        return frozenset(ok)

    def filter(self, pool: Sequence[tuple[str, Section]]) -> list[tuple[str, Section]]:
        admitted = self.admitted_sources(pool)
        return [(k, s) for k, s in pool if source_id_for(k, s) in admitted]


_LOCK = threading.Lock()
_GATE: CorpusGate | None = None


def default_gate() -> CorpusGate:
    """The process gate; built on first use from the bundled manifest."""
    global _GATE
    with _LOCK:
        if _GATE is None:
            from ai.assistant.retrieval import ungated_corpus
            from ai.knowledge.registry import KnowledgeRegistry

            gate = CorpusGate(KnowledgeRegistry())
            gate.register(ungated_corpus())
            logger.info("assistant corpus gate: %d manifest sources registered retrieval-only", len(gate.registered))
            _GATE = gate
        return _GATE


def set_gate(gate: CorpusGate) -> None:
    """Inject a gate (e.g. over ``SqlKnowledgeRegistry``)."""
    global _GATE
    with _LOCK:
        _GATE = gate


def reset_gate() -> None:
    global _GATE
    with _LOCK:
        _GATE = None


def gate_pool(pool: Sequence[tuple[str, Section]]) -> list[tuple[str, Section]]:
    return default_gate().filter(pool)


def admitted_now() -> frozenset[str]:
    """Manifest sources whose current text passes the gate (for the brief)."""
    from ai.assistant import retrieval

    return default_gate().admitted_sources(retrieval.ungated_corpus())


__all__ = [
    "CODE_FACTS_SOURCE_ID",
    "FACTS_SOURCE_ID",
    "MANIFEST",
    "PAGES_SOURCE_ID",
    "REGISTRY_SOURCE_ID",
    "CorpusGate",
    "CorpusSource",
    "admitted_now",
    "content_sha256",
    "default_gate",
    "doc_source_id",
    "gate_pool",
    "reset_gate",
    "set_gate",
    "source_id_for",
]
