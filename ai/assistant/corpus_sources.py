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

Three further controls (owner decision 2026-11-24, all three):

* **Content pins.** ``corpus_pins.toml`` (committed) carries the sha256 of each
  source's approved text. Text that no longer matches its pin is dropped from
  chat until ``scripts/corpus_pins.py --reapprove --actor .. --reason ..`` is
  run, in the same commit as the edit (``test_corpus_pins_are_current``).
* **A named, independent licence approver.** The first-party licence approval is
  recorded under the identity in ``CHAT_CORPUS_LICENCE_APPROVER``, which must
  differ from the actor that registered the source (the separation of duties
  of ``ai.improvement.SeparationOfDuties``). Unset, outside development/test,
  nothing is retrievable; in development/test the bootstrap approver
  ``dev:bootstrap-approver`` keeps a fresh clone answering.
* **Durable registration.** ``install_durable_registry`` (called from ``app.py``
  at startup) registers the corpus into ``SqlKnowledgeRegistry`` idempotently.
  A database or registry failure NEVER empties the corpus: ``ResilientGate``
  falls back to an in-memory gate built from the same bundled, pinned manifest
  (so still bound by the pins and the named approver), logs at ERROR, and
  ``governance_status()`` (served by ``GET /api/chat/status``) reports it.
  While degraded, a flag revoked in the database is NOT seen.

The default gate (``default_gate``) is that in-memory gate, built the first
time the corpus is read, so a stock deployment admits exactly what was quoted
before. ``set_gate`` injects another.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import threading
import time
import tomllib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from ai.assistant.knowledge import DOC_SOURCES, Section
from ai.knowledge.lifecycle import APPROVED_OR_LATER, PIPELINE, AssetState, IllegalTransition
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


# ── content pins ─────────────────────────────────────────────────────────────

PINS_PATH: Path = Path(__file__).with_name("corpus_pins.toml")
_PINS_SCHEMA: Final = 1
_SHA_LEN: Final = 64
_MAX_APPROVER_LEN: Final = 128
_pins_cache: dict[tuple[str, int], dict[str, dict[str, str]]] = {}
_warned: set[str] = set()


def current_hashes(pool: Iterable[tuple[str, Section]] | None = None) -> dict[str, str]:
    """sha256 of the text each manifest source holds NOW (absent sources omitted)."""
    if pool is None:
        from ai.assistant.retrieval import ungated_corpus

        pool = ungated_corpus()
    return {sid: content_sha256(sections) for sid, sections in _group(pool).items()}


def load_pins_detail() -> dict[str, dict[str, str]]:
    """``source id -> {sha256, approved_by, reason, approved_at}`` from the committed pins file."""
    try:
        key = (str(PINS_PATH), PINS_PATH.stat().st_mtime_ns)
    except OSError as exc:
        logger.error(
            "assistant corpus: pins file unreadable (%s); every source is unpinned and refused", type(exc).__name__
        )
        return {}
    if key not in _pins_cache:
        try:
            data = tomllib.loads(PINS_PATH.read_text(encoding="utf-8"))
            pins = {str(k): {f: str(x) for f, x in v.items()} for k, v in data["pins"].items()}
            pins = {k: v for k, v in pins.items() if len(v.get("sha256", "")) == _SHA_LEN}
        except (OSError, ValueError, KeyError, AttributeError, TypeError) as exc:
            logger.error(
                "assistant corpus: pins file invalid (%s); every source is unpinned and refused", type(exc).__name__
            )
            return {}
        _pins_cache.clear()
        _pins_cache[key] = pins
    return _pins_cache[key]


def load_pins() -> dict[str, str]:
    """``source id -> approved sha256``."""
    return {sid: e["sha256"] for sid, e in load_pins_detail().items()}


def pin_status(pool: Iterable[tuple[str, Section]] | None = None) -> dict[str, list[str]]:
    pins = load_pins()
    drifted, unpinned, ok = [], [], []
    for sid, sha in sorted(current_hashes(pool).items()):
        if sid not in pins:
            unpinned.append(sid)
        elif pins[sid] != sha:
            drifted.append(sid)
        else:
            ok.append(sid)
    return {"current": ok, "drifted": drifted, "unpinned": unpinned}


