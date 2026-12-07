# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The retrieval under evaluation: the assistant's own `ai.assistant.knowledge.rank`.

AI_60_DOMAINS domain 58. `knowledge.py` already exposes a ranked retriever (a small
BM25-style scorer, no model, no network), so no second ranker is written here. The
evaluated *baseline* is exactly what the keyless assistant uses:

* corpus = every curated fact section (`platform_facts.md` plus the code-backed
  shared-learning fact) and every page in `platform_pages.json`;
* ranker  = `knowledge.rank` over that pool, facts and pages ranked together.

Ids are stable and derived from the repository files, never invented:
`fact:<slug of heading>` and `page:<route path>`.
"""

from __future__ import annotations

import re

from ai.assistant import knowledge

FACT_PREFIX = "fact:"
PAGE_PREFIX = "page:"


def fact_id(heading: str) -> str:
    return FACT_PREFIX + re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")


def page_id(path: str) -> str:
    return PAGE_PREFIX + path


def corpus() -> tuple[dict[str, knowledge.Section], list[knowledge.Section]]:
    """(id -> Section, pool). Page sections are built the way `pages_matching` builds them."""
    by_id: dict[str, knowledge.Section] = {}
    for sec in knowledge.curated_facts():
        by_id[fact_id(sec.heading)] = sec
    for page in knowledge.page_catalogue().get("pages", []):
        by_id[page_id(page["path"])] = knowledge.Section(
            "pages", page["label"], f"{page['path']} {page.get('description', '')}"
        )
    return by_id, list(by_id.values())


def retrieve(query: str, *, k: int = 5) -> list[str]:
    """Ranked ids (best first) from `knowledge.rank` over facts + pages."""
    by_id, pool = corpus()
    ids = {id(sec): cid for cid, sec in by_id.items()}
    return [ids[id(sec)] for sec in knowledge.rank(query, pool, limit=k)]
