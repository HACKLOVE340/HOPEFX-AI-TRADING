# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""What the platform tells a model about itself before the model answers.

Owner, 2026-10-01: Ollama "doesn't recognize my platform" — asked about the app
it was running inside, the model knew nothing, because nothing told it. The chat
system prompt said "you are an expert in ... the HOPEFX platform" and then gave
it not one fact about that platform, which is an invitation to invent one.

This module is that missing context, built from four sources, each chosen for
how it can and cannot go wrong:

1. **Curated facts** — ``platform_facts.md``, hand-written and checked against
   the code, one retrievable section per subject. Small, and the only source a
   person writes.
2. **The page catalogue** — ``platform_pages.json``, DERIVED from the
   frontend's own navigation (``scripts/ai_platform_catalogue.py``; ``--check``
   fails when it drifts). The assistant can name a page only if it exists.
3. **The live model routing** — the chain each role resolves to *right now*,
   and which vendors are reachable. Measured per request, never cached text,
   because a superadmin can change it at any moment. Vendor NAMES only: no key,
   no key prefix, no base URL ever enters a prompt.
4. **Documentation excerpts** — the user-facing guides under ``docs/``,
   retrieved by keyword for the question asked. These are drafts that can be
   stale, so they are labelled as such and ranked BELOW the facts above.

**Honesty is part of the brief, not an afterthought.** The rules section tells
the model to say it does not know rather than guess, never to invent a page,
setting or figure, and that live account numbers are not in its context unless
a live section supplies them. A grounded model that still fills gaps with
fiction is worse than an ungrounded one, because it is now believed.

**Bounded.** A local 8B model has an 8k-token window. The brief is capped
(``MAX_BRIEF_CHARS``) and assembled by ``ai.context.assemble``: the rules are
the pinned trusted instruction, documentation excerpts enter only fenced by
``ai.guardrails.untrusted.guard``, and what does not fit is dropped
lowest-ranked first (excerpts, then the least relevant facts; the page list
loses its descriptions before it is dropped) with every drop recorded —
never the rules, and never a cut mid-item.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

logger = logging.getLogger(__name__)

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parents[1]
FACTS_PATH: Final = _HERE / "platform_facts.md"
PAGES_PATH: Final = _HERE / "platform_pages.json"

#: Total size of the brief. ~3.5k tokens: leaves room for history and the
#: answer inside an 8k local window.
MAX_BRIEF_CHARS: Final = 14_000

#: User-facing guides the assistant may quote, by repo-relative path. An
#: allow-list rather than "everything under docs/": the audit and planning
#: documents describe defects and intentions, and a model quoting a plan as a
#: feature is exactly the fabrication this module exists to prevent.
DOC_SOURCES: Final[tuple[str, ...]] = (
    "docs/FAQ.md",
    "docs/QUICKSTART.md",
    "docs/ONBOARDING.md",
    "docs/RISK_MANAGEMENT.md",
    "docs/BACKTESTING_GUIDE.md",
    "docs/PROP_FIRM_GUIDE.md",
    "docs/ML_GUIDE.md",
    "docs/AI_PROVIDER.md",
    "docs/TROUBLESHOOTING.md",
    "docs/ORDER_FLOW_GUIDE.md",
    "docs/MOBILE_GUIDE.md",
)

#: How many documentation excerpts, and how long each may be.
_DOC_EXCERPTS: Final = 3
_DOC_EXCERPT_CHARS: Final = 1_400

RULES: Final = (
    "## How to answer questions about this platform\n"
    "- You are the assistant built into HOPEFX. The reference below describes the platform you are "
    "running inside; use it to answer questions about the app, its pages, its AI models and how its "
    "features work.\n"
    "- Answer from this reference. If it does not cover a question about the platform, say you do not "
    "know and point to the closest page; never guess.\n"
    "- Never invent a page, feature, setting, model or number. Only name pages from the page list.\n"
    "- Live account figures (balance, positions, P&L) are not in this reference. Only quote them if a "
    "'Live Market Snapshot' or other live section in this conversation supplies them; otherwise tell "
    "the user which page shows them.\n"
    "- Documentation excerpts can be out of date. Where they disagree with the facts or the routing "
    "section, the facts and routing section are right.\n"
    "- Do not give personalised financial advice or promise returns."
)

