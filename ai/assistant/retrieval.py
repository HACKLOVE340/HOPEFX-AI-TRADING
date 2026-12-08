# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The assistant answering on a CPU with no language model (audit WP-7).

When no model is reachable, the chat used to return a canned offline reply: one
fact and a list of pages. This module answers instead, by retrieval and
extraction only:

1. **Retrieve.** BM25 (`ai.assistant.knowledge.rank`) over one corpus built
   from the curated `platform_facts.md`, the page catalogue derived from the
   app's navigation, the allow-listed user guides, and the document registry
   (`docs/REGISTRY.toml`, authoritative documents only). Every section passes
   `ai.knowledge.can_retrieve` first (`ai.assistant.corpus_sources`): only
   sources in the committed manifest, with an approved asset for their current
   text, are quoted.
2. **Extract.** The sentences of the best sections that carry the question's
   terms, quoted verbatim — never paraphrased, because nothing here can
   paraphrase without inventing.
3. **Cite.** Every sentence carries the number of the source it came from, and
   the sources are listed under the answer.
4. **Abstain.** When the question's informative terms are not covered well
   enough (`MIN_CONFIDENCE`), it says it does not know rather than quoting the
   nearest unrelated text.

Every answer carries `LABEL`: answered by local retrieval, not a language
model. A configured model (Ollama/GGUF or a hosted vendor) is still preferred
by the chat route; this runs only on the fallback path.

The five read-only lookups (`lookup_intent` + `ai.assistant.agentic` tools) run
through `run_loop` under the approved chat AgentSpec, as the signed-in user,
with a deterministic planner — so a keyless deployment can still say what the
balance or the platform health is, from the endpoint the UI reads.
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
import tomllib
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from ai.assistant import knowledge
from ai.assistant.knowledge import Section

logger = logging.getLogger(__name__)

LABEL = "Answered by local retrieval, not a language model."
#: Share of the question's informative (idf-weighted) terms the chosen
#: passages must contain. Below it the answer abstains.
MIN_CONFIDENCE = 0.5
MAX_SENTENCES = 3
CANDIDATES = 5
MIN_SENTENCE_CHARS = 20
MIN_TABLE_PIPES = 2
MAX_LOOKUP_FIELDS = 10

