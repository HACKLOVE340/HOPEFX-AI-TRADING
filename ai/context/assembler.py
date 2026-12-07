# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Budgeted, provenance-tagged context assembly for one task (spec §4.6).

Rules:

* Every item is tagged ``trusted`` or untrusted and carries a ``source``.
* Trusted instructions are NEVER truncated or dropped, and always come first.
  If they alone exceed the budget, assembly refuses (``ContextBudgetError``)
  rather than silently cutting an instruction.
* Untrusted items pass through ``ai.guardrails.untrusted.guard``; the fenced
  form is what enters the context and what is counted against the budget.
* Ranking: relevance, multiplied for memories by confidence and an
  exponential age decay (half-life ``memory_half_life_s``).
* Compression drops the lowest-ranked optional items first; every drop is
  recorded with its reason. Nothing is silently omitted.
* Contradictions between instruction items (simple normalised negation pairs,
  e.g. "do X" vs "do not X") are surfaced, never resolved here.
* ``TaskSnapshot`` is a JSON-serialisable handoff of task state; ``restore``
  round-trips it.

Token counts are an estimate (whitespace words * 4/3, rounded up) -- a budget
heuristic, not a tokenizer. Not wired into trading.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from typing import Any

from ai.guardrails.untrusted import guard

KINDS = ("instruction", "memory", "knowledge", "tool_result")


class ContextBudgetError(ValueError):
    """Trusted instructions alone do not fit the budget."""


def estimate_tokens(text: str) -> int:
    words = len((text or "").split())
    return math.ceil(words * 4 / 3)


@dataclass(frozen=True)
class ContextItem:
    item_id: str
    kind: str
    text: str
    source: str
    trusted: bool = False
    relevance: float = 0.5
    confidence: float = 1.0  # memories
    age_seconds: float = 0.0  # memories

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown kind {self.kind!r}")
        if not self.item_id or not self.source:
            raise ValueError("item_id and source are required")
        for name in ("relevance", "confidence"):
            v = getattr(self, name)
            if not (isinstance(v, (int, float)) and math.isfinite(v) and 0 <= v <= 1):
                raise ValueError(f"{name} must be in [0, 1]")
        if not (math.isfinite(self.age_seconds) and self.age_seconds >= 0):
            raise ValueError("age_seconds must be >= 0")


@dataclass(frozen=True)
class DroppedItem:
    item_id: str
    source: str
    score: float
    tokens: int
    reason: str


@dataclass(frozen=True)
class Contradiction:
    a: str
    b: str
    statement: str


@dataclass(frozen=True)
class RenderedItem:
    item_id: str
    source: str
    trusted: bool
    text: str
    tokens: int
    data_only: bool = False


@dataclass(frozen=True)
class AssembledContext:
    items: tuple[RenderedItem, ...]
    dropped: tuple[DroppedItem, ...]
    contradictions: tuple[Contradiction, ...]
    tokens_used: int
    budget: int

    def render(self) -> str:
        return "\n\n".join(i.text for i in self.items)


_NEG = re.compile(r"\b(?:do\s+not|don't|never|must\s+not|mustn't|should\s+not|shouldn't|not|no)\b\s*")
_POS_LEAD = re.compile(r"^(?:always|must|should|do|please)\s+")


def _norm(text: str) -> tuple[bool, str]:
    t = re.sub(r"[^\w\s']", " ", text.lower())
    t = re.sub(r"\s+", " ", t).strip()
    negated = bool(_NEG.search(t))
    core = _NEG.sub("", t).strip()
    core = _POS_LEAD.sub("", core).strip()
    return negated, core