_WORD: Final = re.compile(r"[a-z0-9][a-z0-9+\-_.]*")
_STOP: Final[frozenset[str]] = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "how",
        "i",
        "if",
        "in",
        "is",
        "it",
        "its",
        "me",
        "my",
        "of",
        "on",
        "or",
        "the",
        "this",
        "to",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "you",
        "your",
        "about",
        "there",
        "their",
        "them",
        "they",
        "we",
        "our",
        "us",
    ]
)


@dataclass(frozen=True)
class Section:
    """One retrievable unit of text and where it came from."""

    source: str
    heading: str
    body: str

    def text(self) -> str:
        return f"### {self.heading}\n{self.body}".strip()


_SHARED_LEARNING_FACTS: Final[tuple[Section, ...]] = (
    Section(
        source=(
            "code:ml/shared_learning.py, ml/rl_agent.py, ml/shared_serving.py, "
            "api/ml_ops.py, core/signal_engine.py, ai/learning/experience_store.py"
        ),
        heading="Shared ML/RL learning lifecycle (code-backed)",
        body=(
            "Technical source/provenance: code: ml/shared_learning.py; code: ml/rl_agent.py; "
            "code: ai/learning/experience_store.py; supporting contract: "
            "docs/ai/SHARED_ML_RL_TRAINING.md. The supporting contract cannot override those "
            "code-backed facts. The supervised ML models and PPO do not share raw optimizer weights. "
            "They share provenance-backed market observations, ML predictions, and decision-linked "
            "outcomes/transitions in a tenant-scoped durable store.\n\n"
            "The lifecycle ingests ordered, timezone-aware OHLCV candles, builds point-in-time features "
            "and mature labels, then uses expanding chronological folds. By default it has a 40% warmup, "
            "five out-of-fold (OOF) blocks, and a final 20% suffix held out from fitting. A fold admits "
            "only labels whose `label_end_at` is before the fold's first test timestamp, so overlapping or "
            "not-yet-mature labels are purged. Fold predictions include feature-complete rows even when a "
            "filtered target is missing; the separate final-OOS model is for the final suffix only. "
            "Prediction probability, normalized binary entropy, model hash, fold, sample, manifest, and "
            "availability timestamps are retained, and a prediction after bar `t` is aligned to the next "
            "RL decision bar.\n\n"
            "Persistence writes a content-addressed dataset manifest plus market-observation, label, and "
            "ML-prediction events; PPO transitions carry the same dataset/sample/model provenance and a "
            "stable decision identity. `RLAgentTrainer.train_shared_candidate` requires the exact persisted "
            "tenant manifest, matching OHLCV snapshot hash, and complete ML-prediction events. It trains a "
            "candidate-only PPO policy on purged OOF signals, then evaluates it once on the untouched final "
            "OOS range; that final-OOS pass is evaluation-only. The result is "
            "`promotion_state=candidate_requires_review` and `serving_state=not_serving`; training and "
            "evaluation never activate it. Production activation requires the MLOps route, superadmin plus "
            "verified 2FA, a written review of leakage/final-OOS/cost-risk/live-feed evidence, and a "
            "compare-and-swap against the expected active candidate. The tenant/symbol/timeframe pointer "
            "and immutable audit event update atomically; deactivation is separately reviewed and audited. "
            "`SharedRLServingAdapter` verifies the PPO and bundled final-OOS classifier hashes and builds "
            "the versioned 38-value state from the exact feature contract. It needs at least 100 valid bars; "
            "short or missing symbol history refuses the advisory rather than padding or borrowing data. "
            "The signal-engine hook is opt-in and routes tenant-specific advice only to a private sink; it "
            "does not mutate global broadcasts, submit orders, or bypass risk and human approval. A separate "
            "immutable-approval endpoint supports explicitly addressed API suggestions but does not set the "
            "production pointer. This fact is also available to keyless `offline_text` without calling a "
            "model or network. It describes lifecycle controls, not current run metrics, returns, live "
            "readiness, or account state."
        ),
    ),
)


