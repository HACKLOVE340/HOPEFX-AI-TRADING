# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Review queue for discovered technologies (spec 4.20).

A discovery is a QUESTION for a reviewer, never an action. This module installs
nothing, fetches nothing and imports no network or process-spawning module (an
AST test enforces that). Inputs are passed in; `source_url` is recorded text.

Overlap with existing capability is a keyword match between the candidate's
name/description and the 60-domain register titles. It is a hint to a human;
`suggested` is never the classification -- only `review()` sets that, and it
needs a reviewer other than the submitter plus a written rationale.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from urllib.parse import urlparse

from ai.improvement.domains import load_domains


class Kind(str, Enum):
    MODEL = "model"
    LIBRARY = "library"
    DATASET = "dataset"
    TOOL = "tool"
    FRAMEWORK = "framework"
    SERVICE = "service"
    TECHNIQUE = "technique"


class Maturity(str, Enum):
    EXPERIMENTAL = "experimental"
    EARLY = "early"
    STABLE = "stable"
    MATURE = "mature"
    UNKNOWN = "unknown"


class Classification(str, Enum):
    ALREADY_SUPPORTED = "already-supported"
    IMPROVEMENT = "improvement"
    NEW = "new"
    ALTERNATIVE = "alternative"
    EXPERIMENTAL = "experimental"
    UNSUITABLE = "unsuitable"


_MIN_TOKEN = 2
_STRONG_OVERLAP = 0.8


class DiscoveryError(ValueError):
    pass


_STOP = frozenset(
    {"and", "the", "of", "for", "to", "in", "a", "an", "ai", "systems", "intelligence", "based", "with", "on"}
)


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > _MIN_TOKEN and t not in _STOP}


@dataclass(frozen=True)
class Overlap:
    domain_id: str
    title: str
    score: float


@dataclass
class Candidate:
    id: str
    name: str
    source_url: str
    kind: Kind
    licence: str
    maturity: Maturity
    description: str
    submitted_by: str
    submitted_at: datetime
    overlaps: tuple[Overlap, ...] = ()
    suggested: Classification | None = None
    classification: Classification | None = None
    reviewer: str | None = None
    rationale: str = ""
    reviewed_at: datetime | None = None
    installed: bool = False  # always False: nothing here installs anything

    @property
    def pending(self) -> bool:
        return self.classification is None

    @property
    def licence_unknown(self) -> bool:
        return self.licence.strip().lower() in {"", "unknown", "none", "unlicensed"}


def compute_overlaps(text: str, titles: list[tuple[str, str]], threshold: float = 0.5) -> tuple[Overlap, ...]:
    cand = _tokens(text)
    out = []
    for domain_id, title in titles:
        t = _tokens(title)
        if not t:
            continue
        score = len(t & cand) / len(t)
        if score >= threshold:
            out.append(Overlap(domain_id, title, round(score, 3)))
    return tuple(sorted(out, key=lambda o: (-o.score, o.domain_id)))


def _suggest(c: Candidate) -> Classification:
    """A hint only. Order matters: unsuitable signals first."""
    if c.licence_unknown:
        return Classification.UNSUITABLE
    if c.maturity in {Maturity.EXPERIMENTAL, Maturity.EARLY}:
        return Classification.EXPERIMENTAL
    if not c.overlaps:
        return Classification.NEW
    return Classification.IMPROVEMENT if c.overlaps[0].score >= _STRONG_OVERLAP else Classification.ALTERNATIVE


class DiscoveryQueue:
    def __init__(self, register_path: str | None = None, titles: list[tuple[str, str]] | None = None) -> None:
        """`titles` may be passed directly (tests); otherwise read from the register."""
        if titles is None:
            titles = [(e.id, e.title) for e in load_domains(register_path)]
        self._titles = titles
        self._items: dict[str, Candidate] = {}
        self._lock = threading.RLock()

    def submit(
        self,
        *,
        name: str,
        source_url: str,
        kind: Kind,
        licence: str,
        maturity: Maturity,
        submitted_by: str,
        description: str = "",
        now: datetime | None = None,
    ) -> Candidate:
        if not name.strip() or not submitted_by.strip():
            raise DiscoveryError("name and submitted_by are required")
        parsed = urlparse(source_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise DiscoveryError("source_url must be an absolute http(s) URL")
        with self._lock:
            key = f"{name.strip().lower()}|{source_url.strip().lower()}"
            for existing in self._items.values():
                if existing.id == key:
                    return existing
            c = Candidate(
                id=key, name=name.strip(), source_url=source_url.strip(), kind=Kind(kind),
                licence=licence.strip(), maturity=Maturity(maturity), description=description,
                submitted_by=submitted_by, submitted_at=now or datetime.now(UTC),
            )  # fmt: skip
            c.overlaps = compute_overlaps(f"{name} {description}", self._titles)
            c.suggested = _suggest(c)
            self._items[c.id] = c
            return c

    def review(
        self, candidate_id: str, *, reviewer: str, classification: Classification, rationale: str,
        now: datetime | None = None,
    ) -> Candidate:  # fmt: skip
        with self._lock:
            c = self.get(candidate_id)
            if not c.pending:
                raise DiscoveryError("already reviewed; classifications are not rewritten")
            if not reviewer.strip() or reviewer == c.submitted_by:
                raise DiscoveryError("a reviewer other than the submitter is required")
            if not rationale.strip():
                raise DiscoveryError("a written rationale is required")
            c.classification = Classification(classification)
            c.reviewer, c.rationale, c.reviewed_at = reviewer, rationale.strip(), now or datetime.now(UTC)
            return c

    def get(self, candidate_id: str) -> Candidate:
        try:
            return self._items[candidate_id]
        except KeyError:
            raise DiscoveryError(f"unknown candidate {candidate_id}") from None

    def pending(self) -> list[Candidate]:
        return [c for c in self._items.values() if c.pending]

    def all(self) -> list[Candidate]:
        return list(self._items.values())