def find_contradictions(items: Iterable[ContextItem]) -> list[Contradiction]:
    """Pairs of instruction items whose normalised statements differ only by negation."""
    seen: dict[str, list[tuple[bool, str]]] = {}
    out: list[Contradiction] = []
    for it in items:
        if it.kind != "instruction":
            continue
        for sentence in re.split(r"[.;\n]+", it.text):
            if not sentence.strip():
                continue
            neg, core = _norm(sentence)
            if not core:
                continue
            for other_neg, other_id in seen.get(core, []):
                if other_neg != neg and other_id != it.item_id:
                    out.append(Contradiction(other_id, it.item_id, core))
            seen.setdefault(core, []).append((neg, it.item_id))
    return out


def _score(item: ContextItem, half_life: float) -> float:
    s = item.relevance
    if item.kind == "memory":
        s *= item.confidence * 0.5 ** (item.age_seconds / half_life)
    return s


def _render(item: ContextItem) -> RenderedItem:
    if item.trusted:
        text = f"[{item.kind} | source: {item.source} | trusted]\n{item.text}"
        return RenderedItem(item.item_id, item.source, True, text, estimate_tokens(text))
    g = guard(item.text, f"{item.kind}:{item.source}")
    return RenderedItem(item.item_id, item.source, False, g.fenced, estimate_tokens(g.fenced), g.data_only)


def assemble(
    items: Iterable[ContextItem], *, budget_tokens: int, memory_half_life_s: float = 7 * 86400.0
) -> AssembledContext:
    if budget_tokens <= 0 or memory_half_life_s <= 0:
        raise ValueError("budget_tokens and memory_half_life_s must be positive")
    items = list(items)
    ids = [i.item_id for i in items]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate item_id")
    pinned = [i for i in items if i.trusted and i.kind == "instruction"]
    optional = [i for i in items if not (i.trusted and i.kind == "instruction")]

    rendered_pinned = [_render(i) for i in pinned]
    used = sum(r.tokens for r in rendered_pinned)
    if used > budget_tokens:
        raise ContextBudgetError(f"trusted instructions need {used} tokens; budget is {budget_tokens}")

    ranked = sorted(optional, key=lambda i: (-_score(i, memory_half_life_s), i.item_id))
    kept: list[tuple[ContextItem, RenderedItem]] = []
    dropped: list[DroppedItem] = []
    for it in ranked:
        r = _render(it)
        score = round(_score(it, memory_half_life_s), 6)
        if used + r.tokens <= budget_tokens:
            kept.append((it, r))
            used += r.tokens
        else:
            dropped.append(DroppedItem(it.item_id, it.source, score, r.tokens, "over_budget_lowest_relevance_first"))

    # Trusted first, then untrusted; each group keeps rank order.
    ordered = rendered_pinned + [r for it, r in kept if it.trusted] + [r for it, r in kept if not it.trusted]
    return AssembledContext(tuple(ordered), tuple(dropped), tuple(find_contradictions(items)), used, budget_tokens)


@dataclass(frozen=True)
class TaskSnapshot:
    """Serialisable handoff of task state."""

    task_id: str
    goal: str
    items: tuple[ContextItem, ...] = ()
    state: Mapping[str, Any] = field(default_factory=dict)
    budget_tokens: int = 4000

    def to_json(self) -> str:
        return json.dumps(
            {
                "task_id": self.task_id,
                "goal": self.goal,
                "items": [asdict(i) for i in self.items],
                "state": dict(self.state),
                "budget_tokens": self.budget_tokens,
            },
            sort_keys=True,
            allow_nan=False,
        )

    @classmethod
    def restore(cls, raw: str) -> TaskSnapshot:
        d = json.loads(raw)
        return cls(
            task_id=d["task_id"],
            goal=d["goal"],
            items=tuple(ContextItem(**i) for i in d["items"]),
            state=d["state"],
            budget_tokens=int(d["budget_tokens"]),
        )


__all__ = [
    "AssembledContext",
    "ContextBudgetError",
    "ContextItem",
    "Contradiction",
    "DroppedItem",
    "RenderedItem",
    "TaskSnapshot",
    "assemble",
    "estimate_tokens",
    "find_contradictions",
]