_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z`*(\"])")
_CODE_REF = re.compile(r"\s*`?\(?code:[^)`\n]*\)?`?")


@dataclass(frozen=True)
class Candidate:
    """One retrieved section with the numbers the reranker learns from.

    `features` are numbers only: no question text, no passage text, so they
    can be stored beside a feedback label without persisting user content.
    """

    key: str
    section: Section
    kind: str
    score: float
    coverage: float
    features: tuple[float, ...]


@dataclass(frozen=True)
class RetrievalAnswer:
    answered: bool
    text: str
    confidence: float
    citations: tuple[str, ...] = ()
    candidates: tuple[Candidate, ...] = field(default=(), repr=False)
    reranked: bool = False


KINDS = ("fact", "page", "doc", "registry")
FEATURE_NAMES = ("rank_score", "is_top", "coverage", "log_len", *(f"kind_{k}" for k in KINDS))


# ── corpus ───────────────────────────────────────────────────────────────────


def _key(kind: str, section: Section) -> str:
    return f"{kind}:{section.source}#{section.heading}"


@lru_cache(maxsize=1)
def _registry_sections() -> tuple[Section, ...]:
    """Authoritative (T0/T1) documents from docs/REGISTRY.toml: where to read more."""
    path = knowledge._ROOT / "docs" / "REGISTRY.toml"
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    found = []
    for doc in data.get("document", []):
        rel = str(doc.get("path", ""))
        if not rel.startswith("docs/") or doc.get("tier") not in {"T0", "T1"}:
            continue
        subject = str(doc.get("subject", "")).replace("-", " ")
        note = str(doc.get("note", "")).strip()
        found.append(Section(rel, subject, f"The document {rel} covers {subject}. {note}".strip()))
    return tuple(found)


def ungated_corpus() -> list[tuple[str, Section]]:
    """Every section the manifest's files hold, BEFORE the ``can_retrieve`` gate.

    Only ``ai.assistant.corpus_sources`` should read this directly; everything
    that quotes text goes through ``corpus()``.
    """
    items: list[tuple[str, Section]] = [("fact", s) for s in knowledge.curated_facts()]
    for page in knowledge.page_catalogue().get("pages", []):
        body = f"The {page['label']} page is at {page['path']}. {page.get('description', '')}".strip()
        items.append(("page", Section(f"page:{page['path']}", page["label"], body)))
    items.extend(("doc", s) for s in knowledge._doc_sections())
    items.extend(("registry", s) for s in _registry_sections())
    return items


def corpus() -> list[tuple[str, Section]]:
    """The sections retrieval may quote: the manifest's, filtered by ``can_retrieve``.

    Order and identity are those of ``ungated_corpus()``, so BM25 ranks and
    tie-breaks are unchanged for every admitted section.
    """
    from ai.assistant.corpus_sources import gate_pool

    return gate_pool(ungated_corpus())


def reset_caches() -> None:
    _registry_sections.cache_clear()
    from ai.assistant.corpus_sources import refresh_gate

    refresh_gate()


# ── scoring ──────────────────────────────────────────────────────────────────


def _idf(terms: set[str], docs: list[list[str]]) -> dict[str, float]:
    n = len(docs)
    out = {}
    for t in terms:
        df = sum(1 for d in docs if t in d)
        out[t] = math.log(1 + (n - df + 0.5) / (df + 0.5))
    return out


def retrieve(question: str, *, limit: int = CANDIDATES) -> list[Candidate]:
    """Top sections for `question`, each with reranker features."""
    pool = corpus()
    query = set(knowledge._terms(question))
    if not query or not pool:
        return []
    sections = [s for _, s in pool]
    ranked = knowledge.rank(question, sections, limit=limit)
    if not ranked:
        return []
    docs = [knowledge._terms(f"{s.heading} {s.body}") for s in sections]
    idf = _idf(query, docs)
    total = sum(idf.values()) or 1.0
    kind_of = {id(s): k for k, s in pool}
    # Re-derive a comparable score per ranked section: idf mass it covers,
    # weighted by rank (rank() already ordered them by BM25).
    out = []
    for i, section in enumerate(ranked):
        terms = set(knowledge._terms(f"{section.heading} {section.body}"))
        covered = sum(w for t, w in idf.items() if t in terms) / total
        kind = kind_of.get(id(section), "doc")
        rank_score = 1.0 / (1 + i)  # rank() returns BM25 order, not raw scores
        feats = (
            rank_score,
            float(i == 0),
            covered,
            math.log1p(len(section.body)) / 10.0,
            *(1.0 if kind == k else 0.0 for k in KINDS),
        )
        out.append(Candidate(_key(kind, section), section, kind, rank_score, covered, feats))
    return out


def _sentences(body: str) -> list[str]:
    text = _CODE_REF.sub("", body)
    pieces: list[str] = []
    for raw in re.split(r"\n\s*\n|\n(?=\s*[-*•|]\s)", text):
        block = " ".join(line.strip(" -*•|") for line in raw.splitlines()).strip()
        if not block:
            continue
        pieces.extend(
            p.strip()
            for p in _SENTENCE.split(block)
            # Code blocks and table rows are not sentences a reader can use.
            if len(p.strip()) > MIN_SENTENCE_CHARS and "```" not in p and p.count("|") < MIN_TABLE_PIPES
        )
    return pieces


def _extract(question: str, chosen: list[Candidate]) -> tuple[list[tuple[int, str]], float]:
    query = set(knowledge._terms(question))
    docs = [knowledge._terms(f"{c.section.heading} {c.section.body}") for c in chosen]
    idf = _idf(query, docs + [[]])
    total = sum(idf.values()) or 1.0
    scored: list[tuple[float, int, int, str]] = []
    for ci, cand in enumerate(chosen):
        heading_terms = set(knowledge._terms(cand.section.heading))
        for si, sentence in enumerate(_sentences(cand.section.body)):
            terms = set(knowledge._terms(sentence)) | heading_terms
            weight = sum(w for t, w in idf.items() if t in terms)
            if weight > 0:
                scored.append((weight - 0.01 * si - 0.2 * ci, ci, si, sentence))
    scored.sort(key=lambda x: -x[0])
    picked = sorted(scored[:MAX_SENTENCES], key=lambda x: (x[1], x[2]))
    covered_terms: set[str] = set()
    for _, ci, _, sentence in picked:
        covered_terms |= set(knowledge._terms(sentence)) | set(knowledge._terms(chosen[ci].section.heading))
    confidence = sum(w for t, w in idf.items() if t in covered_terms) / total
    return [(ci, s) for _, ci, _, s in picked], confidence


def _cite(c: Candidate) -> str:
    if c.kind == "page":
        return f"{c.section.heading} page ({c.section.source.removeprefix('page:')})"
    if c.kind == "fact":
        return f"platform facts — {c.section.heading}"
    return f"{c.section.source} — {c.section.heading}"


def answer(question: str, *, reranker: Any = None) -> RetrievalAnswer:
    """An extractive, cited answer, or an explicit abstention."""
    candidates = retrieve(question)
    reranked = False
    if reranker is None:
        try:
            from ai.assistant.rerank import active_reranker

            reranker = active_reranker()
        except Exception:  # the reranker is optional; retrieval must answer
            reranker = None
    if reranker is not None and candidates:
        candidates = reranker.rerank(candidates)
        reranked = True
    if not candidates:
        return RetrievalAnswer(False, _abstain(question), 0.0, candidates=())
    chosen = candidates[:2]
    picked, confidence = _extract(question, chosen)
    if not picked or confidence < MIN_CONFIDENCE:
        return RetrievalAnswer(False, _abstain(question), confidence, candidates=tuple(candidates), reranked=reranked)
    used = sorted({ci for ci, _ in picked})
    number = {ci: n + 1 for n, ci in enumerate(used)}
    lines = [f"{s} [{number[ci]}]" for ci, s in picked]
    sources = [f"[{number[ci]}] {_cite(chosen[ci])}" for ci in used]
    text = "\n".join(lines) + "\n\nSources:\n" + "\n".join(sources) + f"\n\n_{LABEL}_"
    return RetrievalAnswer(
        True, text, confidence, citations=tuple(sources), candidates=tuple(candidates), reranked=reranked
    )


def _abstain(question: str) -> str:
    pages = knowledge.pages_matching(question, limit=3)  # gated by can_retrieve
    text = (
        "I could not find an answer to that in the platform's own reference, "
        "so I will not guess. Ask about a page, a risk control, the AI models or a feature by name."
    )
    if pages:
        text += "\n\nPages that may help:\n" + "\n".join(f"• **{p['label']}** ({p['path']})" for p in pages)
    return text + f"\n\n_{LABEL}_"


# ── the five read-only lookups, governed ────────────────────────────────────

#: The tools the offline path may run. ``internal_research`` is left out: the
#: retrieval answer above already searches the same platform sources.
_OFFLINE_TOOLS = frozenset(
    {
        "account_balance",
        "risk_status",
        "recent_incidents",
        "platform_status",
        "market_chart",
        "model_health",
        "trade_history",
        "equity_curve",
    }
)


def lookup_selection(question: str) -> tuple[str, dict[str, Any]] | None:
    """The one read-only lookup this question asks for, with its parameters.

    One selector for every path (``ai/generative_ui/intent.py``): the offline
    reply, the card shown before the model answers, and the tool-call eval all
    choose the same tool for the same words. An order, close, withdrawal or
    limit change selects nothing.
    """
    from ai.generative_ui.intent import select

    selection = select(question or "")
    if selection.tool is None or selection.tool not in _OFFLINE_TOOLS:
        return None
    return selection.tool, dict(selection.params)


def lookup_intent(question: str) -> str | None:
    picked = lookup_selection(question)
    return picked[0] if picked else None


def _render(tool: str, value: Any) -> str:
    if not isinstance(value, dict) or value.get("available") is not True:
        reason = value.get("reason") if isinstance(value, dict) else None
        return f"I tried the {tool.replace('_', ' ')} lookup, but it was not available ({reason or 'no result'})."
    data = value.get("data", value)
    lines: list[str] = []
    if isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, (str, int, float, bool)) and len(lines) < MAX_LOOKUP_FIELDS and k != "available":
                lines.append(f"• {k.replace('_', ' ')}: {v}")
    return f"From the {tool.replace('_', ' ')} lookup (read-only, as you):\n" + (
        "\n".join(lines) or "• (no scalar fields)"
    )


