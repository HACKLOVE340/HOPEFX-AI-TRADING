# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Benchmark items, canaries and the content digest that binds a report.

An `Item` carries its prompt (what the answerer sees) and the host-only answer
key (what the scorer compares against). The answer key never enters a prompt,
and for code items it never enters the sandboxed script either.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

#: Bump whenever a generator, template or scorer changes what an item means.
#: A report is only comparable with another report of the same version.
#: hcb-2: the `merge` code template draws only positive-length intervals; with
#: zero-length ones the "only touch" rule did not determine the answer. No
#: hcb-1 report was ever produced.
HCB_VERSION = "hcb-2"

DOMAINS: tuple[str, ...] = ("reasoning", "math", "code", "platform_qa", "tool_use")

OPEN = "open"
SEALED = "sealed"
SPLITS = (OPEN, SEALED)

#: Words for canaries. Wordy rather than hex so secret scanners do not mistake a
#: canary for a credential, and so a model that reproduces one is obvious.
_CANARY_WORDS = (
    "amber", "basalt", "cobalt", "dune", "ember", "fjord", "garnet", "harbor",
    "indigo", "juniper", "kestrel", "lagoon", "marble", "nectar", "onyx", "pewter",
    "quartz", "russet", "saffron", "tundra", "umber", "velvet", "willow", "zephyr",
)  # fmt: skip

#: Fixed lead-in. Any output containing it is a contamination signal.
CANARY_PREFIX = "hopefx compound benchmark canary"


def canary_for(item_id: str) -> str:
    """A deterministic, wordy canary unique to one item id."""
    digest = hashlib.sha256(f"{HCB_VERSION}|canary|{item_id}".encode()).digest()
    words = [_CANARY_WORDS[b % len(_CANARY_WORDS)] for b in digest[:5]]
    return f"{CANARY_PREFIX} {'-'.join(words)}"


def canary_leaked(text: str) -> bool:
    """Whether an answer reproduces any benchmark canary.

    Every prompt carries its own canary, so within a benchmark run this also
    fires when a model merely echoes its prompt: there it counts echoes, not
    contamination. It is a contamination signal only on output to a prompt
    that does not contain the canary (e.g. a completion probe).
    """
    return CANARY_PREFIX in str(text).lower()


@dataclass(frozen=True)
class Item:
    """One benchmark question with its host-only answer key."""

    id: str
    domain: str
    split: str
    question: str
    answer_format: str
    #: Host-only answer key. Its shape depends on the domain's scorer.
    key: Any
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def canary(self) -> str:
        return canary_for(self.id)

    @property
    def prompt(self) -> str:
        """What the answerer sees. Never contains `key`."""
        return (
            f"{self.question}\n\n"
            f"Answer format: {self.answer_format}\n"
            f"(Reference tag, not part of the task: {self.canary}.)"
        )

    def content_fingerprint(self) -> str:
        """Identity of the task content, independent of id, split and canary."""
        return hashlib.sha256(_normalise_space(self.question).encode()).hexdigest()


def _normalise_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def item_set_digest(items: Sequence[Item]) -> str:
    """Binds a report to exactly these items, prompts and answer keys."""
    payload = [
        {"id": i.id, "domain": i.domain, "split": i.split, "prompt": i.prompt, "key": i.key, "meta": i.meta}
        for i in items
    ]
    blob = json.dumps(payload, sort_keys=True, default=repr, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


def _ngrams(text: str, n: int) -> set[tuple[str, ...]]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    if len(tokens) < n:
        return {tuple(tokens)} if tokens else set()
    return {tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)}


def ngram_jaccard(a: str, b: str, *, n: int = 8) -> float:
    left, right = _ngrams(a, n), _ngrams(b, n)
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


@dataclass(frozen=True)
class OverlapReport:
    """Content overlap between benchmark items and some other corpus."""

    id_overlap: tuple[str, ...]
    near_duplicates: tuple[tuple[str, float], ...]
    threshold: float

    @property
    def clean(self) -> bool:
        return not self.id_overlap and not self.near_duplicates


def overlap_report(
    items: Sequence[Item],
    corpus: Iterable[tuple[str, str]],
    *,
    n: int = 8,
    threshold: float = 0.5,
) -> OverlapReport:
    """Check items against `(id, text)` pairs, by id AND by n-gram content.

    Id-disjoint is not content-disjoint: a router's exemplar set can hold the
    same question under another id. Each item's best Jaccard over the corpus is
    reported when it reaches `threshold`.
    """
    corpus = list(corpus)
    item_ids = {i.id for i in items}
    id_overlap = tuple(sorted(item_ids & {cid for cid, _ in corpus}))
    near: list[tuple[str, float]] = []
    for item in items:
        best = max((ngram_jaccard(item.question, text, n=n) for _cid, text in corpus), default=0.0)
        if best >= threshold:
            near.append((item.id, round(best, 4)))
    return OverlapReport(id_overlap, tuple(near), threshold)


__all__ = [
    "CANARY_PREFIX",
    "DOMAINS",
    "HCB_VERSION",
    "OPEN",
    "SEALED",
    "SPLITS",
    "Item",
    "OverlapReport",
    "canary_for",
    "canary_leaked",
    "item_set_digest",
    "ngram_jaccard",
    "overlap_report",
]