def _render_pins(detail: dict[str, dict[str, str]]) -> str:
    """TOML, because a sha256 needs an inline ``pragma: allowlist secret`` and JSON has no comments."""
    out = [
        "# Content pins of the assistant's reference corpus (ai/assistant/corpus_sources.py).",
        '# Do not edit by hand: python scripts/corpus_pins.py --reapprove --actor <you> --reason "<why>"',
        f"schema = {_PINS_SCHEMA}",
    ]
    for sid, e in detail.items():
        out += [
            "",
            f"[pins.{json.dumps(sid)}]",
            f"sha256 = {json.dumps(e['sha256'])}  # pragma: allowlist secret",
            f"approved_by = {json.dumps(e['approved_by'])}",
            f"reason = {json.dumps(e['reason'])}",
            f"approved_at = {json.dumps(e['approved_at'])}",
        ]
    return "\n".join(out) + "\n"


def write_pins(*, actor: str, reason: str, sources: Iterable[str] | None = None) -> list[str]:
    """Deliberately re-approve the text as it is now. Returns the source ids whose pin changed.

    ``actor`` and ``reason`` are recorded beside each changed pin. With
    ``sources`` only those ids are re-approved; otherwise every source whose
    current text differs from its pin (or has none).
    """
    if not str(actor).strip() or not str(reason).strip():
        raise ValueError("actor and reason are required")
    detail = {k: dict(v) for k, v in load_pins_detail().items()}
    now = datetime.now(UTC).isoformat()
    wanted = set(sources) if sources is not None else None
    changed: list[str] = []
    for sid, sha in sorted(current_hashes().items()):
        if wanted is not None and sid not in wanted:
            continue
        if detail.get(sid, {}).get("sha256") == sha:
            continue
        detail[sid] = {"sha256": sha, "approved_by": actor.strip(), "reason": reason.strip(), "approved_at": now}
        changed.append(sid)
    manifest = {s.source_id for s in MANIFEST}
    detail = {k: v for k, v in detail.items() if k in manifest}
    tmp = PINS_PATH.with_suffix(".toml.tmp")
    tmp.write_text(_render_pins(dict(sorted(detail.items()))), encoding="utf-8")
    os.replace(tmp, PINS_PATH)
    _pins_cache.clear()
    return changed


# ── named, independent licence approver ──────────────────────────────────────

ENV_APPROVER: Final = "CHAT_CORPUS_LICENCE_APPROVER"
DEV_APPROVER: Final = "dev:bootstrap-approver"
_DEV_ENVS: Final = frozenset({"development", "dev", "test", "testing", "local"})


def _under_test() -> bool:
    """Only a pytest process may run with no APP_ENV and still count as development.

    ``pytest --noconftest`` (how CLAUDE.md documents the retrieval eval) sets no
    APP_ENV; a server process never imports pytest.
    """
    return "pytest" in sys.modules


def _development_like() -> bool:
    """True only for an explicit development/test ``APP_ENV`` that is not live.

    An unset ``APP_ENV`` counts as production, as it does for the FIX adapter
    (``app.py`` itself reads unset as development; a fresh clone gets
    ``APP_ENV=development`` from ``scripts/bootstrap_dev.py`` before this runs),
    except under pytest (``_under_test``).
    """
    app_env = os.getenv("APP_ENV", "").strip().lower()
    if app_env not in _DEV_ENVS and not (not app_env and _under_test()):
        return False
    if os.getenv("TRADING_MODE", "").strip().lower() == "live":
        return False
    return os.getenv("LIVE_TRADING_ENABLED", "").strip().lower() not in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class ApproverResolution:
    name: str | None
    mode: str  # "named" | "development_bootstrap" | "missing"
    problem: str = ""


def _approver_problem(name: str) -> str:
    low = name.lower()
    if any(c.isspace() for c in name) or len(name) > _MAX_APPROVER_LEN:
        return "must be one identity of at most 128 characters without whitespace"
    if low in {"system", "root"} or low.startswith("platform:"):
        return "must be a named person, not a service or system identity"
    if name in {REGISTRAR, OWNER}:
        return "must differ from the actor that registers the source"
    if name == DEV_APPROVER:
        return "is the development bootstrap identity and cannot be set explicitly"
    return ""