# ── sources ──────────────────────────────────────────────────────────────────


def _split_markdown(source: str, text: str) -> list[Section]:
    """Sections at `## ` (and `### `) headings. HTML comments are dropped."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    sections: list[Section] = []
    heading = ""
    body: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^#{2,3}\s+(.*)", line)
        if m:
            if heading and "".join(body).strip():
                sections.append(Section(source, heading, "\n".join(body).strip()))
            heading, body = m.group(1).strip(), []
        elif heading:
            body.append(line)
    if heading and "".join(body).strip():
        sections.append(Section(source, heading, "\n".join(body).strip()))
    return sections


@lru_cache(maxsize=1)
def curated_facts() -> tuple[Section, ...]:
    """The hand-checked facts, one section per subject."""
    try:
        return tuple(_split_markdown("platform_facts", FACTS_PATH.read_text(encoding="utf-8"))) + _SHARED_LEARNING_FACTS
    except OSError as exc:
        logger.error("assistant knowledge: platform facts unreadable (%s); answering without them", exc)
        return _SHARED_LEARNING_FACTS


@lru_cache(maxsize=1)
def page_catalogue() -> dict:
    """The derived navigation snapshot: {"hubs": [...], "pages": [...]}."""
    try:
        data = json.loads(PAGES_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("pages"), list):
            return data
    except (OSError, ValueError) as exc:
        logger.error("assistant knowledge: page catalogue unreadable (%s)", exc)
    return {"hubs": [], "pages": []}


@lru_cache(maxsize=1)
def _doc_sections() -> tuple[Section, ...]:
    found: list[Section] = []
    for rel in DOC_SOURCES:
        path = _ROOT / rel
        try:
            found.extend(_split_markdown(rel, path.read_text(encoding="utf-8")))
        except OSError:
            continue  # an absent guide is not an error; the allow-list is a ceiling
    return tuple(found)


def reset_caches() -> None:
    """For tests and for a deployment that edits the facts file in place."""
    curated_facts.cache_clear()
    page_catalogue.cache_clear()
    _doc_sections.cache_clear()
    from ai.assistant.corpus_sources import refresh_gate

    refresh_gate()


# ── the can_retrieve gate (ai.assistant.corpus_sources) ──────────────────────


def _admitted() -> frozenset[str]:
    from ai.assistant.corpus_sources import admitted_now

    return admitted_now()


def gated_facts() -> tuple[Section, ...]:
    """The curated facts whose source currently passes ``can_retrieve``."""
    from ai.assistant.corpus_sources import source_id_for

    ok = _admitted()
    return tuple(s for s in curated_facts() if source_id_for("fact", s) in ok)


def _gated_doc_sections() -> tuple[Section, ...]:
    from ai.assistant.corpus_sources import source_id_for

    ok = _admitted()
    return tuple(s for s in _doc_sections() if source_id_for("doc", s) in ok)


def _pages_admitted() -> bool:
    from ai.assistant.corpus_sources import PAGES_SOURCE_ID

    return PAGES_SOURCE_ID in _admitted()


# ── retrieval ────────────────────────────────────────────────────────────────


def _terms(text: str) -> list[str]:
    return [w for w in _WORD.findall((text or "").lower()) if w not in _STOP and len(w) > 1]


def rank(question: str, sections: Iterable[Section], *, limit: int) -> list[Section]:
    """The sections most relevant to `question`, by a small BM25-style score.

    Deliberately not an embedding search: it needs no model, so it works on a
    keyless box and cannot fail when the embedding chain is down — which is
    precisely when the assistant most needs to explain itself.
    """
    query = set(_terms(question))
    pool = list(sections)
    if not query or not pool:
        return []
    docs = [_terms(f"{s.heading} {s.heading} {s.body}") for s in pool]
    avg = sum(len(d) for d in docs) / max(1, len(docs))
    df = {t: sum(1 for d in docs if t in d) for t in query}
    scored: list[tuple[float, int]] = []
    for i, terms in enumerate(docs):
        if not terms:
            continue
        score = 0.0
        for t in query:
            tf = terms.count(t)
            if not tf:
                continue
            idf = math.log(1 + (len(docs) - df[t] + 0.5) / (df[t] + 0.5))
            score += idf * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * len(terms) / max(1.0, avg)))
        if score > 0:
            scored.append((score, i))
    scored.sort(key=lambda pair: (-pair[0], pair[1]))
    return [pool[i] for _, i in scored[:limit]]


# ── live routing ─────────────────────────────────────────────────────────────


def routing_facts() -> str:
    """The model chains as they resolve NOW, with which legs can answer.

    Vendor and model names only. Never a key, a key's presence beyond a yes/no,
    or a URL: this text goes to a model, and a model can repeat what it is told.
    """
    try:
        from ai.assistant.routing import answerable_providers
        from ai.gateway.chain import DEFAULT_CHAINS, resolve_chain

        reachable = answerable_providers()
        lines = ["## AI model routing on this deployment (measured now)"]
        resolved = {role: resolve_chain(role) for role in DEFAULT_CHAINS}
        for role, legs in resolved.items():
            rendered = ", ".join(
                f"{leg.provider}/{leg.model} ({'ready' if leg.provider in reachable else 'not configured'})"
                for leg in legs
            )
            lines.append(f"- {role}: {rendered or 'no models'}")
        first = next(
            (leg for leg in resolved["reasoning"] if leg.provider in reachable),
            None,
        )
        if first is not None:
            lines.append(f"- Chat is currently answered by {first.provider}/{first.model}.")
        else:
            lines.append("- No configured model can answer chat right now.")
        vision = next((leg for leg in resolved["vision"] if leg.provider in reachable), None)
        lines.append(
            f"- Images go to {vision.provider}/{vision.model}."
            if vision is not None
            else "- No configured model can read images right now."
        )
        lines.append("- A superadmin changes this on the AI Core page (/ai-core).")
        return "\n".join(lines)
    except Exception as exc:  # routing facts must never break an answer
        logger.warning("assistant knowledge: routing facts unavailable (%s)", exc)
        return ""


# ── assembly ─────────────────────────────────────────────────────────────────


def _render_pages(*, with_descriptions: bool) -> str:
    catalogue = page_catalogue()
    hubs = {h["id"]: h for h in catalogue.get("hubs", [])}
    by_hub: dict[str, list[dict]] = {}
    for page in catalogue.get("pages", []):
        by_hub.setdefault(page.get("hub") or "main", []).append(page)

    lines = ["## Pages in the web app (path — name — what it is for)"]
    for hub_id in ["main", *hubs]:
        pages = by_hub.get(hub_id)
        if not pages:
            continue
        hub = hubs.get(hub_id)
        lines.append(f"{hub['label']} hub ({hub['path']}):" if hub else "Main navigation:")
        for page in pages:
            access = page.get("access", "user")
            gate = (
                " [admin only]"
                if access == "admin"
                else (
                    " [superadmin only]"
                    if access == "superadmin"
                    else (f" [{page['plan']} plan]" if page.get("plan") and page["plan"] != "free" else "")
                )
            )
            desc = f" — {page['description']}" if with_descriptions and page.get("description") else ""
            lines.append(f"- {page['path']} — {page['label']}{gate}{desc}")
    return "\n".join(lines)


@dataclass(frozen=True)
class Brief:
    """One question's platform reference and the record of how it was assembled."""

    text: str
    context: Any  # ai.context.AssembledContext
    page_detail: str  # "full" | "compact" | "none"
    considered: tuple[str, ...]