async def lookup_outcome(
    question: str, caller: Any, *, bus: Any = None, timeout_s: float = 10.0
) -> dict[str, Any] | None:
    """Run the one matching read-only lookup through the governed loop; return its outcome.

    The outcome has the shape ``agentic.ToolOutcome.as_dict()`` gives a tool the
    model chose, so the same card builder draws it. ``None`` when the question
    asks for no lookup, there is no signed-in caller, or the loop did not run.
    """
    picked = lookup_selection(question)
    if picked is None or caller is None:
        return None
    tool_name, params = picked
    from ai.agent.loop import LoopBudget, Plan, run_loop
    from ai.assistant import caller as caller_mod
    from ai.assistant.agentic import _chat_agent_id, _default_bus, lookup_tool

    tool = lookup_tool(tool_name)
    if tool is None:
        return None
    asked = {"n": 0}

    def planner(ctx: Any) -> Plan:
        if asked["n"] or ctx.observations:
            return Plan(action=None, rationale="lookup done")
        asked["n"] += 1
        return Plan(action=tool.action, params=params, rationale=f"retrieval fallback: {tool.action}")

    def run() -> Any:
        with caller_mod.bound(caller):
            return run_loop(
                department="assistant",
                goal="offline chat lookup",
                bus=bus or _default_bus(),
                operator=caller.subject,
                planner=planner,
                agent_id=_chat_agent_id(),
                budget=LoopBudget(max_steps=2, max_tool_calls=1, max_seconds=timeout_s),
            )

    try:
        result = await asyncio.wait_for(asyncio.to_thread(run), timeout=timeout_s + 1)
    except Exception as exc:
        logger.warning("retrieval lookup %s failed (%s)", tool_name, type(exc).__name__)
        return None
    if not result.observations:
        return {"tool": tool.action, "ok": False, "data": None, "error": f"refused ({result.stopped_reason})"}
    value = result.observations[0].get("value")
    ok = isinstance(value, dict) and value.get("available") is True
    reason = None if ok else str(value.get("reason") if isinstance(value, dict) else "no result")
    return {"tool": tool.action, "ok": ok, "data": value, "error": reason}


def render_outcome(outcome: dict[str, Any]) -> str:
    """The prose form of a lookup outcome (the offline reply's text)."""
    name = str(outcome.get("tool", "")).rsplit(".", 1)[-1]
    if outcome.get("data") is None and outcome.get("error"):
        return f"The {name.replace('_', ' ')} lookup was {outcome['error']}."
    return _render(name, outcome.get("data"))


async def lookup(question: str, caller: Any, *, bus: Any = None, timeout_s: float = 10.0) -> str | None:
    """Run the one matching read-only lookup through the governed loop; return prose."""
    outcome = await lookup_outcome(question, caller, bus=bus, timeout_s=timeout_s)
    return render_outcome(outcome) if outcome is not None else None


__all__ = [
    "CANDIDATES",
    "FEATURE_NAMES",
    "LABEL",
    "MIN_CONFIDENCE",
    "Candidate",
    "RetrievalAnswer",
    "answer",
    "corpus",
    "lookup",
    "lookup_intent",
    "lookup_outcome",
    "lookup_selection",
    "render_outcome",
    "reset_caches",
    "retrieve",
    "ungated_corpus",
]