def resolve_approver() -> ApproverResolution:
    raw = os.getenv(ENV_APPROVER, "").strip()
    if raw:
        problem = _approver_problem(raw)
        if problem:
            return ApproverResolution(None, "missing", f"{ENV_APPROVER} {problem}")
        return ApproverResolution(raw, "named")
    if _development_like():
        return ApproverResolution(DEV_APPROVER, "development_bootstrap")
    return ApproverResolution(None, "missing", f"{ENV_APPROVER} is not set; no first-party text is retrievable")


def _log_once(key: str, message: str, *args: object) -> None:
    if key not in _warned:
        _warned.add(key)
        logger.error(message, *args)


class CorpusGate:
    """``can_retrieve`` over the manifest's sources, against one registry.

    A source is admitted only if (1) its current text equals its committed pin,
    (2) the registry holds an asset for exactly that text that passes
    ``can_retrieve`` and (3) its licence approval was recorded by an identity
    that did not register it.
    """

    def __init__(self, registry: Any, *, pins: dict[str, str] | None = None, approver: str | None = None) -> None:
        self.registry = registry
        #: source id -> asset id registered by THIS gate (for reporting).
        self.registered: dict[str, str] = {}
        self._pins_override = pins
        self._approver_override = approver

    def _pins(self) -> dict[str, str]:
        return self._pins_override if self._pins_override is not None else load_pins()

    def _approver(self) -> ApproverResolution:
        if self._approver_override is not None:
            return ApproverResolution(self._approver_override, "named")
        return resolve_approver()

    # ── registration (explicit, audited) ─────────────────────────────────
    def register(self, pool: Iterable[tuple[str, Section]], *, actor: str = REGISTRAR, reason: str = REASON) -> None:
        if not actor.strip() or not reason.strip():
            raise ValueError("actor and reason are required")
        manifest = {s.source_id: s for s in MANIFEST}
        approver = self._approver()
        if approver.name is None:
            _log_once(
                "approver",
                "assistant corpus: no licence approver (%s); sources are registered PENDING and refused",
                approver.problem,
            )
        pins = self._pins()
        for sid, sections in _group(pool).items():
            self._ensure_source(manifest[sid])
            self._first_licence_decision(sid, approver)
            sha = content_sha256(sections)
            if pins.get(sid) != sha:
                logger.warning(
                    "assistant corpus: %s changed since it was approved; not registered until re-approved", sid
                )
                continue
            asset = self.registry.find_by_hash(sha)
            if asset is None:
                try:
                    asset = self._new_asset(sid, sha, actor=actor, reason=reason)
                except DuplicateAsset:  # another worker registered the same text first
                    asset = self.registry.find_by_hash(sha)
                    if asset is None:
                        raise
            if asset.source.id == sid:
                asset = self._finish_walk(asset, actor=actor, reason=reason)
            if asset.source.id != sid:
                raise DuplicateAsset(f"content of {sid} is already registered under {asset.source.id}")
            self.registered[sid] = asset.id

    def _ensure_source(self, entry: CorpusSource) -> None:
        try:
            self.registry.get_source(entry.source_id)
            return
        except KeyError:  # healer: ignore: KeyError means not registered yet; add_source follows
            pass
        try:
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
                    licence_review_status=LicenceReview.PENDING,
                )
            )
        except ValueError:  # registered concurrently by another worker
            self.registry.get_source(entry.source_id)

    def _first_licence_decision(self, sid: str, approver: ApproverResolution) -> None:
        """Record the licence approval ONCE, by the named approver, on a source nobody has decided on.

        A source whose licence flag was ever changed (a revocation, a re-review)
        is left exactly as that decision left it: a restart never undoes it.
        """
        if approver.name is None:
            return
        source = self.registry.get_source(sid)
        if source.licence_review_status is not LicenceReview.PENDING:
            return
        if any(c.field == "licence_review_status" for c in self.registry.flag_history(sid)):
            return
        self.registry.update_source_flags(
            sid, approver.name, f"first-party text licence approved: {LICENCE}", licence_review_status="approved"
        )

    def _finish_walk(self, asset: Asset, *, actor: str, reason: str) -> Asset:
        """Complete an approval walk a crashed worker left part-way (REJECTED / BLOCKED are left alone)."""
        if asset.state in APPROVED_OR_LATER or asset.state in {AssetState.REJECTED, AssetState.BLOCKED}:
            return asset
        pipeline = list(PIPELINE)
        for state in pipeline[pipeline.index(asset.state) + 1 : pipeline.index(AssetState.APPROVED) + 1]:
            step = f"{reason} [{state.value}, completed after an interrupted registration]"
            try:
                if hasattr(self.registry, "transition"):
                    self.registry.transition(asset.id, state, reason=step, actor=actor)
                else:
                    asset.transition(state, reason=step, actor=actor)
            except (ValueError, IllegalTransition):  # a concurrent worker advanced it; re-read below
                break
        return self.registry.get_asset(asset.id)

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
    def _licence_independent(self, sid: str, asset: Asset) -> bool:
        """The latest licence decision approved it, by someone who did not register it."""
        decisions = [c for c in self.registry.flag_history(sid) if c.field == "licence_review_status"]
        if not decisions or decisions[-1].new != "approved":
            return False
        who = decisions[-1].actor.strip()
        if not who or who in {REGISTRAR, asset.source.owner} or who in {t.actor for t in asset.audit}:
            return False
        return not (who == DEV_APPROVER and not _development_like())

    def admitted_sources(self, pool: Sequence[tuple[str, Section]], *, strict: bool = False) -> frozenset[str]:
        """Manifest sources in `pool` whose CURRENT content passes the gate.

        By default a registry that cannot answer admits nothing for that source;
        ``strict=True`` re-raises so a wrapper can fall back (``ResilientGate``).
        """
        pins = self._pins()
        ok = set()
        for sid, sections in _group(pool).items():
            sha = content_sha256(sections)
            if pins.get(sid) != sha:
                _log_once(
                    f"drift:{sid}:{sha}",
                    "assistant corpus: %s differs from its pin and is dropped until re-approved",
                    sid,
                )
                continue
            try:
                asset = self.registry.find_by_hash(sha)
                if (
                    asset is not None
                    and asset.source.id == sid
                    and can_retrieve(asset)
                    and self._licence_independent(sid, asset)
                ):
                    ok.add(sid)
            except Exception as exc:  # a registry that cannot answer admits nothing here
                if strict:
                    raise
                logger.error("assistant corpus gate: registry lookup failed for %s (%s)", sid, type(exc).__name__)
        return frozenset(ok)

    def filter(self, pool: Sequence[tuple[str, Section]]) -> list[tuple[str, Section]]:
        admitted = self.admitted_sources(pool)
        return [(k, s) for k, s in pool if source_id_for(k, s) in admitted]