#: Assembly ranks (``ai.context`` drops the lowest first). The page list and
#: the live routing outrank every fact; every fact outranks every excerpt.
_REL_PAGES: Final = 1.0
_REL_ROUTING: Final = 0.99
_REL_FACTS_HEADER: Final = 0.98
_REL_FACT_TOP: Final = 0.97
_REL_FACT_FLOOR: Final = 0.2
_REL_EXCERPT_TOP: Final = 0.1
_EXCERPT_HEADER: Final = "Documentation excerpt (may be out of date — the facts above take precedence)"


def _excerpt_text(s: Section) -> str:
    return f"{_EXCERPT_HEADER}\n[{s.source}] {s.heading}\n{s.body[:_DOC_EXCERPT_CHARS]}".strip()


def _brief_items(question: str, *, page_detail: str, memory_items: tuple[Any, ...] | list[Any] = ()) -> list[Any]:
    from dataclasses import replace

    from ai.context import ContextItem

    facts = list(gated_facts())
    relevant_facts = rank(question, facts, limit=len(facts)) if question else []
    # Most relevant first, then the rest in file order.
    ordered_facts = relevant_facts + [f for f in facts if f not in relevant_facts]
    excerpts = rank(question, _gated_doc_sections(), limit=_DOC_EXCERPTS) if question else []
    routing = routing_facts()

    items = [
        ContextItem(
            "rules",
            "instruction",
            "# HOPEFX platform reference\n\n" + RULES,
            source="ai/assistant/knowledge.py#RULES",
            trusted=True,
        )
    ]
    if page_detail != "none" and _pages_admitted():
        items.append(
            ContextItem(
                "pages",
                "knowledge",
                _render_pages(with_descriptions=page_detail == "full"),
                source="ai/assistant/platform_pages.json",
                trusted=True,
                relevance=_REL_PAGES,
            )
        )
    if routing:
        items.append(
            ContextItem(
                "routing", "knowledge", routing, source="live:ai.gateway.chain", trusted=True, relevance=_REL_ROUTING
            )
        )
    if ordered_facts:
        items.append(
            ContextItem(
                "facts:header",
                "knowledge",
                "## Platform facts",
                source="ai/assistant/platform_facts.md",
                trusted=True,
                relevance=_REL_FACTS_HEADER,
            )
        )
    n = len(ordered_facts)
    for i, fact in enumerate(ordered_facts):
        rel = _REL_FACT_TOP - (_REL_FACT_TOP - _REL_FACT_FLOOR) * i / max(1, n)
        items.append(
            ContextItem(
                f"fact:{i:03d}", "knowledge", fact.text(), source=fact.source[:120], trusted=True, relevance=rel
            )
        )
    for mem in memory_items:
        if isinstance(mem, ContextItem):
            items.append(replace(mem, trusted=False) if mem.trusted else mem)
    for i, ex in enumerate(excerpts):
        items.append(
            ContextItem(
                f"excerpt:{i:02d}",
                "knowledge",
                _excerpt_text(ex),
                source=ex.source,
                trusted=False,
                relevance=_REL_EXCERPT_TOP * (1 - i / (len(excerpts) + 1)),
            )
        )
    return items


