from __future__ import annotations

from datetime import UTC, datetime, timedelta
from itertools import count
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


def _now():
    return datetime(2026, 1, 10, tzinfo=UTC)


def _docs(query, _sections, limit):
    return []


def test_fresh_result_uses_selected_loader_as_provenance(monkeypatch):
    from ai.assistant import internal_research

    monkeypatch.setattr(internal_research.knowledge, "_doc_sections", lambda: ())
    result = internal_research.search_internal_research(
        "inflation",
        now=_now(),
        news_loader=lambda **_: [
            {"title": "CPI", "source": "attacker", "url": "https://example.invalid/fake", "published_at": _now()}
        ],
    )
    assert result["available"] is True
    assert result["status"] == "fresh"
    item = result["items"][0]
    assert item["source"] == "news"
    assert item["locator"] is None
    assert item["citation_state"] == "partial"
    assert item["retrieved_at"] == _now().isoformat()
    assert item["freshness"] == "fresh"


def test_loader_iterable_consumption_is_bounded(monkeypatch):
    from ai.assistant import internal_research

    monkeypatch.setattr(internal_research.knowledge, "_doc_sections", lambda: ())
    consumed = 0

    def rows():
        nonlocal consumed
        for index in count():
            consumed += 1
            yield {"title": f"item {index}"}

    result = internal_research.search_internal_research("x", now=_now(), news_loader=lambda **_: rows())
    assert len(result["items"]) == internal_research.MAX_ITEMS
    assert consumed == internal_research.MAX_ITEMS


def test_stale_result_is_explicit(monkeypatch):
    from ai.assistant import internal_research

    monkeypatch.setattr(internal_research.knowledge, "_doc_sections", lambda: ())
    old = _now() - timedelta(days=30)
    result = internal_research.search_internal_research(
        "inflation", now=_now(), news_loader=lambda **_: [{"title": "old", "source": "news", "published_at": old}]
    )
    assert result["status"] == "stale"
    assert result["freshness"] == "stale"


def test_unavailable_source_does_not_look_like_an_answer(monkeypatch):
    from ai.assistant import internal_research

    monkeypatch.setattr(internal_research.knowledge, "_doc_sections", lambda: ())
    result = internal_research.search_internal_research(
        "inflation", now=_now(), news_loader=lambda **_: {"available": False, "reason": "feed offline"}
    )
    assert result["status"] == "unavailable"
    assert result["available"] is False
    assert result["items"] == []
    assert result["sources"] == []


def test_empty_internal_sources_are_distinct_from_failure(monkeypatch):
    from ai.assistant import internal_research

    monkeypatch.setattr(internal_research.knowledge, "_doc_sections", lambda: ())
    result = internal_research.search_internal_research("nothing", now=_now(), news_loader=lambda **_: [])
    assert result["status"] == "empty"
    assert result["available"] is True
    assert result["items"] == []


def test_missing_locator_is_partial_and_never_fabricated(monkeypatch):
    from ai.assistant import internal_research

    monkeypatch.setattr(internal_research.knowledge, "_doc_sections", lambda: ())
    result = internal_research.search_internal_research(
        "inflation", now=_now(), news_loader=lambda **_: [{"title": "CPI", "source": "internal-news"}]
    )
    item = result["items"][0]
    assert result["status"] == "partial"
    assert result["partial"] is True
    assert item["locator"] is None
    assert item["citation_state"] == "partial"


def test_operation_requires_signed_in_scope_and_has_no_mutating_surface(monkeypatch):
    from ai.assistant import caller
    from ai.departments import assistant_ops

    monkeypatch.setattr("ai.assistant.internal_research.search_internal_research", lambda query: {"available": True})
    assert assistant_ops.internal_research(operator="", query="x")["available"] is False
    with caller.bound(SimpleNamespace(subject="other")):
        assert assistant_ops.internal_research(operator="user", query="x")["reason"] == "user_scope_mismatch"
    from ai.assistant.agentic import CHAT_TOOLS, MAX_TOOL_CALLS

    assert MAX_TOOL_CALLS == 3
    assert "internal_research" in CHAT_TOOLS
    assert all("order" not in name and "setting" not in name for name in CHAT_TOOLS)