class ResilientGate:
    """A durable gate that falls back to the bundled, pinned gate when the database fails.

    Admission is the durable registry's answer while it works. If it raises, the
    answer comes from ``fallback`` (an in-memory gate over the same manifest,
    bound by the same pins and approver) so chat still quotes; the failure is
    logged at ERROR and ``degraded`` is set until the registry answers again.
    While degraded a flag revoked in the database is not seen.
    """

    def __init__(
        self, primary: CorpusGate, fallback: CorpusGate, *, ttl: float = 10.0, retry_after_s: float = 30.0
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.ttl = ttl
        self.retry_after_s = retry_after_s
        self.degraded = False
        self.reason: str | None = None
        self._retry_at = 0.0
        self._cache: tuple[frozenset[tuple[str, str]], float, frozenset[str]] | None = None
        self._lock = threading.Lock()

    @property
    def registry(self) -> Any:
        return self.primary.registry

    @property
    def registered(self) -> dict[str, str]:
        return self.primary.registered

    def admitted_sources(self, pool: Sequence[tuple[str, Section]]) -> frozenset[str]:
        key = frozenset(current_hashes(pool).items())
        now = time.monotonic()
        with self._lock:
            if (
                not self.degraded
                and self.ttl > 0
                and self._cache
                and self._cache[0] == key
                and now - self._cache[1] < self.ttl
            ):
                return self._cache[2]
            try_primary = not self.degraded or now >= self._retry_at
        if try_primary:
            try:
                ok = self.primary.admitted_sources(pool, strict=True)
            except Exception as exc:
                with self._lock:
                    self.degraded, self.reason, self._retry_at, self._cache = (
                        True,
                        type(exc).__name__,
                        now + self.retry_after_s,
                        None,
                    )
                logger.error(
                    "assistant corpus: knowledge registry unavailable (%s); serving from the bundled, pinned manifest "
                    "(database revocations are not seen until it answers again)",
                    type(exc).__name__,
                )
            else:
                with self._lock:
                    if self.degraded:
                        logger.info("assistant corpus: knowledge registry answering again")
                    self.degraded, self.reason, self._cache = False, None, (key, now, ok)
                return ok
        return self.fallback.admitted_sources(pool)

    def filter(self, pool: Sequence[tuple[str, Section]]) -> list[tuple[str, Section]]:
        admitted = self.admitted_sources(pool)
        return [(k, s) for k, s in pool if source_id_for(k, s) in admitted]

    def rebuild(self) -> None:
        """Re-register against the current text (after ``reset_caches``), keeping the durable gate installed."""
        from ai.assistant.retrieval import ungated_corpus

        self.fallback = _new_bundled_gate()
        with self._lock:
            self._cache = None
        try:
            self.primary.register(ungated_corpus())
        except Exception as exc:
            with self._lock:
                self.degraded, self.reason, self._retry_at = (
                    True,
                    type(exc).__name__,
                    time.monotonic() + self.retry_after_s,
                )
            logger.error(
                "assistant corpus: knowledge registry unavailable while refreshing (%s); using the bundled gate",
                type(exc).__name__,
            )


_LOCK = threading.Lock()
_GATE: Any = None
_STARTUP_ERROR: str | None = None


def _new_bundled_gate() -> CorpusGate:
    from ai.assistant.retrieval import ungated_corpus
    from ai.knowledge.registry import KnowledgeRegistry

    gate = CorpusGate(KnowledgeRegistry())
    gate.register(ungated_corpus())
    logger.info("assistant corpus gate: %d manifest sources registered retrieval-only", len(gate.registered))
    return gate


def default_gate() -> Any:
    """The process gate; built on first use from the bundled manifest."""
    global _GATE
    with _LOCK:
        if _GATE is None:
            _GATE = _new_bundled_gate()
        return _GATE


def build_durable_gate(session_factory: Any, *, ttl: float = 10.0, retry_after_s: float = 30.0) -> ResilientGate:
    """Register the corpus into ``SqlKnowledgeRegistry`` (idempotent) and wrap it with the fallback.

    Raises if the database cannot be reached or the registry cannot be written.
    """
    from ai.assistant.retrieval import ungated_corpus
    from ai.knowledge.sql_registry import SqlKnowledgeRegistry

    primary = CorpusGate(SqlKnowledgeRegistry(session_factory))
    pool = ungated_corpus()
    primary.register(pool)
    primary.admitted_sources(pool, strict=True)  # a read must work too before we rely on it
    return ResilientGate(primary, _new_bundled_gate(), ttl=ttl, retry_after_s=retry_after_s)


def install_durable_registry(session_factory: Any = None, *, ttl: float = 10.0) -> Any:
    """Startup hook: durable registration, or the bundled gate with the failure recorded. Never raises."""
    global _GATE, _STARTUP_ERROR
    try:
        if session_factory is None:
            from database.connection import SessionLocal

            if SessionLocal is None:
                raise RuntimeError("no database session factory")
            session_factory = SessionLocal
        gate = build_durable_gate(session_factory, ttl=ttl)
    except Exception as exc:
        with _LOCK:
            _STARTUP_ERROR = f"{type(exc).__name__}"
        logger.error(
            "assistant corpus: knowledge registry unavailable at startup (%s); chat serves from the bundled, "
            "pinned manifest and the state is reported by GET /api/chat/status",
            type(exc).__name__,
        )
        return default_gate()
    with _LOCK:
        _GATE, _STARTUP_ERROR = gate, None
    logger.info("assistant corpus: %d sources registered in the durable knowledge registry", len(gate.registered))
    return gate


def mark_startup_failure(reason: str) -> None:
    """Record that the durable registry was not installed (shown by ``governance_status``)."""
    global _STARTUP_ERROR
    with _LOCK:
        _STARTUP_ERROR = reason


async def install_durable_registry_async(session_factory: Any = None, *, timeout: float = 20.0) -> Any:
    """``install_durable_registry`` off the event loop, bounded by ``timeout``. Never raises.

    A hanging database is recorded as ``TimeoutError``; the worker thread may
    still finish later and install the durable gate then.
    """
    import asyncio

    try:
        return await asyncio.wait_for(asyncio.to_thread(install_durable_registry, session_factory), timeout=timeout)
    except Exception as exc:
        reason = type(exc).__name__ if not isinstance(exc, asyncio.TimeoutError) else "TimeoutError"
        mark_startup_failure(reason)
        logger.error(
            "assistant corpus: knowledge registry unavailable at startup (%s); chat serves from the bundled manifest",
            reason,
        )
        return default_gate()


def refresh_gate() -> None:
    """After a content-cache reset: rebuild the bundled gate, but keep an installed durable gate."""
    with _LOCK:
        gate = _GATE
    if isinstance(gate, ResilientGate):
        gate.rebuild()
    else:
        reset_gate()


def set_gate(gate: Any) -> None:
    """Inject a gate (e.g. over ``SqlKnowledgeRegistry``)."""
    global _GATE
    with _LOCK:
        _GATE = gate


def reset_gate() -> None:
    global _GATE, _STARTUP_ERROR
    with _LOCK:
        _GATE = None
        _STARTUP_ERROR = None
    _warned.clear()


def gate_pool(pool: Sequence[tuple[str, Section]]) -> list[tuple[str, Section]]:
    return default_gate().filter(pool)


def admitted_now() -> frozenset[str]:
    """Manifest sources whose current text passes the gate (for the brief)."""
    from ai.assistant import retrieval

    return default_gate().admitted_sources(retrieval.ungated_corpus())


def governance_status() -> dict[str, Any]:
    """What ``GET /api/chat/status`` reports about the corpus: registry, degraded state, approver, pins."""
    from ai.assistant import retrieval

    gate = default_gate()
    pool = retrieval.ungated_corpus()
    approver = resolve_approver()
    if isinstance(gate, ResilientGate):
        degraded, reason = gate.degraded, gate.reason
        registry = "durable_degraded_using_bundled" if degraded else "durable"
    elif _STARTUP_ERROR:
        degraded, reason, registry = True, _STARTUP_ERROR, "bundled_fallback"
    else:
        degraded, reason, registry = False, None, "bundled"
    pins = pin_status(pool)
    return {
        "registry": registry,
        "degraded": degraded,
        "degraded_reason": reason,
        "licence_approver": {"mode": approver.mode, "problem": approver.problem},
        "pins": pins,
        "admitted_sources": len(gate.admitted_sources(pool)),
        "manifest_sources": len(MANIFEST),
    }


__all__ = [
    "CODE_FACTS_SOURCE_ID",
    "DEV_APPROVER",
    "ENV_APPROVER",
    "FACTS_SOURCE_ID",
    "MANIFEST",
    "PAGES_SOURCE_ID",
    "PINS_PATH",
    "REGISTRY_SOURCE_ID",
    "ApproverResolution",
    "CorpusGate",
    "CorpusSource",
    "ResilientGate",
    "admitted_now",
    "build_durable_gate",
    "content_sha256",
    "current_hashes",
    "default_gate",
    "doc_source_id",
    "gate_pool",
    "governance_status",
    "install_durable_registry",
    "install_durable_registry_async",
    "mark_startup_failure",
    "refresh_gate",
    "load_pins",
    "load_pins_detail",
    "pin_status",
    "reset_gate",
    "resolve_approver",
    "set_gate",
    "source_id_for",
    "write_pins",
]