def _assemble_within(items: list[Any], max_chars: int) -> Any:
    """Largest token budget whose rendering fits ``max_chars``. Never slices text."""
    from ai.context import ContextBudgetError, assemble

    budget = max(1, max_chars)  # a token is never shorter than one character
    for _ in range(64):
        ctx = assemble(items, budget_tokens=budget)
        size = len(ctx.render())
        if size <= max_chars:
            return ctx
        shrunk = int(budget * max_chars / size * 0.98)
        budget = shrunk if shrunk < budget else budget - 1
        if budget <= 0:
            break
    raise ContextBudgetError(f"the trusted rules alone do not fit {max_chars} characters")


def platform_context(
    question: str = "", *, max_chars: int = MAX_BRIEF_CHARS, memory_items: tuple[Any, ...] | list[Any] = ()
) -> Brief:
    """The platform reference for one question, assembled by ``ai.context.assemble``.

    * The rules are the one trusted INSTRUCTION: first, verbatim, never
      trimmed. If they alone do not fit, ``ContextBudgetError`` is raised.
    * The page list, live routing and curated facts are trusted knowledge,
      ranked page list > routing > facts (most relevant first).
    * Documentation excerpts are UNTRUSTED: they reach the model only fenced by
      ``ai.guardrails.untrusted.guard`` (data-only when they carry injection
      indicators), ranked below every fact.
    * What does not fit is dropped lowest-ranked first, each drop recorded in
      ``context.dropped``. The page list is tried with descriptions, then
      without; nothing is ever cut mid-item.
    """
    ctx = None
    items: list[Any] = []
    detail = "full"
    for detail in ("full", "compact"):
        items = _brief_items(question, page_detail=detail, memory_items=memory_items)
        ctx = _assemble_within(items, max_chars)
        # Page descriptions go before any fact or the page list itself does,
        # as they always have: only excerpts or memory may be shed with full detail.
        if all(d.item_id.startswith(("excerpt:", "memory:")) for d in ctx.dropped):
            break
    if not any(r.item_id == "pages" for r in ctx.items):
        detail = "none"
    if ctx.dropped:
        logger.debug(
            "assistant brief: dropped %s within %d chars", [(d.item_id, d.score) for d in ctx.dropped], max_chars
        )
    return Brief(ctx.render(), ctx, detail, tuple(i.item_id for i in items))


