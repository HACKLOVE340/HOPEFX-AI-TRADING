# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Bounded, read-only research from sources already present in this repository.

This module deliberately has no HTTP client and no provider credentials.  It reads
curated assistant knowledge and delegates to the existing in-process news and
research handlers.  Results are evidence-shaped: every item carries its source,
a locator when the source supplies one, retrieval time, and a freshness state.
Missing metadata is reported as partial/unavailable rather than guessed.
"""

from __future__ import annotations

import re
from itertools import islice
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

from ai.assistant import knowledge

MAX_QUERY_CHARS = 240
MAX_ITEMS = 8
MAX_ITEM_CHARS = 800
STALE_AFTER_SECONDS = 7 * 24 * 60 * 60
_SLUG = re.compile(r"[^a-z0-9]+")


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: Any) -> str | None:
    if isinstance(value, datetime):
        parsed = value
    elif value:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
    else:
        return None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).isoformat()


def _freshness(as_of: str | None, now: datetime) -> str:
    if not as_of:
        return "unknown"
    try:
        when = datetime.fromisoformat(as_of)
        age = (now - when).total_seconds()
    except (TypeError, ValueError):
        return "unknown"
    if age < 0:
        return "unknown"
    return "stale" if age > STALE_AFTER_SECONDS else "fresh"


def _slugify(value: str) -> str:
    return _SLUG.sub("-", value.lower()).strip("-")


def _unavailable(reason: str, *, query: str, retrieved_at: str) -> dict[str, Any]:
    return {
        "available": False,
        "status": "unavailable",
        "query": query,
        "scope": "signed-in-user",
        "retrieved_at": retrieved_at,
        "freshness": "unknown",
        "items": [],
        "sources": [],
        "partial": False,
        "reason": reason,
    }


def _normalise_item(
    raw: Any,
    *,
    source_kind: str,
    source_default: str,
    now: datetime,
) -> dict[str, Any] | None:
    if isinstance(raw, dict):
        get = raw.get
    elif isinstance(raw, (str, bytes)):
        text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw

        def get(key: str, default: Any = None) -> Any:
            return text if key in {"title", "headline", "name"} else default
    else:

        def get(key: str, default: Any = None) -> Any:
            return getattr(raw, key, default)

    title = str(get("title", get("headline", get("name", ""))) or "").strip()
    body = str(get("summary", get("description", get("body", ""))) or "").strip()
    if not title and not body:
        return None
    source = str(get("source", source_default) or source_default).strip()
    locator = get("locator") or get("url") or get("link")
    locator = str(locator).strip() if locator else None
    as_of = _iso(get("published_at", get("publishedAt", get("scheduled_time", get("timestamp")))))
    item = {
        "title": (title or body)[:MAX_ITEM_CHARS],
        "summary": body[:MAX_ITEM_CHARS] if body else None,
        "source": source,
        "locator": locator,
        "as_of": as_of,
        "retrieved_at": now.isoformat(),
        "freshness": _freshness(as_of, now),
        "source_kind": source_kind,
    }
    # Do not create a citation-shaped value for a source that supplied none.
    if not locator:
        item["citation_state"] = "partial"
    else:
        item["citation_state"] = "complete"
    return item


def _doc_items(query: str, now: datetime) -> list[dict[str, Any]]:
    sections = knowledge.rank(query, knowledge._doc_sections(), limit=MAX_ITEMS)
    items: list[dict[str, Any]] = []
    for section in sections:
        if section.source not in knowledge.DOC_SOURCES:
            continue
        path = Path(section.source)
        try:
            modified = (knowledge._ROOT / path).stat().st_mtime
            as_of = datetime.fromtimestamp(modified, tz=UTC).isoformat()
        except OSError:
            as_of = None
        item = _normalise_item(
            {
                "title": section.heading,
                "body": section.body,
                "source": section.source,
                "locator": f"{section.source}#{_slugify(section.heading)}",
                "timestamp": as_of,
            },
            source_kind="documentation",
            source_default="repository documentation",
            now=now,
        )
        if item:
            items.append(item)
    return items


def _call_loader(loader: Callable[..., Any], query: str) -> Any:
    try:
        return loader(query=query, limit=MAX_ITEMS)
    except TypeError:
        try:
            return loader(limit=MAX_ITEMS)
        except TypeError:
            return loader()


def search_internal_research(
    query: str,
    *,
    now: datetime | None = None,
    news_loader: Callable[..., Any] | None = None,
    calendar_loader: Callable[..., Any] | None = None,
    research_loader: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Search only bounded, in-repo sources; never performs a web request.

    Optional loaders exist for tests and for the existing in-process handlers.
    They are called at most once each and their output is treated as untrusted
    data.  A failing source produces a partial result when another source works.
    """
    retrieved = now or _now()
    retrieved_at = retrieved.isoformat()
    query = str(query or "").strip()[:MAX_QUERY_CHARS]
    if not query:
        return _unavailable("query_required", query=query, retrieved_at=retrieved_at)

    items = _doc_items(query, retrieved)
    sources = {item["source"] for item in items}
    errors: list[str] = []

    loaders = (("news", news_loader), ("economic_calendar", calendar_loader), ("research", research_loader))
    for kind, loader in loaders:
        if loader is None:
            continue
        try:
            raw = _call_loader(loader, query)
            if isinstance(raw, dict) and raw.get("available") is False:
                errors.append(f"{kind}: {raw.get('reason') or 'unavailable'}")
                continue
            if isinstance(raw, dict):
                raw = raw.get("items", raw.get("headlines", raw.get("events", raw.get("results", []))))
            if isinstance(raw, (str, bytes)) or raw is None:
                raw = []
            for value in islice(iter(raw), MAX_ITEMS):
                # Loader records are untrusted. The selected loader is the only
                # authority for source identity; record-supplied URLs/locators
                # are not citations because this API cannot verify them.
                trusted = {
                    key: (value.get(key) if isinstance(value, dict) else getattr(value, key, None))
                    for key in (
                        "title",
                        "headline",
                        "name",
                        "summary",
                        "description",
                        "body",
                        "published_at",
                        "publishedAt",
                        "scheduled_time",
                        "timestamp",
                    )
                }
                item = _normalise_item(trusted, source_kind=kind, source_default=kind, now=retrieved)
                if item:
                    items.append(item)
                    sources.add(item["source"])
        except Exception as exc:  # source failure is a truthful partial state
            errors.append(f"{kind}: {type(exc).__name__}")

    items = items[:MAX_ITEMS]
    if not items:
        if errors:
            return _unavailable("; ".join(errors), query=query, retrieved_at=retrieved_at)
        return _unavailable(
            "no_matching_internal_sources",
            query=query,
            retrieved_at=retrieved_at,
        ) | {"status": "empty", "available": True}

    freshness = {item["freshness"] for item in items}
    status = "partial" if errors or "unknown" in freshness else ("stale" if freshness == {"stale"} else "fresh")
    return {
        "available": True,
        "status": status,
        "query": query,
        "scope": "signed-in-user",
        "retrieved_at": retrieved_at,
        "freshness": "stale"
        if "stale" in freshness and "fresh" not in freshness
        else ("fresh" if "fresh" in freshness else "unknown"),
        "items": items,
        "sources": sorted(sources),
        "partial": bool(errors or "unknown" in freshness),
        "reason": "; ".join(errors) if errors else None,
    }


# Public alias used by the assistant operation and convenient for callers.
internal_research = search_internal_research

__all__ = ["MAX_ITEMS", "MAX_QUERY_CHARS", "STALE_AFTER_SECONDS", "internal_research", "search_internal_research"]