def platform_brief(question: str = "", *, max_chars: int = MAX_BRIEF_CHARS) -> str:
    """The full context block for one question (``platform_context(...).text``).

    Always carries the rules; adds the page list, live routing, the facts and
    the documentation excerpts most relevant to `question` as the budget
    allows, dropping the lowest-ranked first.
    """
    from ai.context import ContextBudgetError

    try:
        return platform_context(question, max_chars=max_chars).text
    except ContextBudgetError:
        logger.error("assistant brief: %d characters cannot hold the rules; sending the rules cut short", max_chars)
        return ("# HOPEFX platform reference\n\n" + RULES)[:max_chars]


#: Operator ceiling on the brief, in characters. A CPU-only local model pays
#: for every prompt token on every turn (the brief is ranked per question, so
#: it is never a cached prefix): 3,743 tokens took 278 s to evaluate with
#: Llama 3.2 3B on 4 shared cores (2026-12-07). Lower it on such a host.
BRIEF_MAX_CHARS_ENV: Final = "CHAT_BRIEF_MAX_CHARS"


def rules_block() -> str:
    """The rules exactly as they open every brief, so the two share a cached prefix."""
    return "# HOPEFX platform reference\n\n" + RULES


def brief_max_chars() -> int:
    """`CHAT_BRIEF_MAX_CHARS`, never below the rules and never above `MAX_BRIEF_CHARS`."""
    import os

    floor = len(rules_block())
    raw = (os.getenv(BRIEF_MAX_CHARS_ENV, "") or "").strip()
    if not raw:
        return MAX_BRIEF_CHARS
    try:
        value = int(raw)
    except ValueError:
        logger.warning("assistant brief: ignoring invalid %s=%r", BRIEF_MAX_CHARS_ENV, raw)
        return MAX_BRIEF_CHARS
    return max(floor, min(MAX_BRIEF_CHARS, value))


_ABOUT_MODELS = re.compile(r"\b(?:models?|providers?|routing|answering|llm|ollama|vision|gguf|chain)\b", re.IGNORECASE)


def compact_brief(question: str, *, max_chars: int) -> str:
    """The small brief a LOCAL model is sent: the rules, then what the question matches.

    The full brief is ~14,000 characters (~3,500 tokens); at the 11.8 tokens/s
    prefill measured on the owner's CPU sandbox that is ~5 minutes before the
    first word. This one is the rules (verbatim, first, so the prefix is
    byte-identical on every turn) plus up to three matching pages and as many
    ranked facts as fit ``max_chars``. Nothing is cut mid-item; an item that does
    not fit is dropped. It answers from what it holds or says it does not know,
    which is what the rules already require.
    """
    out = [rules_block()]
    used = len(out[0])
    pages = pages_matching(question, limit=3)
    if pages:
        block = "## Relevant pages\n" + "\n".join(f"- {p['path']} — {p['label']}" for p in pages)
        if used + 2 + len(block) <= max_chars:
            out.append(block)
            used += 2 + len(block)
    # The live routing (~95 tokens) only for a question about the models: it is
    # what "which model is answering me?" needs, and nothing else does.
    if _ABOUT_MODELS.search(question or ""):
        routing = routing_facts()
        if routing and used + 2 + len(routing) <= max_chars:
            out.append(routing)
            used += 2 + len(routing)
    facts = gated_facts()
    for fact in rank(question, facts, limit=len(facts)) if question else []:
        text = fact.text()
        if used + 2 + len(text) > max_chars:
            continue
        out.append(text)
        used += 2 + len(text)
    return "\n\n".join(out)


def chat_brief(question: str = "") -> str:
    """The brief one chat turn is sent, sized to the turn and to the model.

    Small talk ("hi", "thanks", "bye" — ``ai.assistant.turn_kind``) gets the
    rules only: the honesty rules still apply, the page list and facts would
    cost thousands of prompt tokens to answer a greeting. When the first model
    the chain would try is local (``ai.assistant.latency.local_profile``) every
    other turn gets ``compact_brief``. Otherwise ``platform_brief`` within
    ``CHAT_BRIEF_MAX_CHARS``.
    """
    from ai.assistant import latency
    from ai.assistant.turn_kind import is_small_talk

    if is_small_talk(question):
        return rules_block()
    if latency.local_profile():
        floor = len(rules_block())
        return compact_brief(question, max_chars=max(floor, min(brief_max_chars(), latency.local_brief_max_chars())))
    return platform_brief(question, max_chars=brief_max_chars())


def pages_matching(question: str, *, limit: int = 4) -> list[dict]:
    """The pages whose name or description best match `question`.

    Used by the keyless assistant, which has no model and so cannot read the
    brief — it can still point at real pages instead of invented ones.
    """
    if not _pages_admitted():
        return []
    pages = page_catalogue().get("pages", [])
    as_sections = [Section("pages", p["label"], f"{p['path']} {p.get('description', '')}") for p in pages]
    ranked = rank(question, as_sections, limit=limit)
    by_label = {p["label"]: p for p in pages}
    return [by_label[s.heading] for s in ranked if s.heading in by_label]


def facts_matching(question: str, *, limit: int = 1) -> list[Section]:
    """The curated facts most relevant to `question`."""
    return rank(question, gated_facts(), limit=limit)


__all__ = [
    "compact_brief",
    "BRIEF_MAX_CHARS_ENV",
    "DOC_SOURCES",
    "MAX_BRIEF_CHARS",
    "brief_max_chars",
    "chat_brief",
    "rules_block",
    "Brief",
    "RULES",
    "Section",
    "curated_facts",
    "facts_matching",
    "gated_facts",
    "page_catalogue",
    "pages_matching",
    "platform_brief",
    "platform_context",
    "rank",
    "reset_caches",
    "routing_facts",
]
